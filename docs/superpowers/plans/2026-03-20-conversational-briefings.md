# Conversational Briefings Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Wire voice-log context into the schedule generator so task placement reflects the researcher's current energy, and add a one-round follow-up input below the briefing so the researcher can surface anything the briefing missed.

**Architecture:** Part A adds two optional parameters to `generate_schedule()` and wires them up at both call sites (`routers/chat.py` and `routers/briefing.py`), then updates `schedule.md` with context blocks and two new scheduling rules. Part B creates a new `briefing_followup.md` skill, a new `POST /api/briefing/followup` endpoint, and adds a follow-up question + addendum UI below the briefing panel.

**Tech Stack:** FastAPI, Pydantic, Anthropic Python SDK, vanilla JS + marked.js (already in use), pytest

---

## File Map

| File | Change |
|------|--------|
| `services/anthropic_service.py` | Add `morning_intake` and `voice_notes` params to `generate_schedule()` |
| `routers/chat.py` | Wire new params in `_run_briefing_pipeline()`; add `POST /api/briefing/followup` endpoint |
| `routers/briefing.py` | Wire new params in cache-miss path (~line 170) |
| `context/skills/schedule.md` | Add top-level context blocks for MORNING_INTAKE and VOICE_NOTES; add 2 rules; update header comment |
| `context/skills/morning_briefing.md` | Append Follow-up section instruction |
| `context/skills/briefing_followup.md` | Create new skill file |
| `frontend/index.html` | Add follow-up and addendum divs inside `.brief-scrollable` |
| `frontend/app.js` | Parse follow-up from briefing text; handle submit; render addendum |
| `tests/test_schedule_voice_context.py` | New — 6 unit/integration tests |

---

## Part A — Voice context in schedule

### Task 1: Extend `generate_schedule()` signature

**Files:**
- Modify: `services/anthropic_service.py:163-179`
- Test: `tests/test_schedule_voice_context.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_schedule_voice_context.py`:

```python
"""
Tests for voice-context wiring in generate_schedule() and the briefing pipeline.
"""
import pytest
from unittest.mock import patch, MagicMock


# ---------------------------------------------------------------------------
# generate_schedule() — signature and substitution
# ---------------------------------------------------------------------------

@patch("services.anthropic_service._client")
@patch("services.anthropic_service.load_skill")
def test_generate_schedule_passes_morning_intake(mock_load_skill, mock_client):
    """generate_schedule() substitutes MORNING_INTAKE and VOICE_NOTES into the skill."""
    mock_load_skill.return_value = "rendered prompt"
    mock_resp = MagicMock()
    mock_resp.content = [MagicMock(text="| 09:30 | Morning start |")]
    mock_client.return_value.messages.create.return_value = mock_resp

    from services.anthropic_service import generate_schedule
    generate_schedule(
        tasks="- Task A",
        calendar_today="10:00 Meeting",
        morning_intake="Feeling good, high energy.",
        voice_notes="Reminded myself to focus on writing.",
    )

    _, kwargs = mock_load_skill.call_args
    subs = mock_load_skill.call_args[0][1]  # positional: skill_name, substitutions
    assert subs["MORNING_INTAKE"] == "Feeling good, high energy."
    assert subs["VOICE_NOTES"] == "Reminded myself to focus on writing."


@patch("services.anthropic_service._client")
@patch("services.anthropic_service.load_skill")
def test_generate_schedule_defaults_empty(mock_load_skill, mock_client):
    """generate_schedule() called with only 2 args — no KeyError, defaults to empty string."""
    mock_load_skill.return_value = "rendered prompt"
    mock_resp = MagicMock()
    mock_resp.content = [MagicMock(text="| 09:30 | Morning start |")]
    mock_client.return_value.messages.create.return_value = mock_resp

    from services.anthropic_service import generate_schedule
    # Must not raise
    generate_schedule(tasks="- Task A", calendar_today="(none)")

    subs = mock_load_skill.call_args[0][1]
    assert subs["MORNING_INTAKE"] == ""
    assert subs["VOICE_NOTES"] == ""
```

- [ ] **Step 2: Run tests — verify they fail**

```bash
python -m pytest tests/test_schedule_voice_context.py::test_generate_schedule_passes_morning_intake tests/test_schedule_voice_context.py::test_generate_schedule_defaults_empty -v
```

