# ResearchDesk — Build Timeline & Claude Code Workflow

This document tells you exactly what to do, when, and how to interact optimally with
Claude Code across the full build. Follow it in order. Each session has a clear scope —
resist the urge to merge sessions or ask Claude to do more than described.

---

## Before You Start: One-Time Prerequisites

Complete these before Session 1. They take 30–60 minutes total.

### 1. Install Python 3.11+
Download from python.org. During install, check "Add Python to PATH".
Verify: open Command Prompt and run `python --version`

### 2. Install Node.js (needed for docx generation later, optional now)
Download LTS from nodejs.org.

### 3. Create a Google Cloud Project & OAuth Credentials
This is the most involved prerequisite. Set aside 20 minutes.

1. Go to console.cloud.google.com and create a new project (name it "ResearchDesk")
2. Enable these APIs: Google Calendar API, Gmail API, Google Drive API
3. Go to APIs & Services → OAuth consent screen → External → fill in app name
4. Go to Credentials → Create Credentials → OAuth client ID → Web application
5. Add authorized redirect URIs: http://localhost:8000/auth/google/callback
6. Download the credentials JSON — note your Client ID and Client Secret
7. Add yourself as a test user under OAuth consent screen → Test users

Keep your Client ID and Client Secret somewhere safe. You will paste them during first_time_setup.py.

### 4. Get your Anthropic API Key
Go to console.anthropic.com → API Keys → Create key. Save it.

### 5. Set up VS Code with Claude Code
- Install VS Code if not already present
- Install the Claude Code extension
- Sign in with your Anthropic account

### 6. Create your project folder
In Windows Explorer, create a folder: `C:\Users\[you]\researchdesk` (or wherever you prefer)
Open this folder in VS Code: File → Open Folder

---

## Build Schedule Overview

| Session | Focus | Estimated Time | Complexity |
|---------|-------|---------------|------------|
| 1 | Scaffold + FastAPI foundation | 30–45 min | Low |
| 2 | Google OAuth + Calendar | 45–60 min | Medium |
| 3 | Gmail + Local files | 30–45 min | Low–Medium |
| 4 | Memory system + Context builder | 45–60 min | Medium–High |
| 5 | Anthropic API + Chat backend | 30–45 min | Medium |
| 6 | Frontend UI | 60–90 min | Medium |
| 7 | End-of-day logging | 30–45 min | Medium |
| 8 | Polish + Launcher | 30–45 min | Low |

**Total build time: approximately 5–7 hours across 1–2 weeks**

Recommended pace: 1–2 sessions per day, with a gap in between to test manually.

---

## How to Use Claude Code Effectively

Before diving into sessions, internalize these principles:

### Always start a session by giving Claude Code the full prompt
Open a new Claude Code conversation, paste the entire session prompt from
`01_claude_code_prompts.md`. Do not summarize or shorten it. The prompts are written
to be comprehensive so Claude doesn't have to guess architecture.

### Never ask Claude Code to do two sessions at once
Each session is scoped deliberately. If you ask Claude to do sessions 3 and 4 together,
it will either half-implement both or run out of context. Trust the scope.

