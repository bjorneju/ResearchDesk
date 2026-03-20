# Task Completeness Flagging & AI Suggestions Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Detect tasks missing project, due date, or estimate; flag them visually on cards; offer AI-suggested values per-task (side panel) and in bulk (review panel).

**Architecture:** Frontend detects missing fields deterministically in `_parseTasks()` — no API call. Backend provides AI suggestions via a new `POST /api/tasks/suggest-fields` endpoint that calls Claude with the task title and available projects. Frontend caches suggestions by task title to avoid duplicate calls within a session.

**Tech Stack:** FastAPI (Python), plain ES2022 JS (no framework), Anthropic SDK (`anthropic` package), CSS custom properties.

**Spec:** `docs/superpowers/specs/2026-03-20-task-completeness-design.md`

---

## File Map

| File | What changes |
|---|---|
| `services/anthropic_service.py` | Add `suggest_task_fields()` function |
| `routers/chat.py` | Add `POST /api/tasks/suggest-fields` endpoint + import |
| `frontend/app.js` | `_parseTasks()`, state, `_makeTaskCard()`, `_makeKanbanCard()`, `_renderSidePanelTask()`, `_saveSidePanelTask()`, `openSidePanel()`, new `_renderSidePanelReview()`, `_renderAllTaskViews()` |
| `frontend/styles.css` | `.tag-incomplete` amber pill, `.review-row` list item |
| `frontend/index.html` | "Review tasks" button in tasks panel header |

---

## Task 1: Service function — `suggest_task_fields()`

**Files:**
- Modify: `services/anthropic_service.py` (append after `update_task_list`)

The function takes a task title, a dict of already-filled fields, a list of known project names, and today's date. It calls Claude with `max_tokens=200` and an inline prompt instructing it to return a raw JSON object — no fences, no prose. It parses the response with `json.loads()` and raises `ValueError` on failure.

- [ ] **Step 1: Add the function**

Append to `services/anthropic_service.py`:

```python
def suggest_task_fields(
    title: str,
    existing: dict,
    projects: list[str],
    today: str,
) -> dict:
    """
    Suggest missing fields (project, dueDate, estimate) for a task.

    Args:
        title:    Task title text.
        existing: Dict with keys 'project', 'dueDate', 'estimate' — None for missing ones.
        projects: List of known project names the researcher uses.
        today:    Today's date as YYYY-MM-DD string.

    Returns:
        Dict with keys 'project', 'dueDate', 'estimate'.
        Missing fields get a suggested string value; already-filled fields get None.

    Raises:
        ValueError: If Claude returns unparseable JSON.
    """
    import json

    missing = [k for k, v in existing.items() if v is None]
    if not missing:
        return {"project": None, "dueDate": None, "estimate": None}

    projects_list = ", ".join(projects) if projects else "(none)"

    prompt = f"""You are helping fill in missing metadata for a research task.

Task title: "{title}"
Today's date: {today}
Known projects: {projects_list}

Already provided: {", ".join(f"{k}={v!r}" for k, v in existing.items() if v is not None) or "nothing"}
Missing fields to suggest: {", ".join(missing)}

Return ONLY a raw JSON object (no markdown fences, no explanation) with these exact keys:
- "project": string matching one of the known projects, or null if already provided
- "dueDate": string in YYYY-MM-DD format (pick a realistic near-future date), or null if already provided
- "estimate": string like "2h" or "90min" (any positive integer hours or minutes), or null if already provided

For already-provided fields, return null. For missing fields, return your best suggestion."""

    try:
        response = _client().messages.create(
            model=_MODEL,
            max_tokens=200,
            messages=[{"role": "user", "content": prompt}],
        )
        raw = response.content[0].text.strip()
        # Strip markdown fences if Claude ignores the instruction
        if raw.startswith("```"):
            raw = re.sub(r"^```[a-z]*\n?", "", raw)
            raw = re.sub(r"\n?```$", "", raw)
        return json.loads(raw)
    except Exception as exc:
        raise ValueError(f"suggest_task_fields: failed to parse Claude response: {exc}") from exc