Expected: 2 FAILED (TypeError — unexpected keyword arguments)

- [ ] **Step 3: Update `generate_schedule()` in `services/anthropic_service.py`**

Replace lines 163–179:

```python
def generate_schedule(
    tasks: str,
    calendar_today: str,
    morning_intake: str = "",
    voice_notes: str = "",
) -> str:
    system_prompt = load_skill("schedule", {
        "CURRENT_DATE":   date.today().strftime("%A %d %B %Y"),
        "TASK_LIST":      tasks,
        "CALENDAR_TODAY": calendar_today,
        "MORNING_INTAKE": morning_intake,
        "VOICE_NOTES":    voice_notes,
    })
    try:
        response = _client().messages.create(
            model=_MODEL,
            max_tokens=800,
            system=system_prompt,
            messages=[{"role": "user", "content": "Generate today's schedule."}],
        )
        return response.content[0].text
    except Exception as exc:
        logger.error("generate_schedule failed: %s", exc)
        return f"Error generating schedule: {exc}"
```

- [ ] **Step 4: Run tests — verify they pass**

```bash
python -m pytest tests/test_schedule_voice_context.py::test_generate_schedule_passes_morning_intake tests/test_schedule_voice_context.py::test_generate_schedule_defaults_empty -v
```

Expected: 2 PASSED

- [ ] **Step 5: Commit**

```bash
git add services/anthropic_service.py tests/test_schedule_voice_context.py
git commit -m "feat: add morning_intake and voice_notes params to generate_schedule()"
```

---

### Task 2: Wire call sites in `chat.py` and `briefing.py`

**Files:**
- Modify: `routers/chat.py:49-52`
- Modify: `routers/briefing.py:170-176`
- Test: `tests/test_schedule_voice_context.py`

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_schedule_voice_context.py`:

```python
# ---------------------------------------------------------------------------
# Call-site wiring — both routers must pass the new kwargs
# ---------------------------------------------------------------------------

@patch("routers.chat.get_voice_logs_since_last_briefing", return_value="voice log content")
@patch("routers.chat.generate_schedule", return_value="| 09:30 | Morning start |")
@patch("routers.chat.generate_morning_briefing", return_value="Briefing text\n\n---\n**Follow-up:** Test?")
@patch("routers.chat.build_morning_context", return_value={
    "tasks": "- Task A",
    "calendar_today": "10:00 Meeting",
    "morning_intake": "High energy today.",
    "token_estimate": 100,
})
@patch("routers.chat.save_briefing_cache")
def test_briefing_pipeline_passes_voice_context_to_schedule(
    mock_cache, mock_context, mock_briefing, mock_schedule, mock_voice
):
    """_run_briefing_pipeline() passes morning_intake and voice_notes to generate_schedule()."""
    from routers.chat import _run_briefing_pipeline
    _run_briefing_pipeline()

    mock_schedule.assert_called_once_with(
        tasks="- Task A",
        calendar_today="10:00 Meeting",
        morning_intake="High energy today.",
        voice_notes="voice log content",
    )


@patch("routers.briefing.get_voice_logs_since_last_briefing", return_value="voice log content")
@patch("routers.briefing.generate_schedule", return_value="| 09:30 | Morning start |")
@patch("routers.briefing.generate_morning_briefing", return_value="Briefing text\n\n---\n**Follow-up:** Test?")
@patch("routers.briefing.build_morning_context", return_value={
    "tasks": "- Task A",
    "calendar_today": "10:00 Meeting",
    "morning_intake": "High energy today.",
    "token_estimate": 100,
})
@patch("routers.briefing.save_briefing_cache")
@patch("routers.briefing.load_cached_briefing", return_value=None)
def test_briefing_morning_cache_miss_passes_voice_context(
    mock_load_cache, mock_save_cache, mock_context, mock_briefing, mock_schedule, mock_voice
):
    """briefing.py cache-miss path also passes morning_intake and voice_notes to generate_schedule()."""
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    resp = client.get("/api/briefing/morning")
    assert resp.status_code == 200

    mock_schedule.assert_called_once_with(
        tasks="- Task A",
        calendar_today="10:00 Meeting",
        morning_intake="High energy today.",
        voice_notes="voice log content",
    )
