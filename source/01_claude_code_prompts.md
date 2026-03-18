# ResearchDesk — Claude Code Session Prompts

These prompts are designed to be pasted directly into Claude Code at the start of each session.
Each prompt is self-contained: it includes enough architectural context so Claude Code never needs
to "remember" a previous session. Work through them in order.

---

## SESSION 1 — Project Scaffold & FastAPI Foundation

```
I am building a local research assistant web app called ResearchDesk. It runs on localhost
and is used every morning to get a structured briefing and then chat with an AI throughout
the day. I use Windows, VS Code, and Python.

Please scaffold the following project structure and implement the foundation:

PROJECT: ResearchDesk
PURPOSE: A localhost web app (FastAPI backend + single HTML frontend) that serves as a
daily research assistant. It reads local files, connects to Google APIs, and uses the
Anthropic Claude API to generate intelligent briefings and handle chat.

SCAFFOLD THESE FILES AND DIRECTORIES:
researchdesk/
├── main.py                   # FastAPI app entry point, mounts routers, serves frontend
├── config.py                 # Loads .env, exposes typed config object
├── requirements.txt          # All Python dependencies
├── .env.example              # Template for secrets (never real keys)
├── .gitignore                # Ignore .env, __pycache__, credentials.json, token.json
├── README.md                 # Setup instructions (placeholder for now)
├── services/
│   └── __init__.py
├── routers/
│   └── __init__.py
├── memory/
│   ├── long_term.md          # Placeholder with instructions
│   ├── projects_status.md    # Placeholder with instructions
│   └── daily_logs/           # Empty directory, add .gitkeep
├── tasks/
│   └── master_tasks.md       # Placeholder with template
├── projects/
│   └── README.md             # Instructions for the user on file naming
├── context/
│   └── templates/            # Empty directory, add .gitkeep
└── frontend/
    ├── index.html            # Skeleton HTML page (title: ResearchDesk)
    ├── styles.css            # Empty for now
    └── app.js                # Empty for now

IMPLEMENT main.py:
- FastAPI app with CORS enabled for localhost
- Serves frontend/index.html at GET /
- Serves frontend/ as static files at /static
- Include a health check endpoint: GET /api/health returns {"status": "ok", "version": "0.1.0"}
- Mount routers from routers/ (stubs are fine for now)
- Run with uvicorn on port 8000

IMPLEMENT config.py:
- Use python-dotenv to load .env
- Expose a Config dataclass or Settings object with fields:
  ANTHROPIC_API_KEY: str
  GOOGLE_CLIENT_ID: str
  GOOGLE_CLIENT_SECRET: str
  LOCAL_PROJECTS_DIR: str (default: "./projects")
  LOCAL_MEMORY_DIR: str (default: "./memory")
  LOCAL_TASKS_FILE: str (default: "./tasks/master_tasks.md")
  APP_PORT: int (default: 8000)

IMPLEMENT requirements.txt with:
fastapi, uvicorn[standard], python-dotenv, google-auth, google-auth-oauthlib,
google-auth-httplib2, google-api-python-client, anthropic, aiofiles, python-multipart

CREATE .env.example with all keys listed but empty values and comments explaining each.

After scaffolding, verify the app starts with: uvicorn main:app --reload --port 8000
and that GET /api/health returns the expected JSON.
```

---

## SESSION 2 — Google OAuth & Calendar Service

