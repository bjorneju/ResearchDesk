# Conversational Briefings — Design Spec
_Date: 2026-03-20_

## Problem

Two related gaps in the morning briefing flow:

**A. Schedule ignores voice context.** `generate_schedule()` receives only `CURRENT_DATE`, `TASK_LIST`, and `CALENDAR_TODAY`. A `MORNING_INTAKE` placeholder already exists in `schedule.md` but is never passed — it always renders as `(none)`. Voice logs since last briefing are also unavailable to the scheduler. As a result, task placement and break decisions ignore the researcher's current energy, motivation, and state of mind.

**B. Briefing is one-way.** After the morning briefing is generated, there is no mechanism for the researcher to provide context that shapes the day — things that didn't make it into the voice logs, last-minute changes, or gut-feel priorities. The briefing is read, not interacted with.

---

## Scope

### Part A — Voice context in schedule

- `anthropic_service.py`: wire `morning_intake` and `voice_notes` into `generate_schedule()`
- `generate_morning_briefing()`: pass both values when calling `generate_schedule()`
- `context/skills/schedule.md`: activate `{{MORNING_INTAKE}}`, add `{{VOICE_NOTES}}`, add two scheduling rules

### Part B — Conversational follow-up

- `context/skills/morning_briefing.md`: add Follow-up section instruction
- `context/skills/briefing_followup.md`: new skill (addendum generation)
- `routers/chat.py`: new `POST /api/briefing/followup` endpoint
- `frontend/index.html` + `frontend/app.js`: follow-up question display + input + addendum render

---

## Part A Design

### What changes in `generate_schedule()`

Add two optional string parameters:

```python
def generate_schedule(
    tasks: str,
    calendar_today: str,
    morning_intake: str = "",
    voice_notes: str = "",
) -> str:
```

Pass them as substitutions alongside the existing three:

```python
load_skill("schedule", {
    "CURRENT_DATE": ...,
    "TASK_LIST": tasks,
    "CALENDAR_TODAY": calendar_today,
    "MORNING_INTAKE": morning_intake,
    "VOICE_NOTES": voice_notes,
})
```

### What changes in `generate_morning_briefing()`

The context dict already contains `morning_intake` (string from `memory/morning_intake.md`).
Add a call to `get_voice_logs_since_last_briefing()` and pass both:

```python
schedule = generate_schedule(
    tasks=context["task_list"],
    calendar_today=context["calendar_today"],
    morning_intake=context.get("morning_intake", ""),
    voice_notes=get_voice_logs_since_last_briefing(),
)
```

### What changes in `schedule.md`

Add `{{MORNING_INTAKE}}` and `{{VOICE_NOTES}}` context blocks near the top of the prompt
(alongside the existing `{{TASK_LIST}}` and `{{CALENDAR_TODAY}}` blocks).

Add two scheduling rules to the existing rule set:

1. **Energy-sensitive placement** — if morning intake or voice notes indicate low energy,
   fatigue, or poor focus: front-load lighter tasks and admin; reserve deep-work slots for
   when the researcher says they feel ready. If energy is high: deep-work blocks early.

2. **No breaks after lunch** — coffee breaks and social breaks appear only in the morning
   session (before 12:30). Afternoon blocks are work or end-of-day only. A short
   end-of-day wrap-up slot is acceptable.

---

## Part B Design

### `morning_briefing.md` skill change

Append to the output instructions:

```
End every briefing with exactly this block (no exceptions):

---
**Follow-up:** [One specific, context-driven question about something uncertain,
unresolved, or worth surfacing from today's briefing — calibrated to what would
most help the researcher start the day well. Do not use a generic question.]
```

The follow-up question must be generated fresh based on the briefing content.
It appears as the last element of the briefing output, after all five sections.

### New skill: `context/skills/briefing_followup.md`

Placeholders: `{{CURRENT_DATE}}`, `{{BRIEFING}}`, `{{USER_RESPONSE}}`

Output: a short addendum (3–5 bullets) that incorporates the user's response.
Cover only what the response actually changes or adds — do not restate the
original briefing. Focus on: adjusted priorities, tasks to add or drop, energy
or timing considerations worth noting.

### New endpoint: `POST /api/briefing/followup`

In `routers/chat.py`. Request body:

```python
class FollowupRequest(BaseModel):
    briefing: str
    user_response: str
```

Handler:
1. Load `briefing_followup` skill with `CURRENT_DATE`, `BRIEFING`, `USER_RESPONSE`
2. Call Claude (max_tokens=400)
3. Return `{"addendum": str}`

No authentication beyond what the app already requires. No state stored — the
briefing text is passed in the request body each time.

### Frontend changes

**Parsing the follow-up question** (`app.js`):
After `generateBriefing()` receives the briefing text, extract the follow-up block:

```js
const followupMatch = briefingText.match(/---\n\*\*Follow-up:\*\* (.+)/s);
```

If a match is found, render it as a question with a textarea and submit button in a
dedicated `#briefing-followup` div below the briefing panel. If no match, the div
stays hidden (graceful degradation).

**Submitting the response**:
On submit, POST `{briefing, user_response}` to `/api/briefing/followup`. Display a
loading state. On response, render the addendum in a visually distinct
`#briefing-addendum` div below the follow-up input. Hide the input after submission.

**HTML additions** (`index.html`):
Two new divs inside the briefing panel, after the briefing output container:

```html
<div id="briefing-followup" style="display:none">
  <p id="followup-question"></p>
  <textarea id="followup-input" rows="3" placeholder="Your response..."></textarea>
  <button id="followup-submit">Add context</button>
</div>

<div id="briefing-addendum" style="display:none">
  <h4>Updated priorities</h4>
  <div id="addendum-content"></div>
</div>
```

Styling follows the existing dark-mode CSS conventions in `styles.css`.

---

## Data flow

```
generate_morning_briefing(context)
  ├── get_voice_logs_since_last_briefing()  ←  new call
  ├── generate_schedule(tasks, calendar, morning_intake, voice_notes)  ←  wired up
  └── returns {briefing, schedule}

POST /api/briefing/followup
  ├── load_skill("briefing_followup", {BRIEFING, USER_RESPONSE, CURRENT_DATE})
  └── returns {addendum}
```

---

## Error handling

- If `get_voice_logs_since_last_briefing()` returns empty string, `VOICE_NOTES` renders
  as `(none)` — schedule proceeds unchanged (same as today).
- If the briefing text contains no Follow-up block (e.g. skill output truncated),
  the follow-up UI stays hidden — no JS error.
- If `/api/briefing/followup` fails, show an inline error message in the follow-up div.
  Do not crash the briefing panel.

---

## Testing

| Test | File | What it verifies |
|------|------|-----------------|
| `test_generate_schedule_passes_morning_intake` | `tests/test_schedule_voice_context.py` | `generate_schedule()` substitutes `MORNING_INTAKE` and `VOICE_NOTES` into skill |
| `test_generate_schedule_defaults_empty` | same | Missing params default to empty string, no KeyError |
| `test_briefing_followup_skill_exists` | same | `briefing_followup.md` exists and contains the three placeholders |
| `test_followup_endpoint_returns_addendum` | same | `POST /api/briefing/followup` returns `{"addendum": str}` (Claude mocked) |

---

## Out of scope

- Storing addendum text to daily log (user can copy-paste if desired)
- Multi-turn follow-up conversation (one round only)
- Voice input for the follow-up response
- Changing the schedule skill's time window or task format
