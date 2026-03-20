# ResearchDesk

A personal research assistant that runs locally. It combines your calendar, email,
project notes, and task list into a morning briefing, and keeps a running chat session
throughout the day. At the end of the day it writes a log entry and updates your memory
files automatically.

---

## Prerequisites

- **Python 3.11 or newer** — download from [python.org](https://www.python.org/downloads/).
  During installation on Windows, check **"Add Python to PATH"**.
- A **Google Cloud project** with Calendar and Gmail APIs enabled and an OAuth 2.0
  client ID configured (see Step 2 below).
- An **Anthropic API key** from [console.anthropic.com](https://console.anthropic.com/).
- **ffmpeg** — required for long audio splitting (`apt install ffmpeg` / `brew install ffmpeg` / `choco install ffmpeg`)

---

## First-Time Setup

### Step 1 — Run the setup wizard

Open a terminal in the project root and run:

```
python scripts/first_time_setup.py
```

The wizard will prompt you for:

| Prompt | Where to get it |
|--------|-----------------|
| `ANTHROPIC_API_KEY` | [console.anthropic.com](https://console.anthropic.com/) → API Keys |
| `GOOGLE_CLIENT_ID` | Google Cloud Console (see Step 2) |
| `GOOGLE_CLIENT_SECRET` | Google Cloud Console (see Step 2) |
| Your name and role | Written to `memory/long_term.md` |

It writes a `.env` file and pre-fills `memory/long_term.md`.

---

### Step 2 — Set up Google OAuth credentials

1. Go to [console.cloud.google.com](https://console.cloud.google.com/) and create a new
   project (or select an existing one).
2. In the left menu, go to **APIs & Services → Library** and enable:
   - **Google Calendar API**
   - **Gmail API**
3. Go to **APIs & Services → OAuth consent screen**.
   - Choose **External**, fill in App name and your email, save.
   - Under **Scopes**, add:
     - `https://www.googleapis.com/auth/calendar.readonly`
     - `https://www.googleapis.com/auth/gmail.readonly`
   - Under **Test users**, add your Gmail address.
4. Go to **APIs & Services → Credentials → + Create Credentials → OAuth client ID**.
   - Application type: **Web application**
   - Under **Authorized redirect URIs** add: `http://localhost:8000/auth/google/callback`
   - Click **Create**. Copy the **Client ID** and **Client Secret**.
5. Paste those values when prompted by the setup wizard (or edit `.env` directly).

---

### Step 3 — Connect your Google account

1. Start the app (see Daily Use below).
2. A yellow banner will appear at the top: **"Google account not connected"**.
3. Click **Connect Google Account** and complete the OAuth flow in your browser.
4. You are redirected back to the app. The banner disappears.

Your credentials are saved to `token.json` and refreshed automatically.

---

## Daily Use

**Windows:** double-click `scripts\start.bat`.

The script:
1. Creates a virtual environment (`venv/`) on first run.
2. Installs Python dependencies from `requirements.txt`.
3. Opens `http://localhost:8000` in your browser after a 2-second delay.
4. Starts the FastAPI server with auto-reload.

**Mac / Linux:**
```bash
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

Then open `http://localhost:8000`.

---

## How to populate your memory files

ResearchDesk reads two memory files before every briefing and chat session:

### `memory/long_term.md`

Persistent facts about you. Edit this file in any text editor.

```markdown
## About Me
- Name: Alex Smith
- Role: PhD researcher in computational biology

## Preferences & Work Style
- Prefer concise bullet-point summaries
- Morning focus block: 9–12

## Recurring Context
- Timezone: Europe/Berlin
- Primary tools: Python, Jupyter, Zotero
```

### `memory/projects_status.md`

Current state of your active projects. The app updates this automatically at end of day.
You can also edit it manually.

```markdown
# Project Status

## Protein Folding Model
- **Status:** In progress
- **Last update:** 2025-03-19
- Training run started; awaiting GPU results

## Grant Proposal — ERC Consolidator
- **Status:** Draft
- **Deadline:** 2025-04-15
- Intro section complete; methods section in progress
```

---

## How to add research documents

Drop files into the `projects/` folder (or into project subfolders). ResearchDesk
reads them and includes their content in the context sent to Claude.

**Supported file types:**
- `.md`, `.txt` — plain text and markdown (recommended format)
- `.docx` — Word documents (modern format)
- `.pdf` — PDF files with extractable text (not scanned/image PDFs)
- `.xlsx` — Excel spreadsheets (cell values extracted sheet by sheet)

**Not directly supported:**
- `.doc` — legacy Word format. Open in Word and Save As .docx to convert.
- Scanned PDFs — ResearchDesk will warn you if a PDF contains no extractable text.

Keep individual files under ~10,000 words for best results. The app limits total project
context to ~10,000 characters to stay within the token budget.

---

## Choosing a calendar

By default ResearchDesk reads from your primary Google Calendar. To use a specific
subcalendar (recommended):

1. Start the app and visit: `http://localhost:8000/api/calendar/list`
2. Find the calendar you want to use and copy its `id` field
3. Add to your `.env` file: `GOOGLE_CALENDAR_ID=your-calendar-id-here`
4. Restart the app

Calendar IDs look like either an email address (for personal calendars) or a long
string ending in `@group.calendar.google.com` (for shared/named calendars).

---

### Connecting Google Drive folders (optional)

ResearchDesk separates Drive access into read and write:

**Read folders** — ResearchDesk reads files from these and includes their content
in Claude's context each morning. Add as many as you like, including folders shared
with you ("Shared with me" in Google Drive).

**Write folder** — ResearchDesk will only ever create or modify files in this one
folder. Use a folder you own.

To set up:
1. Open each folder in Google Drive and copy its ID from the URL:
   `drive.google.com/drive/folders/[FOLDER ID IS HERE]`
   This works for your own folders and for folders shared with you.
2. Add to your `.env` file:
```
GOOGLE_DRIVE_READ_FOLDER_IDS=id1,id2,id3
GOOGLE_DRIVE_WRITE_FOLDER_ID=id_of_your_write_folder
```
   The write folder can also appear in the read list if you want Claude to read it.
3. Restart the app
4. Visit http://localhost:8000/api/drive/status to confirm files are visible

**Troubleshooting — 403 error / access denied:**
The Drive API requires the `drive.readonly` OAuth scope. If you see 403 errors:
1. Google Cloud Console → APIs & Services → OAuth consent screen → add scope:
   `https://www.googleapis.com/auth/drive.readonly`
2. Delete `token.json` from the project root
3. Restart the app and re-authenticate at http://localhost:8000/auth/google/start

Note: Only files directly inside each folder are read — subfolders are not traversed.

---

## Settings panel

Click the **⚙ Settings** button (top-right of the chat panel) to open the settings panel.
It shows:

- **System health** — whether the Anthropic key, Google auth, memory files, and projects
  folder are all present.
- **Context health** — approximate token usage per context layer.
- **Reconnect Google** — links back to the OAuth flow if your token expires.
- **Open folders** — opens `memory/` or `projects/` in Windows Explorer (Windows only;
  on other platforms it uses the default file manager).

---

## Troubleshooting

### "Could not generate briefing" / chat returns an error

- Check that `ANTHROPIC_API_KEY` is set in `.env` and is valid.
- Look at the terminal running the server for the full Python traceback.

### Google calendar/email shows as empty

- Complete the Google OAuth flow (Step 3 above).
- Make sure both the Calendar and Gmail APIs are enabled in your Cloud project.
- Check that your Gmail address is in the **Test users** list on the OAuth consent screen.
- If the token expires, click **Reconnect Google** in the settings panel.

### `token.json` warning on startup

- This is normal if you haven't completed the Google OAuth flow yet.
- The app works without it; calendar and email context will be empty.

### Google auth fails with "state mismatch"

The server may have restarted during the login flow. Visit
`http://localhost:8000/auth/google/start` to begin again.

---

### "Access denied" error from the server

- A file path is resolving outside the allowed directories (`projects/`, `memory/`,
  `tasks/`). Check that `LOCAL_PROJECTS_DIR`, `LOCAL_MEMORY_DIR`, and `LOCAL_TASKS_FILE`
  in `.env` point to the correct locations.

### Port 8000 already in use

- Another process is using port 8000. Either stop it, or change `APP_PORT=8001` in `.env`
  and update the redirect URI in Google Cloud Console accordingly.

### Virtual environment issues on Windows

- If `start.bat` reports a venv error, delete the `venv/` folder and run `start.bat` again.
- Make sure you are running Python 3.11+: `python --version`.

---

## Project structure

```
ResearchDesk/
├── main.py                  — FastAPI app entry point
├── config.py                — Environment variable loader
├── requirements.txt         — Python dependencies
├── .env                     — Your secrets (not committed)
├── .env.example             — Template for .env
│
├── scripts/
│   ├── start.bat            — Windows launcher
│   └── first_time_setup.py  — Setup wizard
│
├── routers/
│   ├── auth.py              — Google OAuth endpoints
│   ├── briefing.py          — Calendar, task, log endpoints
│   └── chat.py              — Briefing, chat, EOD endpoints
│
├── services/
│   ├── anthropic_service.py — Claude API calls
│   ├── calendar_service.py  — Google Calendar
│   ├── gmail_service.py     — Gmail
│   ├── google_auth.py       — OAuth flow helpers
│   ├── drive_service.py     — Google Drive folder access
│   ├── file_service.py      — File I/O with path safety
│   └── eod_service.py       — End-of-day summarisation
│
├── context/
│   └── context_builder.py   — Assembles layered context
│
├── memory/
│   ├── long_term.md         — Persistent facts about you
│   ├── projects_status.md   — Current project states
│   └── daily_logs/          — Auto-generated daily log entries
│
├── tasks/
│   └── master_tasks.md      — Your task list
│
├── projects/                — Drop research documents here
│
└── frontend/
    ├── index.html
    ├── voice.html
    ├── styles.css
    └── app.js

---

### Voice check-in (mobile)

A mobile-optimised page for voice check-ins during your commute.
Three modes: morning check-in, afternoon log, evening reflection, and freeform voice notes.

**Setup:**
1. Get an OpenAI API key at platform.openai.com (costs ~$0.01 per session)
2. Add to `.env`: `OPENAI_API_KEY=your-key-here`
3. Restart the app

**Accessing from your phone:**

On home WiFi: find your PC's local IP (run `ipconfig` in Command Prompt, look for
IPv4 Address under WiFi). Visit `http://[YOUR-IP]:8000/voice` and bookmark it.

From anywhere (mobile data): install ngrok (ngrok.com/download), then run:
`ngrok http 8000`
Visit the https URL ngrok provides + `/voice`. For a stable URL, create a free
ngrok account which gives you one permanent subdomain.

**Voice log storage:**
- Weekly logs: `memory/voice_logs/YYYY-Www.md` (all check-ins for that week)
- Voice notes: `memory/voice_logs/notes/YYYY-MM-DD_HHMM_project.md`
- Search notes: `GET /api/voice/notes?query=keyword&project=name&days=30`

**Morning workflow:** Complete check-in on commute → arrive at desk →
click Generate Briefing (check-in is automatically included in context).

**Evening workflow:** Complete reflection on commute → saved automatically
to today's daily log. No further action needed.
```

---

### Mobile voice recording (async, no server needed)

Voice recordings are uploaded from your phone directly to Google Drive and
processed automatically the next time you generate a morning briefing.

**One-time setup:**

1. Get your Google OAuth Client ID from Google Cloud Console
   (same project as ResearchDesk — APIs & Services → Credentials → your OAuth client)
2. Open `frontend/voice_mobile.html` and replace:
   - `YOUR_GOOGLE_CLIENT_ID_HERE` with your actual Client ID
   - `YOUR_VOICE_INBOX_FOLDER_ID_HERE` with the folder ID from running:
     `GET http://localhost:8000/api/voice/upload-token`
     (look for `inbox_folder_id` in the response)
3. Make sure `http://localhost:8000` AND your Netlify URL are both in the
   "Authorized JavaScript origins" in your Google Cloud Console OAuth client settings
4. Deploy to Netlify:
   - Go to netlify.com → Add new site → Deploy manually
   - Drag just the `voice_mobile.html` file into the deploy area
   - You get a permanent URL like `https://your-name.netlify.app`
5. Open that URL on your iPhone and bookmark it (or Add to Home Screen)

**Daily use:**
- Morning commute: open bookmark → Morning check-in → record 4 answers → upload
- Arrive at desk → open ResearchDesk → Generate Briefing
  (recordings are automatically processed before the briefing is generated)
- Evening commute: open bookmark → Evening reflection → record → upload

**Token expiry:** Google OAuth tokens from the phone page expire after 1 hour.
If you see an auth error, just tap "Connect Google Account" again — it's instant.
