# Task Completeness Flagging & AI Suggestions — Design Spec
_Date: 2026-03-20_

## Overview

Tasks in `master_tasks.md` are frequently added without all required metadata. This feature detects incomplete tasks, surfaces them visually in the UI, and offers AI-generated suggestions for the missing fields — both per-task (in the edit panel) and in bulk (via a dedicated review view).

---

## Required fields

A task is considered complete when it has all three:

| Field | Format | Example |
|---|---|---|
| Project tag | `(@ProjectName)` or `#ProjectName` | `(@CovertConsciousness)` |
| Due date | `[due: YYYY-MM-DD]` | `[due: 2026-03-28]` |
| Time estimate | `~N h` or `~N min` (any positive integer, space before unit optional) | `~2h`, `~2 h`, `~90min`, `~8h` |

**Exemption:** Tasks with `status === 'done'` are never flagged.

---

## Section 1: Data model

`_parseTasks()` in `frontend/app.js` is extended to:

1. Extract time estimate using regex: `/~(\d+)\s*(h|min)/i` → stored as raw string e.g. `"2h"`, `"90min"`. Both `~2h` and `~2 h` (with space) are valid.
2. Strip the estimate token from the displayed title (consistent with how project and due date tokens are stripped).
3. Compute two new fields on every non-done task object:

```js
{
  // existing fields
  id, title, priority, status, project, dueDate,
  // new fields
  estimate: "2h" | "90min" | null,
  incomplete: true | false,
  missingFields: ["Project", "Due date", "Estimate"]  // display labels, subset of these three
}
```

`missingFields` uses human-readable display labels (`"Project"`, `"Due date"`, `"Estimate"`) — not raw field keys — since they are rendered directly in the UI warning pill and review panel rows.

Done tasks get `incomplete: false` and `missingFields: []`.

---

## Section 2: Backend

### New endpoint

Placed in `routers/chat.py` (alongside all other Claude-calling endpoints — `POST /api/tasks/update`, `POST /api/tasks/reconcile`, etc. `routers/briefing.py` is read-only data only).

```
POST /api/tasks/suggest-fields
```

**Request body:**
```json
{
  "title": "Draft protocol for qualitative study",
  "project": null,
  "dueDate": "2026-03-24",
  "estimate": null,
  "projects": ["CovertConsciousness", "PainWorld", "ResearchDesk"]
}
```

The `projects` list is sourced from `this.state.projects` in the frontend, which is populated by `_loadProjects()` at app init.

**Response:**
```json
{
  "project": "CovertConsciousness",
  "dueDate": null,
  "estimate": "3h"
}
```

Only missing fields are returned with suggested values; already-filled fields are returned as `null` (no suggestion needed).

**Error response:** `{ "error": "string" }` with HTTP 500 if Claude call fails or returns unparseable JSON.

### New service function

`suggest_task_fields(title, existing, projects, today)` in `services/anthropic_service.py`.

- Inline prompt (no skill file — prompt is too small to warrant a template)
- Passes: task title, which fields are already filled, the list of known project names, and today's date
- `max_tokens=200` (response is a small JSON object)
- Instructs Claude to return **only a raw JSON object** (no markdown fences, no prose) with suggested values for missing fields and `null` for already-filled fields
- Response is parsed with `json.loads()`. If parsing fails, a `ValueError` is raised and the endpoint returns HTTP 500
- Uses `claude-sonnet-4-20250514` consistent with other calls in the service

---

## Section 3: Visual flagging

`_makeTaskCard()` and `_makeKanbanCard()` in `frontend/app.js`:

- When `task.incomplete === true`, append a warning pill to the existing tags row
- Pill text: `⚠ missing: Project, Due date` (using the same display labels from `task.missingFields`)
- Styled distinctly from project/due date pills (amber/orange tone to match the existing `⚠️` convention in the task file)
- Done tasks: no pill rendered

---

## Section 4: Side panel — per-task suggestions

Changes to `_renderSidePanelTask()` and `_saveSidePanelTask()` in `frontend/app.js`:

### `_renderSidePanelTask()`

1. **New estimate input field** — plain text input with id `sp-estimate`, positioned between due date and notes. Accepts free-form strings (`3h`, `90min`, `8h`). Pre-filled from `task.estimate` if present.