```

- [ ] **Step 2: Run tests — verify they fail**

```bash
python -m pytest tests/test_schedule_voice_context.py::test_briefing_pipeline_passes_voice_context_to_schedule tests/test_schedule_voice_context.py::test_briefing_morning_cache_miss_passes_voice_context -v
```

Expected: 2 FAILED (generate_schedule called with wrong number of args / missing kwargs)

- [ ] **Step 3: Update `_run_briefing_pipeline()` in `routers/chat.py`**

At the top of `chat.py`, add to the existing import block:

```python
from services.voice_service import get_voice_logs_since_last_briefing
```

Replace lines 49–52 (the `generate_schedule(...)` call inside `_run_briefing_pipeline`):

```python
    schedule = generate_schedule(
        tasks=context.get("tasks", "(none)"),
        calendar_today=context.get("calendar_today", "(none)"),
        morning_intake=context.get("morning_intake", ""),
        voice_notes=get_voice_logs_since_last_briefing(),
    )
```

- [ ] **Step 4: Update cache-miss path in `routers/briefing.py`**

At line 170, the cache-miss block uses an inline import. Add `get_voice_logs_since_last_briefing` to it:

```python
        from services.anthropic_service import generate_morning_briefing, generate_schedule
        from services.voice_service import get_voice_logs_since_last_briefing
```

Replace lines 173–176 (the `generate_schedule(...)` call):

```python
        schedule = generate_schedule(
            tasks=context.get("tasks", "(none)"),
            calendar_today=context.get("calendar_today", "(none)"),
            morning_intake=context.get("morning_intake", ""),
            voice_notes=get_voice_logs_since_last_briefing(),
        )
```

- [ ] **Step 5: Run tests — verify they pass**

```bash
python -m pytest tests/test_schedule_voice_context.py -v
```

Expected: 4 PASSED

- [ ] **Step 6: Run full suite — no regressions**

```bash
python -m pytest tests/ -v
```

Expected: all previously passing tests still pass.

- [ ] **Step 7: Commit**

```bash
git add routers/chat.py routers/briefing.py tests/test_schedule_voice_context.py
git commit -m "feat: wire morning_intake and voice_notes into schedule generation"
```

---

### Task 3: Update `schedule.md` skill

**Files:**
- Modify: `context/skills/schedule.md`

No code tests — the skill file is a prompt template. Correctness is verified by reading the output.

- [ ] **Step 1: Update the header comment**

Replace line 4–5:

```
# NOTE: This skill intentionally receives NO emails, NO project details, NO chat history.
# It only needs tasks + calendar to do its job. Keep it that way.
```

With:

```
# NOTE: This skill receives tasks, calendar, morning intake, and recent voice notes.
# It does NOT receive emails, project details, or chat history. Keep it that way.
```

- [ ] **Step 2: Add context blocks for MORNING_INTAKE and VOICE_NOTES**

After line 15 (`{{TASK_LIST}}`), add:

```markdown

## Morning intake
{{MORNING_INTAKE}}

## Voice notes since last briefing
{{VOICE_NOTES}}
```

- [ ] **Step 3: Add two scheduling rules**

After the "Low energy / difficult days" rule block (currently ending at line 68, after `Add a note at the top: "⚠️ Adjusted for low energy day."`), add:

```markdown

### Energy-sensitive task placement

Use energy and motivation signals from `{{MORNING_INTAKE}}` and `{{VOICE_NOTES}}` to
inform task placement:
- High energy / high motivation → schedule deep-work and writing blocks early (10:00–12:00).
- Low energy, tired, or distracted → front-load admin, reading, and lighter tasks;
  protect the afternoon for when focus may improve.
- If the researcher mentions a specific topic they are motivated to work on, prioritise it.

### No breaks after lunch

Coffee breaks (`Break — coffee`) and stretch breaks (`Break — stretch`) appear only in
the morning session (before 12:30). After lunch, blocks are work only, the mandatory
physical break, or the end-of-day wrap. Do not insert desk breaks in the afternoon.
```

- [ ] **Step 4: Commit**

```bash
git add context/skills/schedule.md
git commit -m "feat: add voice context and scheduling rules to schedule.md skill"
```

---

## Part B — Conversational follow-up

### Task 4: Create `briefing_followup.md` skill and test it exists

**Files:**
- Create: `context/skills/briefing_followup.md`
- Test: `tests/test_schedule_voice_context.py`

- [ ] **Step 1: Write the failing test**

Append to `tests/test_schedule_voice_context.py`:

```python
# ---------------------------------------------------------------------------
# briefing_followup.md skill exists with correct placeholders
# ---------------------------------------------------------------------------