```
I am continuing to build ResearchDesk, a FastAPI localhost web app for daily research
briefings. The project scaffold already exists. In this session I need you to implement
Google OAuth and the Calendar service.

CONTEXT:
- Backend: FastAPI (main.py already exists)
- Google APIs needed: Calendar (read + write events), Gmail (read + draft)
- Auth approach: OAuth 2.0 with offline access, token stored in token.json locally
- config.py already loads GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET from .env

IMPLEMENT services/google_auth.py:
- SCOPES list: calendar read/write, gmail readonly, gmail compose, drive readonly
- Function: get_credentials() -> google.oauth2.credentials.Credentials
  - Loads token.json if it exists and is valid
  - Refreshes token if expired
  - If no valid token, raises an exception (auth must happen via browser flow)
- Function: start_oauth_flow(redirect_uri: str) -> str
  - Returns the Google authorization URL for the user to visit
- Function: complete_oauth_flow(code: str, redirect_uri: str) -> None
  - Exchanges code for credentials, saves to token.json

IMPLEMENT routers/auth.py:
- GET /auth/google/start — redirects browser to Google OAuth consent screen
- GET /auth/google/callback — handles redirect from Google, saves token, redirects to /
- GET /auth/status — returns {"authenticated": bool, "email": str | null}

IMPLEMENT services/calendar_service.py:
- Function: get_todays_events() -> list[dict]
  - Returns events for today with: id, title, start_time, end_time, description, attendees
  - Sorts chronologically
- Function: get_tomorrows_events() -> list[dict]
  - Same but for tomorrow (useful for planning)
- Function: create_event(title, start_datetime, end_datetime, description="") -> dict
  - Creates a calendar event, returns created event dict
- Function: get_upcoming_deadlines(days_ahead: int = 14) -> list[dict]
  - Returns events in next N days that contain keywords: deadline, due, submit, review, meeting
  - These are treated as "important upcoming" items

All calendar functions use get_credentials() from google_auth.py.
Handle credential errors gracefully: if not authenticated, return empty list and log warning.

ADD endpoint to routers/briefing.py (create stub if not exists):
- GET /api/calendar/today — calls get_todays_events(), returns JSON
- GET /api/calendar/tomorrow — calls get_tomorrows_events(), returns JSON

Write a simple test: python -c "from services.calendar_service import get_todays_events; print(get_todays_events())"
```

---

## SESSION 3 — Gmail Service & Local File Service

```
I am continuing to build ResearchDesk. Google OAuth is implemented (services/google_auth.py
exists with get_credentials()). This session covers Gmail reading and local file access.

IMPLEMENT services/gmail_service.py:
- Function: get_flagged_emails(max_results: int = 10) -> list[dict]
  - Returns starred/important emails from last 48 hours
  - Each email dict: id, subject, sender, date, snippet (first 200 chars), is_unread
  - Uses Gmail API label: STARRED or IMPORTANT, newer_than: 2d
- Function: get_unread_count() -> int
  - Returns total unread email count
- Function: create_draft_reply(thread_id: str, body: str) -> dict
  - Creates a draft reply (does NOT send), returns draft id and preview
- Function: get_email_summary_for_briefing(max_emails: int = 5) -> str
  - Returns a plain text summary of flagged emails for use in the morning brief
  - Format: numbered list with subject, sender, and snippet per email

IMPLEMENT services/file_service.py:
This service reads from the local projects/ directory and memory/ files.
- Function: list_project_files() -> list[dict]
  - Returns all .md, .txt, .pdf files in the projects/ directory (non-recursive)
  - Each dict: filename, path, size_kb, modified_date
- Function: read_file(filepath: str) -> str
  - Reads and returns contents of a file (text only, max 50,000 chars)
  - Raises ValueError if file is outside allowed directories (security check)
- Function: read_project_files_summary() -> str
  - Reads all .md files in projects/ and returns a combined summary
  - Truncates each file to 2000 chars, labels each with its filename
  - Total output max: 10,000 chars
- Function: read_memory_file(filename: str) -> str
  - Reads from the memory/ directory (long_term.md, projects_status.md, etc.)
- Function: write_memory_file(filename: str, content: str) -> None
  - Writes to the memory/ directory only (security constraint)
- Function: append_to_daily_log(content: str) -> None
  - Appends timestamped content to memory/daily_logs/YYYY-MM-DD.md
  - Creates file if it doesn't exist
- Function: read_recent_daily_logs(days: int = 3) -> str
  - Reads and combines the last N daily log files into one string
- Function: read_master_tasks() -> str
  - Reads tasks/master_tasks.md
- Function: write_master_tasks(content: str) -> None
  - Overwrites tasks/master_tasks.md (Claude will manage this file)

SECURITY: file_service must check that all read/write paths resolve within the app
directory. Never allow path traversal (e.g., ../../etc/passwd).

ADD endpoints to routers/briefing.py:
- GET /api/files/list — lists project files
- GET /api/tasks — returns master task list as plain text
- POST /api/tasks — body: {"content": "..."}, overwrites master task list
- POST /api/log — body: {"content": "..."}, appends to today's daily log
```

---

## SESSION 4 — Memory System & Context Builder