```

- [ ] **Step 2: Verify with a quick smoke test**

Start the server (`python main.py`) and run from a Python shell:

```python
import sys; sys.path.insert(0, '.')
from services.anthropic_service import suggest_task_fields
result = suggest_task_fields(
    title="Draft protocol for qualitative study",
    existing={"project": None, "dueDate": None, "estimate": "2h"},
    projects=["CovertConsciousness", "PainWorld", "ResearchDesk"],
    today="2026-03-20",
)
print(result)
# Expected: dict with 'project' and 'dueDate' as strings, 'estimate' as None
assert isinstance(result, dict)
assert result.get("estimate") is None   # already provided
assert result.get("project") is not None  # should suggest one
```

- [ ] **Step 3: Commit**

```bash
git add services/anthropic_service.py
git commit -m "feat: add suggest_task_fields() service function"
```

---

## Task 2: Endpoint — `POST /api/tasks/suggest-fields`

**Files:**
- Modify: `routers/chat.py`

Add a Pydantic request model and endpoint. Returns 500 + `{"error": "..."}` on failure.

- [ ] **Step 1: Add the Pydantic model and endpoint**

In `routers/chat.py`, add the import at the top:

```python
from services.anthropic_service import (
    generate_morning_briefing,
    generate_schedule,
    chat as anthropic_chat,
    update_task_list,
    generate_project_brief,
    suggest_task_fields,          # ADD THIS
)
```

Then append after the `reconcile_tasks` endpoint:

```python
# ---------------------------------------------------------------------------
# POST /api/tasks/suggest-fields
# ---------------------------------------------------------------------------

class SuggestFieldsBody(BaseModel):
    title: str
    project: str | None = None
    dueDate: str | None = None
    estimate: str | None = None
    projects: list[str] = []


@router.post("/api/tasks/suggest-fields")
async def tasks_suggest_fields(body: SuggestFieldsBody):
    try:
        existing = {
            "project":  body.project,
            "dueDate":  body.dueDate,
            "estimate": body.estimate,
        }
        result = suggest_task_fields(
            title=body.title,
            existing=existing,
            projects=body.projects,
            today=datetime.date.today().strftime("%Y-%m-%d"),  # 'datetime' module imported at line 1; 'date' class is not imported directly
        )
        return result
    except ValueError as exc:
        logger.error("tasks_suggest_fields failed: %s", exc)
        return JSONResponse(status_code=500, content={"error": str(exc)})
    except Exception as exc:
        logger.error("tasks_suggest_fields failed: %s", exc)
        return JSONResponse(status_code=500, content={"error": str(exc)})
```

Note: `date` is already imported at line 1 of `routers/chat.py`.

- [ ] **Step 2: Verify the endpoint with curl**

```bash
curl -s -X POST http://localhost:8000/api/tasks/suggest-fields \
  -H "Content-Type: application/json" \
  -d '{
    "title": "Draft protocol for qualitative study",
    "project": null,
    "dueDate": null,
    "estimate": "2h",
    "projects": ["CovertConsciousness", "PainWorld", "ResearchDesk"]
  }' | python -m json.tool
```

Expected: JSON object with `project` and `dueDate` as non-null strings, `estimate` as `null`.

- [ ] **Step 3: Commit**

```bash
git add routers/chat.py
git commit -m "feat: add POST /api/tasks/suggest-fields endpoint"
```

---

## Task 3: Data model — extend `_parseTasks()` and add state cache

**Files:**
- Modify: `frontend/app.js`

Two changes in this task:
1. Add `suggestionCache: {}` to `this.state` (line ~16)
2. In `_parseTasks()` (line ~635): extract estimate, strip it from title, compute `incomplete` and `missingFields`

- [ ] **Step 1: Add `suggestionCache` to state**

In `frontend/app.js`, find the `state:` object (around line 13) and add one line:

```js
  state: {
    activeTab: 'all',
    sidePanel: null,
    projects: [],
    scheduleData: {},
    chatOpen: false,
    tasks: [],
    briefSections: null,
    rawTaskMarkdown: '',
    todayTaskTitles: [],
    suggestionCache: {},        // ADD THIS — keyed by task title
  },
