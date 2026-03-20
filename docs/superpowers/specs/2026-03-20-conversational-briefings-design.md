# Conversational Briefings — Design Spec
_Date: 2026-03-20_

## Problem

Two related gaps in the morning briefing flow:

**A. Schedule ignores voice context.** `generate_schedule()` receives only `CURRENT_DATE`,
`TASK_LIST`, and `CALENDAR_TODAY`. A `MORNING_INTAKE` placeholder already exists in
`schedule.md` (line 66, inside a rule body) but is never passed — it always renders as the
literal string `{{MORNING_INTAKE}}`. Voice logs since last briefing are also unavailable
to the scheduler. As a result, task placement and break decisions ignore the researcher's
current energy, motivation, and state of mind.

**B. Briefing is one-way.** After the morning briefing is generated there is no mechanism
for the researcher to provide context that shapes the day — things that didn't make it
into the voice logs, last-minute changes, or gut-feel priorities. The briefing is read,
not interacted with.

---

## Scope

### Part A — Voice context in schedule

- `routers/chat.py` (`_run_briefing_pipeline`): pass `morning_intake` and `voice_notes`
  when calling `generate_schedule()`
- `routers/briefing.py` (cache-miss path, ~line 170): same update — second independent
  call site for `generate_schedule()` that must also receive the new parameters
- `anthropic_service.py` (`generate_schedule`): accept the two new parameters and
  substitute them into the skill
- `context/skills/schedule.md`: add top-level context blocks for `{{MORNING_INTAKE}}`
  and `{{VOICE_NOTES}}`; add two scheduling rules

### Part B — Conversational follow-up

- `context/skills/morning_briefing.md`: add Follow-up section instruction
- `context/skills/briefing_followup.md`: new skill (addendum generation)
- `routers/chat.py`: new `POST /api/briefing/followup` endpoint
- `frontend/index.html` + `frontend/app.js`: follow-up question display + input + addendum render

---

## Part A Design

### What changes in `generate_schedule()` (`anthropic_service.py`)

Add two optional string parameters with empty-string defaults:

```python
def generate_schedule(
    tasks: str,
    calendar_today: str,
    morning_intake: str = "",
    voice_notes: str = "",
) -> str:
```

Pass all four into the skill substitutions:

```python
load_skill("schedule", {
    "CURRENT_DATE": ...,
    "TASK_LIST": tasks,
    "CALENDAR_TODAY": calendar_today,
    "MORNING_INTAKE": morning_intake,
    "VOICE_NOTES": voice_notes,
})
```

### What changes in the two `generate_schedule()` call sites

There are two independent call sites. Both must be updated identically.

**`routers/chat.py` — `_run_briefing_pipeline()` (~line 49):**

```python
from services.voice_service import get_voice_logs_since_last_briefing

schedule = generate_schedule(
    tasks=context.get("tasks", "(none)"),
    calendar_today=context.get("calendar_today", "(none)"),
    morning_intake=context.get("morning_intake", ""),
    voice_notes=get_voice_logs_since_last_briefing(),
)
```

**`routers/briefing.py` — cache-miss path (~line 173):**

Same change: pass `morning_intake` from the context dict and call
`get_voice_logs_since_last_briefing()`. The import of `get_voice_logs_since_last_briefing`
must be added to this file as well.

### What changes in `schedule.md`

`{{MORNING_INTAKE}}` already exists at line 66 inside a rule body. `{{TASK_LIST}}` and
`{{CALENDAR_TODAY}}` each have a top-level context block near the top of the skill.

Add two top-level context blocks in the same pattern (after `{{CALENDAR_TODAY}}`):

```
## Morning intake
{{MORNING_INTAKE}}

## Voice notes since last briefing
{{VOICE_NOTES}}
```

The existing `{{MORNING_INTAKE}}` reference in the rule body at line 66 stays in place —
the top-level block provides the full content for the model to read.

Add two scheduling rules to the existing rule set:

1. **Energy-sensitive placement** — if morning intake or voice notes signal low energy,
   fatigue, or poor focus: front-load lighter tasks and admin; protect deep-work slots
   for when the researcher says they feel ready. If energy and motivation are high:
   schedule deep-work blocks early.

2. **No breaks after lunch** — coffee breaks and social breaks appear only in the morning
   session (before 12:30). Post-lunch blocks are work or end-of-day wrap-up only.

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

The follow-up question is generated fresh each time based on the briefing content.
It appears as the last element of the output, after all five sections.

