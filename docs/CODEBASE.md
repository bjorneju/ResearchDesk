# ResearchDesk — Codebase Architecture Digest
_Generated: 2026-03-21_
_Regenerate this file with /codebase after any session that significantly changes the codebase._

---

## Purpose

ResearchDesk is a single-user, locally-run personal research assistant. It combines layered memory management, voice check-ins, real-time chat, morning briefings, time-blocked scheduling, and end-of-day summarization. A researcher interacts with it via a browser SPA, optionally using voice input from desktop or mobile.

---

## How to run

**Prerequisites:** Python 3.11+, ffmpeg (for audio chunking), Anthropic API key, Google OAuth credentials, OpenAI API key (optional, voice only).

**First time (Windows):**
```bash
python scripts/first_time_setup.py   # Creates .env + memory/long_term.md
scripts\start.bat                    # Auto-installs venv, deps, launches browser
```

**Linux/Mac:**
```bash
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env  # edit with your keys
uvicorn main:app --reload --port 8000
# Visit http://localhost:8000
```

---

## Request flow overview

### Morning Briefing (POST /api/briefing/generate)

`build_morning_context()` reads 10 layers fresh: `long_term.md`, `projects_status.md`, `_brief.md` summaries, `master_tasks.md`, last 3 daily logs, live Google Calendar/Gmail/Drive, `morning_intake.md`, and recent voice logs. This context dict feeds `generate_morning_briefing()`, which: processes any pending phone recordings from Drive, extracts tasks from voice logs, then calls Claude via `morning_briefing.md` skill (max_tokens=2000). A second Claude call uses `schedule.md` to produce a time-blocked 09:30–17:00 schedule. Result is cached in `memory/briefings/YYYY-MM-DD.json`. A streaming SSE variant (`GET /api/briefing/stream`) yields stage events + token chunks for real-time progress UI.

### Chat (POST /api/chat)

Context is rebuilt fresh on every message (same 10 layers as briefing, no caching). `anthropic_service.chat()` loads `chat.md` skill, substitutes placeholders, calls Claude (max_tokens=1500), returns response text. Expensive but always current.

### End of Day (POST /api/eod/summarize)

Takes the session's chat history. Three sequential Claude calls: (1) `daily_summary.md` skill → appended to `memory/daily_logs/YYYY-MM-DD.md`; (2) `project_updates.md` skill → overwrites `memory/projects_status.md`; (3) direct prompt → updates `tasks/master_tasks.md`. Returns all three results.

---

## File map

**Root**
- `main.py` — FastAPI entry point, router mounting, startup checks
- `config.py` — Dataclass config loader from .env via python-dotenv
- `requirements.txt` — Pinned package versions
- `CLAUDE.md` — Session workflow: /startup, /workon, /wrapup instructions
- `NOTES.md` — Ideas inbox (graduates to /plans via /workon)
- `SETUP_PROMPT.md` — First-run setup guide