```

- [ ] **Step 2: Extend `_parseTasks()` to extract estimate**

In `_parseTasks()`, after the due date extraction block (around line 673), add estimate extraction:

```js
      // Extract time estimate: ~2h, ~90min, ~2 h, ~90 min
      const estM = text.match(/~(\d+)\s*(h|min)\b/i);
      const estimate = estM ? `${estM[1]}${estM[2].toLowerCase()}` : null;
      if (estM) text = text.replace(estM[0], '').trim();
```

- [ ] **Step 3: Compute `incomplete` and `missingFields` in `_parseTasks()`**

Replace the final `tasks.push(...)` line (line ~684):

```js
      // Determine missing required fields (done tasks are exempt)
      const missingFields = [];
      if (status !== 'done') {
        if (!project)  missingFields.push('Project');
        if (!dueDate)  missingFields.push('Due date');
        if (!estimate) missingFields.push('Estimate');
      }
      const incomplete = missingFields.length > 0;

      tasks.push({
        id: `t${tasks.length}`,
        title: text,
        priority,
        status,
        project,
        dueDate,
        estimate,
        incomplete,
        missingFields,
      });
```

- [ ] **Step 4: Verify in browser console**

Open the app, open browser DevTools console, run:

```js
const tasks = ResearchDeskApp._parseTasks(ResearchDeskApp.state.rawTaskMarkdown);
const incomplete = tasks.filter(t => t.incomplete);
console.log('Incomplete tasks:', incomplete.length);
console.log('Sample:', incomplete[0]);
// Expected: tasks with missing project/dueDate/estimate have incomplete:true
// and missingFields like ["Project", "Due date"]
```

Also verify a task with `~2h` in the markdown has `estimate: "2h"` and the estimate text is stripped from `title`.

- [ ] **Step 5: Commit**

```bash
git add frontend/app.js
git commit -m "feat: parse task estimate, compute incomplete + missingFields"
```

---

## Task 4: Visual flagging — warning pill on task cards + CSS

**Files:**
- Modify: `frontend/app.js` (`_makeTaskCard`, `_makeKanbanCard`)
- Modify: `frontend/styles.css`

- [ ] **Step 1: Add `.tag-incomplete` CSS**

In `frontend/styles.css`, after line 897 (`.tag-done` rule), add:

```css
.tag-incomplete { background: var(--amber-lt); color: #854F0B; }
```

- [ ] **Step 2: Add warning pill to `_makeTaskCard()`**

In `_makeTaskCard()` (around line 798, after the `task.dueDate` pill block), add:

```js
    if (task.incomplete) {
      const pill = document.createElement('span');
      pill.className = 'tag-pill tag-incomplete';
      pill.textContent = `⚠ missing: ${task.missingFields.join(', ')}`;
      tags.appendChild(pill);
    }
```

- [ ] **Step 3: Add warning pill to `_makeKanbanCard()`**

In `_makeKanbanCard()` (around line 839, after the `task.dueDate` pill block — same pattern), add:

```js
    if (task.incomplete) {
      const pill = document.createElement('span');
      pill.className = 'tag-pill tag-incomplete';
      pill.textContent = `⚠ missing: ${task.missingFields.join(', ')}`;
      tags.appendChild(pill);
    }
```

- [ ] **Step 4: Verify visually**

Reload the app, navigate to the Tasks panel. Tasks without project/date/estimate should show an amber `⚠ missing: …` pill. Done tasks should have no such pill.

- [ ] **Step 5: Commit**

```bash
git add frontend/app.js frontend/styles.css
git commit -m "feat: add amber warning pill to incomplete task cards"
```

---

## Task 5: Side panel — estimate field, suggest button, autoSuggest

**Files:**
- Modify: `frontend/app.js` (`_renderSidePanelTask`, `openSidePanel`)

This task changes the `_renderSidePanelTask` signature to `(container, task, autoSuggest = false)` and adds the estimate input + suggest button.

- [ ] **Step 1: Update `openSidePanel()` to pass `autoSuggest`**

In `openSidePanel()` (around line 975), update the `'task'` branch:

```js
    if (type === 'task') {
      title.textContent = data.task.title ? 'Edit Task' : 'New Task';
      this._renderSidePanelTask(body, data.task, data.autoSuggest || false);  // CHANGED
    } else if (type === 'newtask') {
      title.textContent = 'New Task';
      this._renderSidePanelTask(body, { title: '', priority: data.priority || 'someday', status: 'todo', project: null, dueDate: null, estimate: null, incomplete: false, missingFields: [] });
    }
```

- [ ] **Step 2: Update `_renderSidePanelTask()` signature and add estimate field**

Change the function signature from `_renderSidePanelTask(container, task)` to `_renderSidePanelTask(container, task, autoSuggest = false)`.

In the `container.innerHTML` template (around line 1018), add the estimate field after the due date field and before notes:

```js
      <div class="sp-field">
        <label class="sp-label">Estimate</label>
        <input id="sp-estimate" class="sp-input" type="text"
          value="${this._esc(task.estimate || '')}"
          placeholder="e.g. 2h, 90min, 8h" />
      </div>
```

- [ ] **Step 3: Add "Suggest missing fields" button to the template**

In the same `container.innerHTML` template, after the estimate field and before `<div class="sp-actions">`, add:

```js
      ${task.incomplete ? `
      <div class="sp-field">
        <button id="sp-suggest" class="btn btn-ghost btn-sm">Suggest missing fields</button>
      </div>` : ''}
```

- [ ] **Step 4: Wire up the suggest button and autoSuggest logic**

After `container.innerHTML = ...` is set (after line 1054), add the suggest handler and autoSuggest trigger:

```js
    const _applySuggestions = (suggestions) => {
      if (suggestions.project && !task.project) {
        const sel = document.getElementById('sp-project');
        if (sel) sel.value = suggestions.project;
      }
      if (suggestions.dueDate && !task.dueDate) {
        const inp = document.getElementById('sp-due');
        if (inp) inp.value = suggestions.dueDate;
      }
      if (suggestions.estimate && !task.estimate) {
        const inp = document.getElementById('sp-estimate');
        if (inp) inp.value = suggestions.estimate;
      }
      const btn = document.getElementById('sp-suggest');
      if (btn) { btn.textContent = 'Suggestions applied'; btn.disabled = true; }
    };

    const _fetchSuggestions = async () => {
      const cached = this.state.suggestionCache[task.title];
      if (cached) { _applySuggestions(cached); return; }

      const btn = document.getElementById('sp-suggest');
      if (btn) { btn.textContent = 'Thinking…'; btn.disabled = true; }

      try {
        const data = await this._fetch('/api/tasks/suggest-fields', {
          method: 'POST',
          body: JSON.stringify({
            title: task.title,
            project: task.project || null,
            dueDate: task.dueDate || null,
            estimate: task.estimate || null,
            projects: this.state.projects,
          }),
        });
        if (data.error) throw new Error(data.error);
        this.state.suggestionCache[task.title] = data;
        _applySuggestions(data);
      } catch (err) {
        const btn2 = document.getElementById('sp-suggest');
        if (btn2) { btn2.textContent = 'Suggest missing fields'; btn2.disabled = false; }
        console.error('suggest-fields failed:', err.message);
      }
    };

    document.getElementById('sp-suggest')?.addEventListener('click', _fetchSuggestions);

    if (autoSuggest && task.incomplete) {
      _fetchSuggestions();
    }
```

- [ ] **Step 5: Verify in browser**

Open the edit panel for an incomplete task. Confirm:
- "Estimate" text input appears between due date and notes, pre-filled if already set
- "Suggest missing fields" button appears
- Clicking it shows "Thinking…" briefly, then fills in the missing inputs and changes to "Suggestions applied"
- Reopening the same task (before saving) shows suggestions already applied (cache hit)

Open an edit panel for a complete task — confirm no suggest button appears.

- [ ] **Step 6: Commit**

```bash
git add frontend/app.js
git commit -m "feat: add estimate field and suggest-missing-fields to task side panel"
```

---

## Task 6: Persist estimate through `_saveSidePanelTask()`

**Files:**
- Modify: `frontend/app.js` (`_saveSidePanelTask`)

- [ ] **Step 1: Read `sp-estimate` in both branches**

In `_saveSidePanelTask()` (line ~1066), add estimate reading after the existing field reads:

```js
    const newTitle    = document.getElementById('sp-title')?.value.trim()    || '';
    const newPriority = document.getElementById('sp-priority')?.value        || 'someday';
    const newStatus   = document.getElementById('sp-status')?.value          || 'todo';
    const newProject  = document.getElementById('sp-project')?.value         || null;
    const newDue      = document.getElementById('sp-due')?.value             || null;
    const newEstimate = document.getElementById('sp-estimate')?.value.trim() || null;  // ADD
```

- [ ] **Step 2: Include estimate in the `isNew` instruction branch**

In the `isNew === true` branch (around line 1076):

```js
      const parts = [`add task: '${newTitle}'`];
      if (newPriority !== 'someday') parts.push(`priority ${newPriority}`);
      if (newStatus !== 'todo')      parts.push(`status ${newStatus}`);
      if (newProject)                parts.push(`project ${newProject}`);
      if (newDue)                    parts.push(`due ${newDue}`);
      if (newEstimate)               parts.push(`estimate ~${newEstimate}`);  // ADD
      instruction = parts.join(', ');
```

- [ ] **Step 3: Include estimate in the `isNew === false` (edit) branch**

In the changes-detection block (around line 1084), after the `dueDate` change detection:

```js
      if ((newEstimate || '') !== (original.estimate || '')) {
        changes.push(newEstimate ? `set estimate to ~${newEstimate}` : 'remove estimate');
      }
```

- [ ] **Step 4: Verify round-trip in browser**

1. Open edit panel for a task without an estimate, type `3h` in the Estimate field, click Save
2. After save, confirm the task card now shows `~3h` stripped from display and `estimate: "3h"` on the task object:
   ```js
   ResearchDeskApp.state.tasks.find(t => t.title === 'Your task title')
   // Should show estimate: "3h", incomplete may now be false if other fields were filled
   ```
3. Reopen the task panel — estimate field should show `3h`

- [ ] **Step 5: Commit**

```bash
git add frontend/app.js
git commit -m "feat: persist estimate field through task save instruction"
```

---

## Task 7: Review button + count badge in HTML

**Files:**
- Modify: `frontend/index.html`
- Modify: `frontend/app.js` (`_renderAllTaskViews`, `_bindEvents`)

- [ ] **Step 1: Add "Review tasks" button to `index.html`**

In `frontend/index.html`, find the tasks panel header (around line 176):

```html
          <div class="add-task-footer">
            <button id="btn-add-task" class="btn btn-ghost btn-sm btn-add-task-single">+ Add Task</button>
          </div>
```

Change to:

```html
          <div class="add-task-footer">
            <button id="btn-add-task" class="btn btn-ghost btn-sm btn-add-task-single">+ Add Task</button>
            <button id="btn-review-tasks" class="btn btn-ghost btn-sm">Review tasks</button>
          </div>
```

- [ ] **Step 2: Wire up the button in `_bindEvents()`**

In `_bindEvents()` (around line 127), after the `btn-add-task` binding:

```js
    document.getElementById('btn-review-tasks')
      ?.addEventListener('click', () => this.openSidePanel('review', {}));
```

- [ ] **Step 3: Update badge count in `_renderAllTaskViews()`**

In `_renderAllTaskViews()` (around line 690), add after the existing render calls:

```js
  _renderAllTaskViews() {
    this.renderTaskSwimlanes();
    this.renderKanban();
    this._renderCompactSwimlanes();
    this._updateReviewBadge();          // ADD
  },

  _updateReviewBadge() {
    const count = this.state.tasks.filter(t => t.incomplete).length;
    const btn = document.getElementById('btn-review-tasks');
    if (!btn) return;
    btn.textContent = count > 0 ? `Review tasks (${count})` : 'Review tasks';
  },
```

- [ ] **Step 4: Verify in browser**

Reload the app, navigate to Tasks. The "Review tasks" button should appear next to "+ Add Task". The count badge should reflect the number of incomplete non-done tasks. After saving a task with all fields filled, the count should decrease.

- [ ] **Step 5: Commit**

```bash
git add frontend/index.html frontend/app.js
git commit -m "feat: add Review tasks button with incomplete count badge"
```

---

## Task 8: `_renderSidePanelReview()` + CSS

**Files:**
- Modify: `frontend/app.js` (`openSidePanel`, new `_renderSidePanelReview`)
- Modify: `frontend/styles.css`

- [ ] **Step 1: Add `.review-row` CSS**

In `frontend/styles.css`, after the `.tag-incomplete` rule added in Task 4:

```css
.review-row {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 4px;
  border-bottom: 1px solid var(--border);
  cursor: pointer;
  width: 100%;
  background: none;
  border-left: none;
  border-right: none;
  border-top: none;
  text-align: left;
  font-family: var(--font-body);
  font-size: 13px;
  color: var(--text);
}
.review-row:hover { background: var(--accent-lt); }
.review-row:last-child { border-bottom: none; }
.review-group-header {
  font-size: 11px;
  font-weight: 700;
  color: var(--muted);
  text-transform: uppercase;
  letter-spacing: 0.05em;
  padding: 12px 4px 4px;
}
```

- [ ] **Step 2: Add `'review'` branch to `openSidePanel()`**

In `openSidePanel()` (around line 984), add after the `'newtask'` branch:

```js
    } else if (type === 'review') {
      const count = this.state.tasks.filter(t => t.incomplete).length;
      title.textContent = `Incomplete Tasks (${count})`;
      this._renderSidePanelReview(body);
    }