def test_briefing_followup_skill_exists():
    """briefing_followup.md exists and contains all three required placeholders."""
    from pathlib import Path
    skill_path = Path("context/skills/briefing_followup.md")
    assert skill_path.exists(), "context/skills/briefing_followup.md not found"
    content = skill_path.read_text(encoding="utf-8")
    assert "{{CURRENT_DATE}}" in content
    assert "{{BRIEFING}}" in content
    assert "{{USER_RESPONSE}}" in content
```

- [ ] **Step 2: Run test — verify it fails**

```bash
python -m pytest tests/test_schedule_voice_context.py::test_briefing_followup_skill_exists -v
```

Expected: FAILED (file not found)

- [ ] **Step 3: Create `context/skills/briefing_followup.md`**

```markdown
# Skill: Briefing Follow-up Addendum
# Called by: POST /api/briefing/followup
# Input tokens: ~1,500 | Output budget: 400 tokens
# Loaded as: system prompt. User message is always "Please produce the addendum."

You are a research assistant. The researcher has just read their morning briefing and
provided a response to the follow-up question. Produce a short addendum that incorporates
their input.

Today is {{CURRENT_DATE}}.

## This morning's briefing
{{BRIEFING}}

## Researcher's response
{{USER_RESPONSE}}

---

## Your task

Write 3–5 bullet points that incorporate the researcher's response into the day's plan.
Cover only what their response actually changes or adds — do not restate the original
briefing. Focus on:
- Adjusted task priorities or focus
- Tasks to add, drop, or reschedule
- Energy or timing considerations worth noting
- Anything the researcher flagged that the briefing missed

## Rules
- Bullets only. No prose introduction, no heading, no conclusion.
- Be specific — name tasks and projects where relevant.
- If the response adds no new information, say: "No adjustments needed — proceed as briefed."
- Maximum 5 bullets.
```

- [ ] **Step 4: Run test — verify it passes**

```bash
python -m pytest tests/test_schedule_voice_context.py::test_briefing_followup_skill_exists -v
```

Expected: PASSED

- [ ] **Step 5: Commit**

```bash
git add context/skills/briefing_followup.md tests/test_schedule_voice_context.py
git commit -m "feat: add briefing_followup.md skill"
```

---

### Task 5: Add `POST /api/briefing/followup` endpoint

**Files:**
- Modify: `routers/chat.py`
- Test: `tests/test_schedule_voice_context.py`

- [ ] **Step 1: Write the failing test**

Append to `tests/test_schedule_voice_context.py`:

```python
# ---------------------------------------------------------------------------
# POST /api/briefing/followup endpoint
# ---------------------------------------------------------------------------

@patch("services.anthropic_service.load_skill", return_value="rendered prompt")
@patch("services.anthropic_service._client")
def test_followup_endpoint_returns_addendum(mock_client, mock_load_skill):
    """POST /api/briefing/followup returns {"addendum": str}."""
    mock_resp = MagicMock()
    mock_resp.content = [MagicMock(text="- Focus on writing today\n- Drop the admin task")]
    mock_client.return_value.messages.create.return_value = mock_resp

    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    resp = client.post("/api/briefing/followup", json={
        "briefing": "Today's briefing text...",
        "user_response": "I want to prioritise writing.",
    })
    assert resp.status_code == 200
    body = resp.json()
    assert "addendum" in body
    assert isinstance(body["addendum"], str)
    assert len(body["addendum"]) > 0
```

- [ ] **Step 2: Run test — verify it fails**

```bash
python -m pytest tests/test_schedule_voice_context.py::test_followup_endpoint_returns_addendum -v
```

Expected: FAILED (404 — route not found)

- [ ] **Step 3: Add the endpoint to `routers/chat.py`**

Add this Pydantic model near the top of `chat.py`, after the existing model definitions:

```python
class FollowupRequest(BaseModel):
    briefing: str
    user_response: str
