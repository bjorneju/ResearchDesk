# ResearchDesk

A localhost research assistant web app for daily briefings and AI-assisted work sessions.

## Setup

1. **Clone and install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

2. **Configure secrets**
   ```bash
   cp .env.example .env
   # Edit .env and fill in your API keys
   ```

3. **Run the app**
   ```bash
   uvicorn main:app --reload --port 8000
   ```

4. **Open in browser**
   Navigate to http://localhost:8000

## Project Structure

- `main.py` — FastAPI app entry point
- `config.py` — Environment variable loader
- `services/` — Business logic (Claude, Google APIs, file readers)
- `routers/` — API route handlers
- `frontend/` — Single-page HTML/CSS/JS app
- `memory/` — Persistent AI memory files
- `tasks/` — Task tracking
- `projects/` — Project notes and context files
- `context/` — Prompt templates