```

- [ ] **Step 3: Implement `_renderSidePanelReview()`**

Add this method to the app object (after `_renderSidePanelTask` or near other panel methods):

```js
  _renderSidePanelReview(container) {
    const incomplete = this.state.tasks.filter(t => t.incomplete);

    if (!incomplete.length) {
      container.innerHTML = '<p class="sp-note" style="padding:16px 4px">All tasks are complete. Nothing to review.</p>';
      return;
    }

    // Group by number of missing fields (ascending — easiest to fix first)
    const groups = { 1: [], 2: [], 3: [] };
    for (const task of incomplete) {
      const n = task.missingFields.length;
      if (groups[n]) groups[n].push(task);
    }

    // Sort alphabetically within each group
    for (const arr of Object.values(groups)) {
      arr.sort((a, b) => a.title.localeCompare(b.title));
    }

    const labels = { 1: 'Missing 1 field', 2: 'Missing 2 fields', 3: 'Missing 3 fields' };
    container.innerHTML = '';

    for (const n of [1, 2, 3]) {
      const arr = groups[n];
      if (!arr.length) continue;

      const header = document.createElement('div');
      header.className = 'review-group-header';
      header.textContent = labels[n];
      container.appendChild(header);

      for (const task of arr) {
        const row = document.createElement('button');
        row.className = 'review-row';
        row.innerHTML = `
          <span style="flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${this._esc(task.title)}</span>
          <span class="tag-pill tag-incomplete" style="flex-shrink:0">⚠ ${task.missingFields.join(', ')}</span>`;
        row.addEventListener('click', () => {
          this.openSidePanel('task', { task, autoSuggest: true });
        });
        container.appendChild(row);
      }
    }
  },