### After each session: review, run, commit
- Read through the key generated files (don't skip this)
- Run the app: `uvicorn main:app --reload --port 8000`
- Test the new endpoints manually (use browser or a tool like Insomnia/curl)
- If something doesn't work, stay in the same Claude Code session and ask for fixes
- Once working: `git commit -m "Session N complete: [feature]"`

### Keep a session log (file: `build_log.md` in your project)
After each session write 3 things: what was built, what works, any issues noted.
This helps you brief Claude Code if you need to revisit something later.

### Claude Code has no memory between sessions
Every new session starts fresh. The session prompts are written to compensate for this.
If you need Claude Code to fix something from a previous session, describe the issue
in full: what file, what function, what behavior you expect vs. what you're seeing.

---

## Detailed Session Guide

---

### SESSION 1 — Project Scaffold (Day 1)

**Before you start:**
- VS Code is open in your empty `researchdesk/` folder
- Claude Code extension is active

**How to run:**
1. Open Claude Code chat panel in VS Code
2. Paste the full SESSION 1 prompt from `01_claude_code_prompts.md`
3. Let Claude Code generate all files — this may take a few minutes
4. When it's done, open a terminal in VS Code (Ctrl+`) and run:
   ```
   pip install -r requirements.txt
   uvicorn main:app --reload --port 8000
   ```
5. Open browser to http://localhost:8000/api/health — should return `{"status":"ok"}`

**What to verify:**
- [ ] File structure matches the spec (check `03_file_structure.md`)
- [ ] App starts without errors
- [ ] /api/health endpoint responds
- [ ] .env.example file exists with all keys listed
- [ ] .gitignore includes .env, token.json, credentials.json, __pycache__

**If something's wrong:**
Stay in the same Claude Code session and paste: "The following error occurred when I ran
the app: [paste error]. Please fix it."

**Commit:** `git init && git add . && git commit -m "Session 1: scaffold complete"`

---

### SESSION 2 — Google OAuth & Calendar (Day 1 or 2)

**Before you start:**
- Session 1 is complete and app is running
- You have your Google Client ID and Client Secret ready
- Create `.env` by copying `.env.example` and filling in your Google credentials
  (leave ANTHROPIC_API_KEY for now)

**How to run:**
1. Start a new Claude Code session (fresh conversation)
2. Paste the SESSION 2 prompt
3. After generation, test the auth flow:
   - Navigate to http://localhost:8000/auth/google/start
   - Complete the Google sign-in flow
   - You should be redirected back to http://localhost:8000
   - Check that `token.json` was created in your project folder
4. Test: http://localhost:8000/api/calendar/today — should return your events (or empty list)

**What to verify:**
- [ ] OAuth flow completes without errors
- [ ] token.json is created after auth
- [ ] /auth/status returns {"authenticated": true, "email": "your@email.com"}
- [ ] /api/calendar/today returns valid JSON (even if empty list)

**Common issue:** Google may show a warning that the app is unverified. Click
"Advanced" → "Go to ResearchDesk (unsafe)" — this is normal for personal apps.

---

### SESSION 3 — Gmail & Local Files (Day 2)

**Before you start:**
- Session 2 is complete, OAuth is working
- Create a test file: drop any .md file into your `projects/` folder

**How to run:**
1. New Claude Code session, paste SESSION 3 prompt
2. Test Gmail: http://localhost:8000/api/briefing — check for flagged email data
3. Test file service: http://localhost:8000/api/files/list — should show your test file
4. Test task writing: use curl or Insomnia to POST to /api/log with {"content": "test"}
   Then check memory/daily_logs/ for the new file

**What to verify:**
- [ ] Gmail returns flagged emails (star an email in Gmail first if inbox is clean)
- [ ] File list shows files in projects/
- [ ] Daily log file is created when you POST to /api/log
- [ ] Security check: try reading a file outside the project (should fail)

---

### SESSION 4 — Memory & Context Builder (Day 3)

**This is the most important session architecturally.**

**Before you start:**
- Populate `memory/long_term.md` by hand — fill in your name, role, research areas,
  active projects. This is your "bedrock" context. Spend 10 minutes on it.
- Populate `memory/projects_status.md` with at least 1–2 projects
- Populate `tasks/master_tasks.md` with a few real tasks

**How to run:**
1. New Claude Code session, paste SESSION 4 prompt
2. After generation, test the context builder:
   ```
   python -c "from context.context_builder import build_morning_context; import json; ctx = build_morning_context(); print(json.dumps(ctx['context_health'], indent=2))"
   ```
3. Check that token counts are reasonable (should be well under 6000 total)
4. Test endpoint: GET /api/context/health

**What to verify:**
- [ ] build_morning_context() runs without errors
- [ ] system prompt is assembled and readable (print it)
- [ ] Token estimates are within budget (long_term < 800, projects < 1500, tasks < 800)
- [ ] Context health endpoint works

**Manual review:** Print and read the assembled system prompt. This is what Claude will
see every morning. Make sure it reads naturally and includes all your information.

---

### SESSION 5 — Anthropic API & Chat Backend (Day 3 or 4)

**Before you start:**
- Add ANTHROPIC_API_KEY to your .env file
- Sessions 1–4 are complete

**How to run:**
1. New Claude Code session, paste SESSION 5 prompt
2. After generation, test the briefing generation:
   - POST to /api/briefing/generate (can use browser fetch in console or Insomnia)
   - Expect a response with "briefing" and "schedule" fields
3. Test chat: POST to /api/chat with {"messages": [{"role":"user","content":"Hello"}]}

**What to verify:**
- [ ] Briefing generation returns a real Claude response (not an error)
- [ ] Chat endpoint responds conversationally
- [ ] Schedule is generated as a separate Claude call (check for separate fields)
- [ ] Errors return {"error": "..."} not a 500 crash

**Cost check:** Each morning briefing will use approximately 5,000–7,000 tokens
(system prompt + response). At Claude Sonnet pricing this is very cheap (< $0.02/day).

---

### SESSION 6 — Frontend UI (Day 4 or 5)

**This is the longest session.** Give Claude Code time; the UI is detailed.

**Before you start:**
- Sessions 1–5 are complete
- The backend is fully functional

**How to run:**
1. New Claude Code session, paste SESSION 6 prompt
2. After generation, reload http://localhost:8000 in browser
3. Click [Generate Briefing] and watch the morning brief populate
4. Try the chat panel
5. Try adding and completing a task

**What to verify:**
- [ ] Two-panel layout renders correctly
- [ ] [Generate Briefing] populates both panels
- [ ] Chat messages send and receive
- [ ] Auth status banner appears if not connected to Google
- [ ] Markdown renders properly in briefing and chat (check bold, lists, etc.)
- [ ] Task checkboxes work

**If the UI looks wrong:** Describe what you see vs. what you expect. Share a screenshot
description. Claude Code can fix CSS issues effectively with specific descriptions.

---

### SESSION 7 — End-of-Day Flow (Day 5 or 6)

**How to run:**
1. New Claude Code session, paste SESSION 7 prompt
2. Test by having a full "day" of chat, then clicking [End Day]
3. Check that memory/daily_logs/ has a new file with content
4. Check that projects_status.md was updated

**What to verify:**
- [ ] [End Day] button triggers the full EOD flow
- [ ] Daily log file is created with a useful summary
- [ ] projects_status.md is updated (compare before/after)
- [ ] master_tasks.md reflects completed tasks

---

### SESSION 8 — Polish & Launcher (Day 6 or 7)

**How to run:**
1. New Claude Code session, paste SESSION 8 prompt
2. Run scripts/first_time_setup.py on a fresh .env to test the setup wizard
3. Double-click scripts/start.bat — it should open the browser and start the server

**What to verify:**
- [ ] start.bat works from a cold start (delete venv, test again)
- [ ] /api/status returns health check for all components
- [ ] README.md is complete and accurate
- [ ] Settings panel in UI shows context health

---

## After the Build: First Real Week

### Day 1 of real use:
- Spend 20 minutes populating `memory/long_term.md` properly
- Populate `memory/projects_status.md` for all active projects
- Build out `tasks/master_tasks.md` with everything you're tracking
- Drop your key .md files (protocols, plans, manuscripts) into `projects/`
- Run the morning briefing — expect it to be rough the first day

### Days 2–5:
- Use the app each morning and evening
- After each evening EOD summary, review what Claude wrote to memory files
- Correct anything inaccurate manually (open the .md files in VS Code)
- The assistant gets better as memory files get more accurate

### End of Week 1:
- Review `memory/long_term.md` — trim anything outdated, add anything missing
- Review `memory/projects_status.md` — is each project's status accurate?
- Check `tasks/master_tasks.md` — clear out done items, review priorities

---

## Maintenance & Extension Tips

### Adding a new feature:
Start a new Claude Code session. Begin with: "I have a working Flask/FastAPI localhost
app called ResearchDesk with the following structure: [paste file tree]. I want to add
[feature]. Here are the relevant existing files: [paste relevant file contents]."
Never assume Claude Code knows your existing code — always provide it.

### When context files get too large:
The context health endpoint will warn you. If any layer exceeds budget:
- `long_term.md` over budget: archive old projects, trim to essentials
- `projects_status.md` over budget: move completed projects to an archive file
- `tasks/master_tasks.md` over budget: move SOMEDAY items to a separate backlog file
- Daily logs over budget: they auto-rotate (only last 3 days used), no action needed

### If the app breaks after an update:
Check the terminal for errors first. Paste the full error into a new Claude Code session
along with the relevant file contents. Don't describe the error — paste it verbatim.