```

Add this endpoint after the `briefing_regenerate` function:

```python
@router.post("/api/briefing/followup")
async def briefing_followup(req: FollowupRequest):
    """Generate a short addendum from a researcher follow-up response."""
    try:
        from services.anthropic_service import load_skill
        system_prompt = load_skill("briefing_followup", {
            "CURRENT_DATE":    datetime.date.today().strftime("%A %d %B %Y"),
            "BRIEFING":        req.briefing,
            "USER_RESPONSE":   req.user_response,
        })
        from services.anthropic_service import _client, _MODEL
        response = _client().messages.create(
            model=_MODEL,
            max_tokens=400,
            system=system_prompt,
            messages=[{"role": "user", "content": "Please produce the addendum."}],
        )
        return {"addendum": response.content[0].text.strip()}
    except Exception as exc:
        logger.error("briefing_followup failed: %s", exc)
        return JSONResponse(status_code=500, content={"error": str(exc)})
```

- [ ] **Step 4: Run test — verify it passes**

```bash
python -m pytest tests/test_schedule_voice_context.py::test_followup_endpoint_returns_addendum -v
```

Expected: PASSED

- [ ] **Step 5: Run full suite**

```bash
python -m pytest tests/ -v
```

Expected: all previously passing tests still pass.

- [ ] **Step 6: Commit**

```bash
git add routers/chat.py tests/test_schedule_voice_context.py
git commit -m "feat: add POST /api/briefing/followup endpoint"
```

---

### Task 6: Update `morning_briefing.md` to end with a Follow-up question

**Files:**
- Modify: `context/skills/morning_briefing.md`

- [ ] **Step 1: Append the Follow-up instruction to `morning_briefing.md`**

After the last line of the Rules section (currently: `- The briefing should be readable in under 2 minutes`), add:

```markdown

---

## Follow-up question

End every briefing with exactly this block — no exceptions, even if the briefing is short:

---
**Follow-up:** [One specific, context-driven question about something uncertain, unresolved,
or worth surfacing from today's briefing. Calibrate it to what would most help the
researcher start the day well — e.g. a task with unclear scope, a risk they should
think about, a decision they mentioned. Do not use a generic question like "Anything else?"]
```

- [ ] **Step 2: Commit**

```bash
git add context/skills/morning_briefing.md
git commit -m "feat: add context-dependent follow-up question to morning briefing"
```

---

### Task 7: Frontend — follow-up input and addendum

**Files:**
- Modify: `frontend/index.html`
- Modify: `frontend/app.js`

- [ ] **Step 1: Add follow-up and addendum divs to `index.html`**

Inside `#panel-brief`, after the closing `</div>` of `.brief-scrollable` (line 141) and before `<div class="brief-footer">` (line 142), add:

```html
      <div id="briefing-followup" class="brief-followup hidden">
        <p id="followup-question" class="followup-question"></p>
        <textarea id="followup-input" class="followup-input" rows="3"
                  placeholder="Your response…"></textarea>
        <button id="followup-submit" class="btn btn-primary btn-sm">Add context</button>
        <div id="followup-error" class="briefing-error-bar hidden" role="alert"></div>
      </div>

      <div id="briefing-addendum" class="brief-addendum hidden">
        <div class="brief-card-label">Updated priorities</div>
        <div id="addendum-content" class="brief-card-content prose"></div>
      </div>
```

- [ ] **Step 2: Add CSS to `frontend/styles.css`**

Add at the end of the file:

```css
.brief-followup {
  padding: 12px 16px;
  border-top: 1px solid var(--border);
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.followup-question {
  font-size: 13px;
  font-style: italic;
  color: var(--text-secondary, #aaa);
  margin: 0;
}
.followup-input {
  width: 100%;
  background: var(--bg-secondary, #1e1e1e);
  color: var(--text, #eee);
  border: 1px solid var(--border, #444);
  border-radius: 4px;
  padding: 6px 8px;
  font-size: 13px;
  resize: vertical;
  box-sizing: border-box;
}
.brief-addendum {
  padding: 12px 16px;
  border-top: 1px solid var(--border);
}
```

- [ ] **Step 3: Add `_extractFollowup()` and `_showFollowup()` methods to `app.js`**