```

- [ ] **Step 4: Verify in browser**

Click "Review tasks". The side panel should open showing incomplete tasks grouped by number of missing fields, alphabetically within each group. Clicking a row should open that task's edit panel with suggestions automatically loading (observe "Thinking…" on the suggest button briefly).

If there are tasks in the cache already (from earlier in the session), suggestions should apply instantly without a loading state.

- [ ] **Step 5: Commit**

```bash
git add frontend/app.js frontend/styles.css
git commit -m "feat: add review panel listing all incomplete tasks with auto-suggest"
```

---

## Final Verification

- [ ] **Full flow test**

1. Reload the app fresh (no session cache)
2. Navigate to Tasks — confirm incomplete tasks show amber `⚠ missing: …` pills
3. Click "Review tasks" — confirm panel opens with correct grouping and count matches badge
4. Click a task in the review panel — confirm edit panel opens with suggestions auto-loading
5. Accept suggestions, click Save — confirm task reloads without incomplete pill (if all fields now filled)
6. Click "Review tasks" again — confirm count decreased by 1
7. Add a new task via "+ Add Task" without filling estimate — confirm it appears in review panel

- [ ] **Final commit**

```bash
git add -A
git status  # verify nothing unintended is staged
git commit -m "feat: task completeness flagging and AI suggestions complete"
```