2. **"Suggest missing fields" button** — rendered only when `task.incomplete === true`. Positioned below the form fields, above Save/Delete.

3. **Interaction flow:**
   - Check `this.state.suggestionCache[task.title]` — if hit, apply immediately (no API call)
   - On button click → loading state ("Thinking…")
   - `POST /api/tasks/suggest-fields` called with task data + `this.state.projects`
   - Response values pre-fill the missing input fields
   - Result stored in `this.state.suggestionCache[task.title]`
   - Button changes to "Suggestions applied" (disabled)
   - User can edit, accept as-is, or ignore before saving

### `_saveSidePanelTask()`

- Reads `document.getElementById('sp-estimate').value` and includes it in the natural-language instruction sent to `POST /api/tasks/update`
- This applies to **both** the `isNew === true` (add new task) and `isNew === false` (edit existing task) branches — the estimate field is present in `_renderSidePanelTask()` unconditionally, so it must always be read and included
- The instruction must state the estimate explicitly so the `update_tasks.md` skill writes it into the markdown line in the correct format. Example instruction fragment: `"set estimate to ~2h"` — Claude will produce `~2h` in the markdown

### Suggestion cache

`this.state.suggestionCache` — plain object keyed by **task title** (not `task.id`, since IDs are positional and reassigned after every `_parseTasks()` call). The title is stable in the markdown and serves as a reliable key within a session.

---

## Section 5: Batch review panel

### Review button

- Added to the tasks panel header (near the existing "Add task" button)
- Label: "Review tasks"
- Badge showing count of incomplete non-done tasks, e.g. `Review tasks (5)`
- Badge updates whenever `_parseTasks()` runs (i.e. after every task save or reload)

### Review panel

Opens as a new side panel type `'review'` via `openSidePanel('review', {})`. A new `else if (type === 'review')` branch is added to `openSidePanel()`'s dispatch chain, calling `_renderSidePanelReview(body)`.

**Content:**
- Header: "Incomplete Tasks (N)"
- Tasks grouped by number of missing fields, then alphabetically within groups:
  1. Missing 1 field (most complete — easiest to fix)
  2. Missing 2 fields
  3. Missing all 3 fields
- Group headers: "Missing 1 field", "Missing 2 fields", "Missing 3 fields"
- Each row: task title + missing field pills (same amber pill style as on cards)
- Clicking a row: calls `openSidePanel('task', { task, autoSuggest: true })`. The `autoSuggest` flag triggers the suggestion fetch/cache-check immediately on panel open, without requiring the user to click "Suggest missing fields".
- In `openSidePanel()`, the `'task'` branch passes `data.autoSuggest` as a third argument: `this._renderSidePanelTask(body, data.task, data.autoSuggest)`. The function signature becomes `_renderSidePanelTask(container, task, autoSuggest = false)`.

---

## Data flow summary

```
_parseTasks()
  └─ sets task.estimate, task.incomplete, task.missingFields (display labels)

_makeTaskCard() / _makeKanbanCard()
  └─ renders ⚠ pill if task.incomplete

openSidePanel('task', { task, autoSuggest? })
  └─ _renderSidePanelTask()
       ├─ renders estimate input (sp-estimate)
       ├─ if incomplete: renders "Suggest missing fields" button
       ├─ if autoSuggest: triggers suggestion fetch/cache-check immediately
       └─ on button click → cache check → POST /api/tasks/suggest-fields → pre-fills inputs

_saveSidePanelTask()
  └─ reads sp-estimate → includes in instruction → POST /api/tasks/update → Claude rewrites markdown

openSidePanel('review', {})
  └─ _renderSidePanelReview()
       └─ row click → openSidePanel('task', { task, autoSuggest: true })
```

---

## Files changed

| File | Change |
|---|---|
| `frontend/app.js` | `_parseTasks()`, `_makeTaskCard()`, `_makeKanbanCard()`, `_renderSidePanelTask()`, `_saveSidePanelTask()`, `openSidePanel()`, new `_renderSidePanelReview()` |
| `frontend/styles.css` | Warning pill style (amber), estimate input style, review panel row style |
| `routers/chat.py` | New `POST /api/tasks/suggest-fields` endpoint |
| `services/anthropic_service.py` | New `suggest_task_fields()` function |

No new skill files. No schema migrations. No changes to `master_tasks.md` format.