```
I am continuing to build ResearchDesk. Services exist for Google auth, Calendar, Gmail,
and local files. This session builds the memory system and the morning context assembler.

THE MEMORY ARCHITECTURE (implement exactly as described):

ResearchDesk uses layered memory to stay within Claude's context limits. Each layer has a
strict size budget. The context builder assembles them every morning.

LAYER 1 — long_term.md (~800 tokens max)
  Static facts about the user and their research that rarely change.
  Fields: name, role, institution, research_areas, active_projects (names only),
          key_collaborators, work_style_preferences, important_recurring_commitments

LAYER 2 — projects_status.md (~1500 tokens max)
  One section per active project, updated after each session.
  Each section: project name, one-line description, current_status, next_milestone,
               blockers, last_updated date

LAYER 3 — tasks/master_tasks.md (~800 tokens max)
  Markdown task list organized into: URGENT, THIS WEEK, THIS MONTH, SOMEDAY/MAYBE
  Each task: [ ] description (due: date if applicable)

LAYER 4 — daily_logs (last 3 days, ~600 tokens)
  Brief daily notes: what was accomplished, decisions made, anything to carry forward

LAYER 5 — live data (fetched each morning, ~1000 tokens)
  Today's calendar, flagged emails summary, tomorrow's events

IMPLEMENT context/context_builder.py:
- Function: build_morning_context() -> dict
  Returns a dict with keys: long_term, projects_status, tasks, recent_logs, 
  calendar_today, calendar_tomorrow, emails, assembled_system_prompt, token_estimate
  
- Function: assemble_system_prompt(context: dict) -> str
  Builds the full system prompt string to pass to Claude for the morning session.
  Structure:
  ---
  You are ResearchDesk, a direct and concise research assistant for [name].
  
  ## Your researcher's profile
  {long_term}
  
  ## Active project status
  {projects_status}
  
  ## Current task list
  {tasks}
  
  ## Recent activity (last 3 days)
  {recent_logs}
  
  ## Today's calendar
  {calendar_today}
  
  ## Flagged emails
  {emails}
  ---
  
  Keep each section clearly labeled. If a section is empty, say "(none)" — never omit it.

- Function: estimate_tokens(text: str) -> int
  Rough estimate: len(text) / 4. Return as int.

- Function: get_context_health() -> dict
  Returns: token counts per layer, total, and whether any layer exceeds its budget.
  This is used to warn the user when their memory files are getting too large.

IMPLEMENT context/templates/morning_prompt.txt:
Write the base system prompt template for the morning briefing. It should:
- Establish the assistant's role and tone (direct, concise, supportive)
- Instruct it to produce a structured morning brief with sections:
  1. Quick status (2-3 sentences on overall situation)
  2. Urgent & time-sensitive items
  3. Goals reminder (short / medium / long term, pulled from long_term.md)
  4. Suggested time-blocked schedule for today (using real calendar events as anchors)
  5. Key focus recommendation (1 thing to protect time for today)
- Instruct it that it has write access to: daily log, master task list, calendar events
- Tell it the current date will be injected at runtime

IMPLEMENT context/templates/chat_prompt.txt:
System prompt for the ongoing chat mode (after the briefing):
- Same context as morning but no structured output required
- Be conversational, direct, and helpful
- Can suggest edits to task list, draft email replies, help think through research problems
- Always mention if it's updating a file

ADD endpoint: GET /api/context/health — returns context_health dict
ADD endpoint: GET /api/briefing/morning — triggers build_morning_context() and returns the full dict
```

---

## SESSION 5 — Anthropic API Integration & Chat Backend