Add inside the `App` object (e.g. after `_applyBriefingData`):

```js
  _extractFollowup(briefingText) {
    // Extract the Follow-up block from the raw briefing text.
    // The block is delimited by: ---\n**Follow-up:** <question>
    const match = briefingText.match(/---\r?\n\*\*Follow-up:\*\* (.+)/);
    return match ? match[1].trim() : null;
  },

  _showFollowup(question, rawBriefing) {
    const container = document.getElementById('briefing-followup');
    const qEl       = document.getElementById('followup-question');
    const submitBtn = document.getElementById('followup-submit');
    const errEl     = document.getElementById('followup-error');
    if (!container || !qEl) return;

    qEl.textContent = question;
    container.classList.remove('hidden');

    submitBtn.addEventListener('click', async () => {
      const userResponse = document.getElementById('followup-input').value.trim();
      if (!userResponse) return;

      submitBtn.disabled = true;
      submitBtn.textContent = 'Adding…';
      errEl.classList.add('hidden');

      try {
        const data = await this._fetch('/api/briefing/followup', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ briefing: rawBriefing, user_response: userResponse }),
        });
        if (data.error) throw new Error(data.error);

        // Render addendum
        const addendumEl = document.getElementById('briefing-addendum');
        const contentEl  = document.getElementById('addendum-content');
        if (addendumEl && contentEl) {
          contentEl.innerHTML = marked.parse(data.addendum || '');
          addendumEl.classList.remove('hidden');
        }

        // Hide the input after successful submission
        container.classList.add('hidden');
      } catch (err) {
        errEl.textContent = `Could not add context: ${err.message}`;
        errEl.classList.remove('hidden');
        submitBtn.disabled = false;
        submitBtn.textContent = 'Add context';
      }
    }, { once: true });
  },
```

- [ ] **Step 4: Call `_showFollowup()` from `_applyBriefingData()`**

Inside `_applyBriefingData(data)`, after `this._renderBriefPanel();` (approximately line 302), add:

```js
    // Show follow-up question if present
    const rawBriefing = data.briefing || '';
    const followupQ = this._extractFollowup(rawBriefing);
    if (followupQ) {
      // Reset state: hide addendum, clear input
      document.getElementById('briefing-addendum')?.classList.add('hidden');
      document.getElementById('followup-input') && (document.getElementById('followup-input').value = '');
      this._showFollowup(followupQ, rawBriefing);
    } else {
      document.getElementById('briefing-followup')?.classList.add('hidden');
    }
```

- [ ] **Step 5: Commit**

```bash
git add frontend/index.html frontend/app.js frontend/styles.css
git commit -m "feat: add follow-up question input and addendum panel to briefing"
```

---

### Task 8: Manual smoke test

No automated tests for the full end-to-end UI flow. Verify manually:

- [ ] Start ResearchDesk (`python main.py`)
- [ ] Click **Generate Briefing** — confirm a follow-up question appears below the briefing cards
- [ ] Type a response and click **Add context** — confirm the addendum appears below
- [ ] Check the schedule panel — confirm the schedule layout reflects any energy/motivation signals if a morning check-in was recorded
- [ ] Regenerate briefing — confirm follow-up resets (input cleared, addendum hidden)

---

## Notes for implementer

- **`_MODEL` and `_client` in `anthropic_service.py`** are module-level — import them directly in `chat.py`: `from services.anthropic_service import _client, _MODEL`. They are not public API but are used by sibling functions in the same pattern.
- **`marked.parse()`** is available globally in the browser (loaded via CDN at the bottom of `index.html`). The briefing panel already uses it — safe to call in the addendum render.
- **`{ once: true }`** on the submit event listener prevents duplicate submissions if the DOM node persists across regenerations — essential.
- **The follow-up block in briefing text** starts with `---\n**Follow-up:**`. The regex `_extractFollowup()` does not strip this from the briefing before sending to `_showFollowup` — the raw briefing (including the follow-up block) is what gets sent to `/api/briefing/followup`. This is intentional: the Claude prompt includes the full briefing for context.
- **Patch targets for tests**: `routers.chat.generate_schedule` patches the *reference* in `chat.py`'s namespace, not the original function — this is the correct pattern for mocking imported names.
