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
| Time estimate | `~N h` or `~N min` (any positive integer) | `~2h`, `~90min`, `~8h` |

**Exemption:** Tasks with `status === 'done'` are never flagged.

---

## Section 1: Data model

`_parseTasks()` in `frontend/app.js` is extended to:

1. Extract time estimate using regex: `/~(\d+)\s*(h|min)/i` → stored as raw string e.g. `"2h"`, `"90min"`
2. Compute two new fields on every non-done task object:

```js
{
  // existing fields
  id, title, priority, status, project, dueDate,
  // new fields
  estimate: "2h" | "90min" | null,
  incomplete: true | false,
  missingFields: ["project"] | ["dueDate", "estimate"] | []   // which required fields are null
}
```

Done tasks get `incomplete: false` and `missingFields: []`.

---

## Section 2: Backend

### New endpoint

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

**Response:**
```json
{
  "project": "CovertConsciousness",
  "dueDate": null,
  "estimate": "3h"
}
```

Only missing fields are returned with suggested values; already-filled fields are returned as `null` (no suggestion needed).

### New service function

`suggest_task_fields(title, existing, projects, today)` in `services/anthropic_service.py`.

- Inline prompt (no skill file — prompt is too small to warrant a template)
- Passes: task title, which fields are already filled, the list of known project names, and today's date
- Instructs Claude to return a JSON object with suggested values only for the missing fields
- Uses `claude-sonnet-4-20250514` consistent with other calls in the service

---

## Section 3: Visual flagging

`_makeTaskCard()` and `_makeKanbanCard()` in `frontend/app.js`:

- When `task.incomplete === true`, append a warning pill to the existing tags row
- Pill text: `⚠ missing: <field>, <field>` — e.g. `⚠ missing: project, due date`
- Styled distinctly from project/due date pills (amber/orange tone to match the existing `⚠️` convention in the task file)
- Done tasks: no pill rendered

---

## Section 4: Side panel — per-task suggestions

Changes to `_renderSidePanelTask()` in `frontend/app.js`:

1. **New estimate input field** — plain text input, positioned between due date and notes. Accepts free-form strings (`3h`, `90min`, `8h`).

2. **"Suggest missing fields" button** — rendered only when `task.incomplete === true`. Positioned below the form fields, above Save/Delete.

3. **Interaction flow:**
   - Click → loading state on button ("Thinking…")
   - `POST /api/tasks/suggest-fields` called with task data + projects list
   - Response values pre-fill the missing input fields
   - Button changes to "Suggestions applied" (disabled)
   - User can edit, accept as-is, or ignore before saving

4. **Suggestion cache** — `this.state.suggestionCache` object keyed by `task.id`. On panel open, if a cache entry exists for this task, suggestions are applied immediately without an API call.

---

## Section 5: Batch review panel

### Review button

- Added to the tasks panel header (near the existing "Add task" button)
- Label: "Review tasks"
- Badge showing count of incomplete non-done tasks, e.g. `Review tasks (5)`
- Badge updates whenever `_parseTasks()` runs

### Review panel

Opens as a new side panel type `'review'` via `openSidePanel('review', {})`.

**Content:**
- Header: "Incomplete Tasks (N)"
- Tasks listed, grouped by missing fields (e.g. all tasks missing only estimate together, tasks missing multiple fields below)
- Each row: task title + missing field pills
- Clicking a row: closes review panel, opens that task's edit panel with suggestions auto-triggered (cache hit = instant, cache miss = API call)

---

## Data flow summary

```
_parseTasks()
  └─ sets task.estimate, task.incomplete, task.missingFields

_makeTaskCard() / _makeKanbanCard()
  └─ renders ⚠ pill if task.incomplete

openSidePanel('task', { task })
  └─ _renderSidePanelTask()
       ├─ renders estimate input
       ├─ if incomplete: renders "Suggest missing fields" button
       └─ on button click → POST /api/tasks/suggest-fields → pre-fills inputs

openSidePanel('review', {})
  └─ lists all incomplete tasks
       └─ row click → openSidePanel('task', { task }) with auto-suggest
```

---

## Files changed

| File | Change |
|---|---|
| `frontend/app.js` | `_parseTasks()`, `_makeTaskCard()`, `_makeKanbanCard()`, `_renderSidePanelTask()`, `openSidePanel()`, new `_renderSidePanelReview()` |
| `frontend/styles.css` | Warning pill style, estimate input style, review panel row style |
| `routers/briefing.py` | New `POST /api/tasks/suggest-fields` endpoint |
| `services/anthropic_service.py` | New `suggest_task_fields()` function |

No new skill files. No schema migrations. No changes to `master_tasks.md` format.