```
I am continuing to build ResearchDesk. The context builder (context/context_builder.py)
is implemented and produces a structured system prompt. This session wires in the
Anthropic API for the briefing generation and chat.

IMPLEMENT services/anthropic_service.py:
Use the official `anthropic` Python SDK (already in requirements.txt).

- Function: generate_morning_briefing(system_prompt: str) -> str
  - Calls claude-sonnet-4-20250514 with the system prompt from context_builder
  - User message: "Good morning. Please give me today's briefing."
  - max_tokens: 2000
  - Returns the assistant's response text
  - Handles API errors gracefully, returns error message string if fails

- Function: chat(messages: list[dict], system_prompt: str) -> str
  - messages format: [{"role": "user"|"assistant", "content": "..."}]
  - Calls claude-sonnet-4-20250514 with full conversation history
  - max_tokens: 1500
  - system_prompt is rebuilt from context each call (stateless design — see note below)
  - Returns assistant response text

- Function: generate_schedule(tasks: str, calendar_events: str, date: str) -> str
  - Standalone skill call (no chat history)
  - System prompt: "You are a scheduling assistant. Generate a realistic time-blocked
    schedule for a researcher. Be specific about times. Include breaks."
  - User message: structured string with tasks + calendar events
  - max_tokens: 800
  - Returns formatted schedule as markdown

- Function: update_task_list(current_tasks: str, instruction: str) -> str
  - Standalone skill call for task management
  - Rewrites the master task list based on a natural language instruction
  - Returns new markdown content for the task list
  - Instruction examples: "mark X as done", "add Y as urgent", "remove completed items"

NOTE ON STATELESS DESIGN:
Each chat() call rebuilds the system prompt from current context files. This means
context stays fresh even mid-conversation. The frontend maintains the message history
array and sends it with every request. This is intentional.

IMPLEMENT routers/chat.py:
- POST /api/briefing/generate
  Body: {} (no body needed)
  Action: calls build_morning_context() then generate_morning_briefing()
  Returns: {"briefing": "...", "schedule": "...", "context_health": {...}}
  The briefing and schedule are generated in two separate Claude calls.

- POST /api/chat
  Body: {"messages": [...], "system_context_override": null}
  Action: rebuilds system prompt from context, calls chat()
  Returns: {"response": "...", "role": "assistant"}

- POST /api/tasks/update
  Body: {"instruction": "..."}
  Action: reads current tasks, calls update_task_list(), writes back result
  Returns: {"new_tasks": "...", "instruction_applied": "..."}

ERROR HANDLING: All endpoints return {"error": "..."} with HTTP 500 on failure.
Never let an API error crash the server.
```

---

## SESSION 6 — Frontend: Morning Briefing UI

```
I am continuing to build ResearchDesk. The backend is complete: FastAPI with endpoints
for /api/briefing/generate, /api/chat, /api/tasks/update, /api/calendar/today.
This session builds the frontend UI.

IMPLEMENT frontend/index.html as a complete, single-page app (no framework).
All CSS goes in frontend/styles.css. All JS goes in frontend/app.js.

DESIGN REQUIREMENTS:
- Clean, minimal, professional — like a paper notebook meets a terminal
- Color scheme: off-white background (#F5F4F0), dark text (#1a1a1a), 
  accent color: deep blue (#1B3A6B), secondary accent: warm amber (#C17F2A)
- Font: system-ui or Georgia for body, monospace for schedule/task blocks
- No external dependencies except one: marked.js (CDN) for markdown rendering
- Must work at 1280px+ width
- Two-panel layout: LEFT = structured daily brief, RIGHT = chat interface

LEFT PANEL — "Today's Brief":
- Header: "ResearchDesk" + today's date
- [Generate Briefing] button — calls POST /api/briefing/generate
- Loading state while generating (spinner + "Assembling your brief…")
- Sections once loaded (all rendered as markdown):
  1. Morning Brief (full text from briefing response)
  2. Today's Schedule (formatted time-block table or list)
  3. Task List (live, editable — see below)
- Task list section:
  - Renders master_tasks.md as a checklist
  - Each task has a checkbox — clicking it calls POST /api/tasks/update with instruction
    "mark '[task text]' as complete"
  - [+ Add Task] button opens inline input, submits via POST /api/tasks/update

RIGHT PANEL — "Chat":
- System status bar at top: shows auth status (GET /auth/status) and context health
- Chat message thread (scrollable)
- Input box at bottom with [Send] button and Shift+Enter support
- Message bubbles: user messages right-aligned, assistant left-aligned
- Assistant messages rendered with marked.js (supports markdown in responses)
- On load: check auth status. If not authenticated, show a banner:
  "Connect Google Account → [Connect]" which links to /auth/google/start
- Persist chat history in sessionStorage (clears when tab closes — intentional)

IMPLEMENT frontend/app.js:
- ResearchDeskApp object with methods: init(), generateBriefing(), sendChat(),
  updateTask(), checkAuthStatus(), renderMarkdown()
- On DOMContentLoaded: call init() which checks auth and loads task list
- All API calls use fetch() with proper error handling
- Show user-friendly error messages inline (not alert())

IMPLEMENT frontend/styles.css:
- Responsive two-panel grid (CSS Grid)
- Clean card components for each section
- Subtle box shadows, no heavy borders
- Print-friendly styles (hide chat panel when printing — user may want to print brief)
```

