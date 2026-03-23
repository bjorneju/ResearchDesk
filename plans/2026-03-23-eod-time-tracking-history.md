---
title: EOD Archive, Precise Time Tracking, EOD Confirmation & History Tab
status: in-progress
priority: high
created: 2026-03-23
updated: 2026-03-23
related-files:
  - services/eod_service.py
  - services/file_service.py
  - routers/briefing.py
  - routers/chat.py
  - frontend/app.js
  - frontend/index.html
  - frontend/styles.css
---

## Summary

Four interconnected features to close the daily loop: archiving the schedule and briefing at EOD, precise per-task time tracking with work sessions, an EOD confirmation screen, and a History tab for reviewing past days.

## Full Description

**Feature 1 — EOD Archive & Clear**: At End Day, before clearing state, snapshot the schedule and briefing into the daily log. Write `## Schedule Archive` (Approved + Confirmed schedule tables) and `## Briefing Archive` sections. Clear `scheduled_date`, `in_progress_since`, delete briefing cache. Do NOT clear `times_scheduled` or `time_spent_hours`.

**Feature 2 — Precise Time Tracking**: Replace flat 1-hour EOD fallback with real start/end timestamps. Add `work_sessions: [{date, start, end, hours}]` to `task_state.json`. Session appended when moving task away from `inprogress`. `PATCH /api/tasks/{id}/sessions` endpoint to overwrite sessions. Side panel shows sessions with inline editing.

**Feature 3 — Interactive EOD Confirmation**: "End Day" shows confirmation screen ("How did today go?") with editable session table before running EOD flow. Add unscheduled task row. On confirm, saves edits then runs EOD.

**Feature 4 — History Tab**: Two-column layout: mini calendar (vanilla JS, highlights days with logs) + historical day view (Briefing collapsible, Schedule read-only timeline, Daily Log collapsible). Backend: `GET /api/history/{date_str}` and `GET /api/history/available-dates`.

## Activation Prompt

_Specified inline by user — not from a prompt file._

## Claude's Plan Output

All four features implemented across backend and frontend. Key decisions:
- `in_progress_since` stored as UTC ISO; sessions display local HH:MM
- Daily log sections bounded by regex `(?=\n## \d{2}:\d{2}|\Z)` to handle the timestamp-wrapped append format
- `work_sessions` defaults to `[]`; `patch_task_state` allowlist updated to permit it
- History endpoint parses `## Schedule Archive` and `## Briefing Archive` sections from markdown log files
- Mini calendar in vanilla JS (no libraries)

## Execution Log

### 2026-03-23 (session 1 — compacted)
- Added `delete_briefing_cache`, `read_daily_log`, `list_daily_log_dates` to `file_service.py`
- Updated `patch_task_state` allowlist for `work_sessions`
- Updated `get_tasks_unified` to merge `work_sessions` from sidecar
- Rewrote `flush_in_progress_tasks` with real session entries (UTC→local conversion)
- Added `archive_schedule_to_log`, updated `archive_todays_briefing`, added `clear_daily_state` to `eod_service.py`
- Added `SessionsPatchBody`, `PATCH /api/tasks/{id}/sessions`, history endpoints to `routers/briefing.py`
- Updated `routers/chat.py` EOD flow: steps 4–7 with archive + clear
- Added History tab, EOD confirmation overlay to `frontend/index.html`
- Added `_renderScheduleProposal` (editable), history tab JS, work sessions side panel, EOD confirmation JS to `frontend/app.js`
- Appended all CSS for new components to `frontend/styles.css`
- pytest: 25 passed

### 2026-03-23 (session 2 — bug fixes)
- **Bug 1a fixed**: Removed read-only approved path from `_renderScheduleProposal()`; always renders dropdowns; approved state pre-selects from current `scheduled_start` assignment; button changes to "Update Schedule"
- **Bug 1b fixed**: Removed skip-guard `if (task.scheduled_date === today && task.scheduled_start) continue` from `_seedScheduleFromSlots()` so proposal and timeline always stay in sync
- **Bug 2 fixed**: Added `_loadCalendarEvents()` fetching `/api/calendar/today`; stores in `state.calendarEvents`; `_renderTimelineInto()` now renders calendar events as `tl-block-calendar` blocks (non-draggable, accent-bordered, positioned at real times)
- pytest: 25 passed

## Outcome / Notes

Core implementation complete. Deferred items (see NOTES.md):
- Drag/reorder between the 5 fixed proposal slots
- Swap button on proposal rows
- Visual timeline replacing the dropdown table in schedule-proposal (fully proportional)