**routers/**
- `routers/auth.py` — Google OAuth flow (/auth/google/*)
- `routers/briefing.py` — Read-only data endpoints (calendar, files, tasks, context health)
- `routers/chat.py` — Claude endpoints (briefing, chat, EOD, project brief, schedule)
- `routers/voice.py` — Voice check-in endpoints (transcribe, process, search, upload)

**services/**
- `services/anthropic_service.py` — Claude calls, skill loading, placeholder substitution
- `services/calendar_service.py` — Google Calendar (today/tomorrow events)
- `services/gmail_service.py` — Gmail (starred emails, draft creation)
- `services/drive_service.py` — Google Drive (read folders, write folder, phone inbox)
- `services/file_service.py` — All local file I/O with path-safety checks and type parsing
- `services/eod_service.py` — End-of-day Claude calls (daily log, project updates, tasks)
- `services/voice_service.py` — Whisper transcription, check-in QA processing, note storage
- `services/voice_drive_service.py` — Async phone→Drive→desktop pipeline
- `services/google_auth.py` — OAuth token management and credential refresh

**context/**
- `context/context_builder.py` — Builds 10-layer morning context dict (sync + async variants)
- `context/skills/README.md` — Skill system documentation
- `context/skills/morning_briefing.md` — System prompt for morning briefing generation
- `context/skills/chat.md` — System prompt for conversational chat
- `context/skills/schedule.md` — System prompt for time-blocked schedule generation
- `context/skills/update_tasks.md` — System prompt for natural-language task updates
- `context/skills/daily_summary.md` — System prompt for EOD daily log
- `context/skills/project_updates.md` — System prompt for EOD project status update
- `context/skills/weekly_summary.md` — System prompt for Friday weekly summary
- `context/skills/project_brief.md` — System prompt for generating project _brief.md
- `context/skills/voice_morning.md` — System prompt for morning voice check-in processing
- `context/skills/voice_afternoon.md` — System prompt for afternoon voice check-in
- `context/skills/voice_evening.md` — System prompt for evening voice check-in
- `context/skills/voice_to_tasks.md` — System prompt for extracting tasks from voice logs
- `context/skills/briefing_followup.md` — System prompt for follow-up question addendum

**frontend/**
- `frontend/index.html` — Main SPA page (briefing, schedule, chat, tasks tabs)
- `frontend/app.js` — ~2000 lines: tab management, chat, task editing, timeline, rendering
- `frontend/styles.css` — Layout, dark mode, responsive design
- `frontend/voice.html` — Desktop voice check-in page (Q&A + freeform notes)
- `frontend/voice_mobile.html` — Mobile-optimized phone upload page (Drive direct)

**memory/**
- `memory/long_term.md` — Researcher profile, role, preferences (user-maintained)
- `memory/projects_status.md` — Per-project status blocks (app-maintained at EOD)
- `memory/morning_intake.md` — Today's voice check-in result (app-written, dated)
- `memory/briefings/` — Cached daily briefing JSON files
- `memory/daily_logs/` — YYYY-MM-DD.md files (app-generated)
- `memory/voice_logs/` — YYYY-Www.md weekly check-in summaries
- `memory/voice_logs/notes/` — Individual YYYY-MM-DD_HHMM_project.md voice notes

**tasks/**
- `tasks/master_tasks.md` — Main task list in markdown with section headers
- `tasks/task_state.json` — Sidecar JSON for kanban column and schedule state
- `tasks/history/` — Historical task snapshots (written at EOD)

**projects/**
- `projects/{name}/_brief.md` — AI-generated summary (app-written)
- `projects/{name}/*.{md,txt,pdf,docx,xlsx}` — Source research documents (user-maintained)

**scripts/**
- `scripts/first_time_setup.py` — Interactive .env + memory initialization
- `scripts/start.bat` — Windows launcher (venv, pip install, uvicorn, open browser)

**tests/**
- `tests/test_voice_chunking.py` — Voice audio splitting logic
- `tests/test_voice_log_filtering.py` — Voice log date filtering
- `tests/test_voice_note_skill.py` — Voice note processing
- `tests/test_schedule_voice_context.py` — Schedule generation with voice context

**docs/**
- `docs/CODEBASE.md` — This file
- `docs/FILETREE.md` — File tree snapshot (regenerate after structural changes)
- `docs/superpowers/` — Feature specs and implementation plans

**plans/**
- `plans/_index.md` — Master plan list
- `plans/_template.md` — Plan template
- `plans/_prompts.md` — Reference text for session prompts

**.claude/commands/**
- `.claude/commands/startup.md` — /startup skill definition
- `.claude/commands/workon.md` — /workon skill definition
- `.claude/commands/wrapup.md` — /wrapup skill definition

---

## API endpoint reference

| Method | Path | Function | Description |
|--------|------|----------|-------------|
| GET | /auth/google/start | start_oauth_flow | Redirect to Google OAuth consent screen |
| GET | /auth/google/callback | complete_oauth_flow | Handle OAuth code, save token.json |
| GET | /auth/status | auth_status | Return {authenticated, email} |
| GET | /api/calendar/today | get_today_events | Today's calendar events |
| GET | /api/calendar/tomorrow | get_tomorrow_events | Tomorrow's calendar events |
| GET | /api/calendar/list | list_calendars | All accessible calendars |
| GET | /api/files/list | list_project_files | Project files in projects/ root |
| GET | /api/drive/status | drive_status | Drive config + file list |
| GET | /api/tasks | get_tasks | Return {tasks: unified[], raw: markdown} |
| POST | /api/tasks | update_tasks_raw | Overwrite master_tasks.md |
| PATCH | /api/tasks/{task_id} | patch_task | Partial update (kanban column, schedule dates) |
| POST | /api/tasks/update | update_task_list_endpoint | Apply natural-language instruction via Claude |
| POST | /api/tasks/reconcile | reconcile_tasks | Compare schedule to task list, add missing |
| POST | /api/tasks/suggest-fields | suggest_task_fields | Suggest project/estimate for a new task |
| POST | /api/briefing/generate | briefing_generate | Generate briefing + schedule (cached) |
| POST | /api/briefing/regenerate | briefing_regenerate | Force regenerate (bypass cache) |
| GET | /api/briefing/stream | briefing_stream | SSE endpoint (stages + token chunks) |
| GET | /api/briefing/status | briefing_status | Check if cached briefing ready |
| GET | /api/briefing/morning | briefing_morning | Raw context dict (not AI-generated) |
| POST | /api/briefing/followup | briefing_followup | Generate addendum from user follow-up response |
| POST | /api/briefing/schedule/refresh | schedule_refresh | Regenerate schedule only |
| POST | /api/chat | chat_endpoint | Send message, get Claude response |
| POST | /api/eod/summarize | eod_summarize | Daily log + project updates + task updates |
| GET | /api/eod/weekly | eod_weekly | Generate weekly summary (Fridays only) |
| GET | /api/context/health | context_health | Token counts per layer vs budgets |
| GET | /api/status | system_status | System health check |
| GET | /api/health | health_check | Simple "ok" response |
| POST | /api/log | append_log | Append timestamped entry to today's daily log |
| GET | /api/open-folder | open_folder | Open memory/projects/tasks in OS file explorer |
| GET | /api/skills | list_skills | List all skill files with placeholder counts |
| GET | /api/projects/list | list_projects | List project subdirs with brief status |
| GET | /api/projects/{name}/brief | get_project_brief | Read _brief.md for a project |
| POST | /api/projects/{name}/generate-brief | generate_brief | Generate and save _brief.md |
| GET | /voice | serve_voice | Serve voice.html |
| GET | /api/voice/status | voice_status | Is Whisper enabled (OPENAI_API_KEY present)? |
| GET | /api/voice/questions/{mode} | voice_questions | QA set for morning/afternoon/evening |
| POST | /api/voice/transcribe | voice_transcribe | Upload audio, get Whisper transcript |
| POST | /api/voice/process/checkin | voice_process_checkin | Process QA pairs, save summary |
| POST | /api/voice/process/note | voice_process_note | Process freeform transcript, tag with project |
| GET | /api/voice/notes | voice_notes | Search voice notes by query/project/days |
| GET | /api/voice/logs/recent | voice_logs_recent | Recent voice log content |
| GET | /api/voice/upload-token | voice_upload_token | Generate Drive upload token for mobile |
| GET | /api/voice/inbox/status | voice_inbox_status | Count unprocessed recordings in Drive |
| GET | / | serve_frontend | Serve index.html |

---

## Key function reference

| File | Function | Inputs | Returns | Side effects |
|------|----------|--------|---------|--------------|
| context/context_builder.py | build_morning_context | — | dict of 10 context layers | Google API calls |
| context/context_builder.py | build_morning_context_async | — | dict of 10 context layers | Google API calls (concurrent) |
| services/anthropic_service.py | load_skill | skill_name, placeholders dict | system prompt string | reads .md file |
| services/anthropic_service.py | generate_morning_briefing | context dict | {briefing, schedule, follow_up_question} | calls Claude 2x, reads/writes files |
| services/anthropic_service.py | generate_schedule | tasks, calendar, morning_intake, voice_notes | schedule markdown string | calls Claude |
| services/anthropic_service.py | chat | messages list, context dict | response text | calls Claude |
| services/anthropic_service.py | update_task_list | instruction, current_tasks | updated tasks markdown | calls Claude |
| services/anthropic_service.py | generate_project_brief | project_name, source_content | brief text | calls Claude |
| services/anthropic_service.py | generate_briefing_addendum | briefing, user_response, context | addendum text | calls Claude |
| services/anthropic_service.py | extract_tasks_from_voice_logs | voice_logs | list of task dicts | calls Claude |
| services/anthropic_service.py | append_voice_tasks_to_master | tasks list | — | writes master_tasks.md |
| services/eod_service.py | generate_daily_summary | chat_history | daily log entry string | calls Claude |
| services/eod_service.py | extract_project_updates | chat_history, current_status | updated projects_status string | calls Claude |
| services/eod_service.py | suggest_task_updates | chat_history, current_tasks | updated tasks string | calls Claude |
| services/eod_service.py | append_to_daily_log | log_entry | — | writes daily_logs/YYYY-MM-DD.md |
| services/file_service.py | read_memory_file | filename | file content string | reads file |
| services/file_service.py | write_memory_file | filename, content | — | writes file |
| services/file_service.py | read_master_tasks | — | tasks markdown string | reads file |
| services/file_service.py | write_master_tasks | content | — | writes file |
| services/file_service.py | read_project_source_files | project_name | (combined_text, sources_read, skipped) | reads .md/.txt/.pdf/.docx/.xlsx |
| services/file_service.py | read_recent_daily_logs | n_days | concatenated log text | reads files |
| services/file_service.py | read_pdf | filepath | extracted text | reads file via pymupdf |
| services/file_service.py | read_docx | filepath | extracted text | reads file via python-docx |
| services/file_service.py | read_xlsx | filepath | extracted text | reads file via openpyxl |
| services/file_service.py | save_briefing_cache | date_str, data dict | — | writes memory/briefings/YYYY-MM-DD.json |
| services/file_service.py | load_briefing_cache | date_str | data dict or None | reads file |
| services/voice_service.py | transcribe_audio | audio bytes, filename | transcript string | calls OpenAI Whisper |
| services/voice_service.py | process_checkin | mode, qa_pairs | {status, summary} | calls Claude, writes morning_intake or daily log |
| services/voice_service.py | process_voice_note | transcript | {summary, project_tag, saved_to} | calls Claude, writes voice note file |
| services/voice_service.py | search_voice_notes | query, project, days | list of matching notes | reads files |
| services/voice_drive_service.py | process_inbox | — | count of processed recordings | reads Drive, calls Whisper, writes files |
| services/drive_service.py | get_drive_folder_summary | — | file listing string | calls Drive API |
| services/drive_service.py | list_voice_inbox_files | — | list of pending recordings | calls Drive API |
| services/calendar_service.py | get_todays_events | — | events list | calls Calendar API |
| services/calendar_service.py | get_tomorrows_events | — | events list | calls Calendar API |
| services/gmail_service.py | get_email_summary_for_briefing | — | email summary string | calls Gmail API |
| services/google_auth.py | get_credentials | — | google.oauth2.credentials.Credentials | may refresh token, reads/writes token.json |

---

## Prompt / skill file reference

| File | Called by | Placeholders used | Output format |
|------|-----------|-------------------|---------------|
| context/skills/morning_briefing.md | generate_morning_briefing() | CURRENT_DATE, CURRENT_TIME, RESEARCHER_PROFILE, PROJECTS_STATUS, PROJECT_FILES, TASK_LIST, RECENT_LOGS, CALENDAR_TODAY, CALENDAR_TOMORROW, FLAGGED_EMAILS, DRIVE_FILES, MORNING_INTAKE, VOICE_LOGS | 5-section briefing + follow-up question |
| context/skills/schedule.md | generate_schedule() | CURRENT_DATE, TASK_LIST, CALENDAR_TODAY, MORNING_INTAKE*, VOICE_NOTES | Time-blocked markdown table 09:30–17:00 |
| context/skills/chat.md | chat() | CURRENT_DATE, CURRENT_TIME, RESEARCHER_PROFILE, PROJECTS_STATUS, PROJECT_FILES, TASK_LIST, RECENT_LOGS, CALENDAR_TODAY, CALENDAR_TOMORROW, FLAGGED_EMAILS, DRIVE_FILES, MORNING_INTAKE, VOICE_LOGS | Response text |
| context/skills/update_tasks.md | update_task_list() | CURRENT_DATE, TASK_LIST, INSTRUCTION | Updated master_tasks.md content |
| context/skills/daily_summary.md | generate_daily_summary() | CURRENT_DATE, CHAT_HISTORY | 4-section daily log entry |
| context/skills/project_updates.md | extract_project_updates() | CURRENT_DATE, CHAT_HISTORY, PROJECTS_STATUS | Updated projects_status.md content |
| context/skills/weekly_summary.md | generate_weekly_summary() | CURRENT_DATE, RECENT_LOGS | 6-section weekly memo |
| context/skills/project_brief.md | generate_project_brief() | CURRENT_DATE, PROJECT_NAME, SOURCE_FILES | _brief.md content |
| context/skills/voice_morning.md | process_checkin("morning") | CURRENT_DATE, QA_PAIRS | 5-field morning intake |
| context/skills/voice_afternoon.md | process_checkin("afternoon") | CURRENT_DATE, QA_PAIRS | 4-field afternoon log |
| context/skills/voice_evening.md | process_checkin("evening") | CURRENT_DATE, QA_PAIRS | 4-field evening reflection |
| context/skills/voice_to_tasks.md | extract_tasks_from_voice_logs() | CURRENT_DATE, VOICE_LOGS | JSON array of task dicts |
| context/skills/briefing_followup.md | generate_briefing_addendum() | CURRENT_DATE, BRIEFING, USER_RESPONSE | Short addendum text |

*MORNING_INTAKE placeholder in schedule.md is not passed by generate_schedule() — renders as literal text (known bug).

---

## Data flow & file ownership

| File | Read by | Written by | Maintained by |
|------|---------|------------|---------------|
| memory/long_term.md | context_builder, all AI calls | — | User (manual) |
| memory/projects_status.md | context_builder, EOD flow | extract_project_updates() | App at EOD |
| memory/morning_intake.md | context_builder, briefing | process_checkin("morning") | App (voice check-in) |
| memory/daily_logs/YYYY-MM-DD.md | context_builder (last 3), weekly summary | append_to_daily_log(), /api/log | App at EOD + manual |
| memory/voice_logs/YYYY-Www.md | context_builder, briefing | _append_to_week_log() | App (voice check-in) |
| memory/voice_logs/notes/*.md | search_voice_notes() | save_voice_note() | App (voice notes) |
| memory/briefings/YYYY-MM-DD.json | briefing status/load endpoints | save_briefing_cache() | App (briefing generation) |
| tasks/master_tasks.md | context_builder, schedule, chat | update_task_list(), append_voice_tasks_to_master(), EOD | App + User |
| tasks/task_state.json | task endpoints | PATCH /api/tasks/{id} | App (kanban/schedule UI) |
| tasks/history/ | — | log_scheduled_tasks() | App at EOD |
| projects/{name}/_brief.md | file_service (summaries), /api/projects/{name}/brief | generate_project_brief() | App (manual trigger) |
| projects/{name}/*.{md,txt,...} | read_project_source_files() | — | User (manual) |
| token.json | google_auth.get_credentials() | complete_oauth_flow(), credential refresh | App (OAuth) |

---

## Key dependencies

| Package | Version | Used for |
|---------|---------|----------|
| fastapi | 0.135.1 | HTTP server, routing, request/response models |
| uvicorn[standard] | 0.42.0 | ASGI server with auto-reload |
| python-dotenv | 1.2.1 | .env config loading |
| anthropic | 0.86.0 | Claude API (all AI generation) |
| openai | 2.29.0 | Whisper transcription (voice only) |
| google-auth | 2.49.1 | OAuth2 credentials |
| google-auth-oauthlib | 1.3.0 | OAuth2 flow |
| google-auth-httplib2 | 0.3.0 | HTTP transport for Google APIs |
| google-api-python-client | 2.193.0 | Calendar, Gmail, Drive APIs |
| pymupdf | 1.27.2 | PDF text extraction |
| python-docx | 1.2.0 | .docx parsing |
| openpyxl | 3.1.5 | .xlsx parsing |
| pydub | 0.25.1 | Audio chunking for large recordings |
| audioop-lts | 0.2.2 | Audio utilities (pydub dependency) |
| aiofiles | 25.1.0 | Async static file serving |
| python-multipart | 0.0.22 | File upload handling |

---

## Known issues & limitations

- **Context rebuilt per chat message:** Every POST /api/chat rebuilds all 10 context layers including multiple Google API calls. No caching between messages in a session.
- **Hardcoded model:** `claude-sonnet-4-20250514` hardcoded in `anthropic_service.py`, `eod_service.py`, and `routers/chat.py` (reconcile_tasks). Not configurable via .env.
- **Missing MORNING_INTAKE in schedule:** `schedule.md` skill references `{{MORNING_INTAKE}}` but `generate_schedule()` doesn't pass it — renders as literal placeholder text.
- **OAuth state in memory:** `_pending_flows` dict in `routers/auth.py` is lost on server restart. User must restart OAuth flow if server restarts mid-flow.
- **Friday-only weekly summary:** `/api/eod/weekly` returns error on non-Friday days.
- **Upload token expiry:** Drive voice upload token expires ~1 hour. Mobile page shows auth error until user reconnects.
- **Audio chunking context loss:** Long recordings >24 MB are split into 10-minute chunks and transcribed separately. Context may be lost at chunk boundaries.
- **Naive token estimation:** `estimate_tokens()` uses `chars / 4`. Accurate to ±20% for prose; less accurate for code/tables.
- **Legacy .doc files:** Not parseable — returns conversion message instead of text.
- **Unimplemented functions:** `create_event()`, `get_upcoming_deadlines()` (calendar), `get_unread_count()`, `create_draft_reply()` (gmail), and `read_file()` (file_service) are implemented but not wired to any endpoint.
- **Task section header mismatch:** Voice-to-tasks skill targets canonical headers (URGENT, THIS WEEK, BACKLOG) but `master_tasks.md` may use informal headers — silent insertion failure if headers don't match.
- **No HTML sanitization** in frontend markdown renderer — acceptable for local/trusted single-user app.

---

## What to tell Claude Code at the start of a new session

ResearchDesk is a single-user FastAPI app (Python backend, vanilla JS SPA frontend) that assembles **layered memory from flat markdown files** into a context dict on every request, then calls Claude via **skill files** — `.md` prompt templates in `context/skills/` with `{{PLACEHOLDER}}` substitution loaded by `anthropic_service.load_skill()`. All state lives in flat files under `memory/`, `tasks/`, and `projects/`; there is no database. The context builder (`context/context_builder.py`) reads 10 layers fresh on every call: `long_term.md`, `projects_status.md`, project `_brief.md` summaries, `master_tasks.md`, last 3 daily logs, live Google Calendar/Gmail/Drive, `morning_intake.md`, and recent voice logs. Voice input flows through OpenAI Whisper → skill processing → markdown files; phone recordings go via Google Drive async. Key gotchas: context is rebuilt per chat message (expensive, no caching); the Claude model is hardcoded in three files (`anthropic_service.py`, `eod_service.py`, `routers/chat.py`); `schedule.md` has a missing `MORNING_INTAKE` placeholder that renders as literal text; and task section headers in `master_tasks.md` must match what the voice-to-tasks skill expects or insertions silently fail.