---

## SESSION 7 — End-of-Day Logging & Memory Updates

```
I am continuing to build ResearchDesk. The app is functional with morning briefing and
chat. This session adds the end-of-day flow for persisting memory.

IMPLEMENT services/eod_service.py (End of Day):
- Function: generate_daily_summary(chat_history: list[dict]) -> str
  - Calls Claude with the day's chat history
  - System prompt: "Extract a concise daily log entry from this conversation.
    Include: what was accomplished, key decisions made, items to carry forward tomorrow,
    and any updates needed to the project status file. Be brief — max 300 words."
  - Returns formatted markdown for appending to daily log

- Function: extract_project_updates(chat_history: list[dict], 
                                    current_projects_status: str) -> str
  - Calls Claude to update projects_status.md based on today's conversation
  - Returns the full updated projects_status.md content
  - Instruction: only update sections where progress was clearly discussed

- Function: suggest_task_updates(chat_history: list[dict], 
                                  current_tasks: str) -> str
  - Reviews chat for completed/new/changed tasks
  - Returns updated master_tasks.md content

ADD to routers/chat.py:
- POST /api/eod/summarize
  Body: {"messages": [...]}  (full day's chat history from frontend)
  Action:
    1. generate_daily_summary() → append to daily log
    2. extract_project_updates() → write to projects_status.md
    3. suggest_task_updates() → write to master_tasks.md
  Returns: {"log_entry": "...", "project_updates": "...", "task_updates": "..."}

ADD to frontend/index.html:
- [End Day] button in the left panel footer
- Clicking it sends the full session chat history to POST /api/eod/summarize
- Shows a summary of what was saved before the user closes the tab
- After successful save: clears sessionStorage chat history

ALSO IMPLEMENT a weekly summary function:
- Function: generate_weekly_summary(log_files: list[str]) -> str
  Reads the last 7 daily logs and produces a structured weekly summary:
  accomplishments, recurring blockers, goal progress.
  Only call this on Fridays (check with datetime.date.today().weekday() == 4).

ADD endpoint: GET /api/eod/weekly — returns weekly summary if Friday, else 
{"message": "Weekly summary available on Fridays"}
```

---

## SESSION 8 — Polish, Error Handling & Windows Launcher

```
I am finalizing ResearchDesk. The app is functionally complete. This session adds
robustness, a Windows launcher, and a setup guide.

TASKS FOR THIS SESSION:

1. IMPLEMENT scripts/start.bat
A Windows batch file that:
- Checks if Python is available
- Creates/activates a virtual environment (venv) if not already present
- Installs requirements.txt if needed
- Opens http://localhost:8000 in the default browser after a 2-second delay
- Starts the FastAPI server: uvicorn main:app --reload --port 8000

2. IMPLEMENT scripts/first_time_setup.py
An interactive CLI setup wizard that:
- Prompts the user to enter their ANTHROPIC_API_KEY
- Prompts for GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET
  (with instructions on where to find these in Google Cloud Console)
- Prompts for their name and role (writes to memory/long_term.md template)
- Writes the .env file
- Prints next steps

3. HARDEN main.py:
- Add startup event that checks: .env exists, ANTHROPIC_API_KEY is set,
  token.json exists (warns if not but doesn't block startup)
- Add a /api/status endpoint returning a full system health check:
  {"anthropic": bool, "google_auth": bool, "memory_files": bool, "projects_dir": bool}

4. IMPROVE ERROR HANDLING throughout:
- All service functions should catch and log exceptions, never crash the server
- API endpoints should return {"error": "human readable message"} on failure
- Frontend should display errors inline, not as browser alerts

5. WRITE README.md (complete version):
Step-by-step setup guide covering:
- Prerequisites (Python 3.11+, Google Cloud Console project setup with OAuth credentials)
- First time setup (run scripts/first_time_setup.py)
- Daily use (double-click scripts/start.bat)
- How to populate memory files (long_term.md, projects_status.md)
- How to add research documents to projects/
- Troubleshooting common issues

6. ADD to frontend: a settings panel (collapsible) showing:
- Current context health (token counts per layer)
- Auth status with reconnect button
- Link to open the memory/ and projects/ folders in Explorer
  (use a backend endpoint GET /api/open-folder?path=memory that runs: explorer {path})
```