### New skill: `context/skills/briefing_followup.md`

Placeholders: `{{CURRENT_DATE}}`, `{{BRIEFING}}`, `{{USER_RESPONSE}}`

Expected input: ~1500 tokens (full briefing + user response). Output budget: 400 tokens.

Output: a short addendum (3–5 bullets) incorporating the user's response.
Cover only what the response actually changes or adds — do not restate the original
briefing. Focus on: adjusted priorities, tasks to add or drop, energy or timing
considerations worth noting.

### New endpoint: `POST /api/briefing/followup` (`routers/chat.py`)

Request body:

```python
class FollowupRequest(BaseModel):
    briefing: str
    user_response: str
```

Handler:
1. Load `briefing_followup` skill with `CURRENT_DATE`, `BRIEFING`, `USER_RESPONSE`
2. Call Claude (max_tokens=400)
3. Return `{"addendum": str}`

Stateless — no server-side session. The briefing text is passed in the request body.

### Frontend changes

**Parsing the follow-up question** (`app.js`):

After `generateBriefing()` receives the briefing text, extract the follow-up block.
Use a regex that handles both Unix and Windows line endings:

```js
const followupMatch = briefingText.match(/---\r?\n\*\*Follow-up:\*\* (.+)/);
```

If a match is found, populate `#followup-question` and show `#briefing-followup`.
If no match (e.g. output truncated), the div stays hidden — graceful degradation.

**Submitting the response** (`app.js`):

On submit, POST `{briefing, user_response}` to `/api/briefing/followup`. Show a
loading state on the button. On response, render the addendum in `#briefing-addendum`
(parse as markdown, same renderer used for the briefing). Hide the input after
submission.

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

Styling follows existing dark-mode CSS conventions in `styles.css`.

---

## Data flow

```
_run_briefing_pipeline()                         ← routers/chat.py
  ├── build_morning_context()                    → context dict (includes morning_intake)
  ├── generate_morning_briefing(context)         → briefing text (with Follow-up block)
  ├── get_voice_logs_since_last_briefing()       ← new call
  └── generate_schedule(tasks, calendar,         ← now receives morning_intake + voice_notes
        morning_intake, voice_notes)

GET /api/briefing/morning (cache-miss path)      ← routers/briefing.py ~line 170
  ├── build_morning_context()
  ├── generate_morning_briefing(context)
  ├── get_voice_logs_since_last_briefing()       ← new call (same as above)
  └── generate_schedule(tasks, calendar,         ← same update required here
        morning_intake, voice_notes)

POST /api/briefing/followup                      ← routers/chat.py
  ├── load_skill("briefing_followup", {...})
  └── returns {"addendum": str}
```

---

## Error handling

- If `get_voice_logs_since_last_briefing()` returns empty string, `{{VOICE_NOTES}}`
  renders as empty — schedule proceeds unchanged (same behaviour as today).
- If `morning_intake` is not in the context dict, defaults to `""` — no KeyError.
- If the briefing text has no Follow-up block, the follow-up UI stays hidden — no JS error.
- If `/api/briefing/followup` fails, show an inline error message in the follow-up div.
  Do not crash the briefing panel.

---

## Testing

| Test | File | What it verifies |
|------|------|-----------------|
| `test_generate_schedule_passes_morning_intake` | `tests/test_schedule_voice_context.py` | `generate_schedule()` substitutes `MORNING_INTAKE` and `VOICE_NOTES` into the skill call |
| `test_generate_schedule_defaults_empty` | same | Missing params default to `""`, no KeyError |
| `test_briefing_pipeline_passes_voice_context_to_schedule` | same | `_run_briefing_pipeline()` in `chat.py` calls `generate_schedule()` with `morning_intake` and `voice_notes` kwargs (both mocked) |
| `test_briefing_morning_cache_miss_passes_voice_context` | same | `GET /api/briefing/morning` cache-miss path in `briefing.py` also calls `generate_schedule()` with both new kwargs |
| `test_briefing_followup_skill_exists` | same | `briefing_followup.md` exists and contains `{{CURRENT_DATE}}`, `{{BRIEFING}}`, `{{USER_RESPONSE}}` |
| `test_followup_endpoint_returns_addendum` | same | `POST /api/briefing/followup` returns `{"addendum": str}` (Claude mocked) |

---

## Out of scope

- Storing the addendum to the daily log
- Multi-turn follow-up conversation (one round only)
- Voice input for the follow-up response
- Changing the schedule skill's time window or task format
