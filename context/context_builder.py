"""
context_builder.py — assembles layered memory into a morning context dict.

Layer budgets (tokens):
  long_term        ~800
  projects_status  ~1500
  tasks            ~800
  recent_logs      ~600
  live data        ~1000
  morning_intake   ~400
  voice_logs       ~600
"""
import asyncio
from datetime import date, datetime, timezone
from pathlib import Path

from config import config
from services.calendar_service import get_todays_events, get_tomorrows_events, get_upcoming_events
from services.file_service import (
    read_memory_file,
    read_master_tasks,
    read_project_files_summary,
    read_recent_daily_logs,
    get_tasks_with_due_dates,
)
from services.gmail_service import get_email_summary_for_briefing
from services import drive_service

# ---------------------------------------------------------------------------
# Token budgets per layer
# ---------------------------------------------------------------------------
BUDGETS = {
    "long_term": 800,
    "projects_status": 1500,
    "project_files": 1500,
    "tasks": 800,
    "recent_logs": 600,
    "live_data": 1000,
    "drive_files": 1500,
    "morning_intake": 400,
    "voice_logs": 600,
}

_TEMPLATE_DIR = Path(__file__).parent / "templates"


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def build_morning_context() -> dict:
    """Fetch and assemble all context layers. Returns a dict with all layers
    plus the assembled system prompt and a token estimate."""
    long_term = read_memory_file("long_term.md")
    projects_status = read_memory_file("projects_status.md")
    project_files = read_project_files_summary()
    tasks = read_master_tasks()
    recent_logs = read_recent_daily_logs(days=3)

    # Live data
    today_events = get_todays_events()
    tomorrow_events = get_tomorrows_events()
    upcoming_events = get_upcoming_events(days=14)
    emails = get_email_summary_for_briefing(max_emails=5)
    due_date_tasks = get_tasks_with_due_dates()

    calendar_today = _format_events(today_events, "today")
    calendar_tomorrow = _format_events(tomorrow_events, "tomorrow")
    upcoming_events_text = _format_upcoming_events(upcoming_events)
    due_date_tasks_text = _format_due_date_tasks(due_date_tasks)

    # Morning intake (voice check-in from today, if exists)
    intake_path = Path(config.LOCAL_MEMORY_DIR) / "morning_intake.md"
    if intake_path.exists():
        intake_content = intake_path.read_text(encoding="utf-8")
        today_str = date.today().strftime("%Y-%m-%d")
        morning_intake = intake_content if today_str in intake_content else ""
    else:
        morning_intake = ""

    # Recent voice logs (last 3 days of check-ins)
    from services.voice_service import get_recent_voice_logs
    voice_logs = get_recent_voice_logs(days=3, summary_only=True)

    context = {
        "long_term": long_term or "(none)",
        "projects_status": projects_status or "(none)",
        "project_files": project_files,
        "tasks": tasks or "(none)",
        "recent_logs": recent_logs or "(none)",
        "calendar_today": calendar_today,
        "calendar_tomorrow": calendar_tomorrow,
        "emails": emails or "(none)",
        "drive_files": drive_service.get_drive_folder_summary(),
        "morning_intake": morning_intake,
        "voice_logs": voice_logs,
        "upcoming_events": upcoming_events_text,
        "due_date_tasks": due_date_tasks_text,
    }

    context["assembled_system_prompt"] = assemble_system_prompt(context)
    context["token_estimate"] = estimate_tokens(context["assembled_system_prompt"])
    return context


async def build_morning_context_async() -> dict:
    """Async version of build_morning_context: fetches all I/O concurrently.

    Network calls (Calendar, Gmail, Drive) and local file reads all run in
    parallel via asyncio.gather + asyncio.to_thread, cutting wall-clock time
    from ~sequential-sum to ~max-single-call.
    """
    from services.voice_service import get_recent_voice_logs

    def _read_morning_intake() -> str:
        intake_path = Path(config.LOCAL_MEMORY_DIR) / "morning_intake.md"
        if not intake_path.exists():
            return ""
        content = intake_path.read_text(encoding="utf-8")
        today_str = date.today().strftime("%Y-%m-%d")
        return content if today_str in content else ""

    # Run all blocking I/O concurrently
    (
        long_term,
        projects_status,
        project_files,
        tasks,
        recent_logs,
        voice_logs,
        today_events,
        tomorrow_events,
        upcoming_events,
        emails,
        drive_summary,
        morning_intake,
        due_date_tasks,
    ) = await asyncio.gather(
        asyncio.to_thread(read_memory_file, "long_term.md"),
        asyncio.to_thread(read_memory_file, "projects_status.md"),
        asyncio.to_thread(read_project_files_summary),
        asyncio.to_thread(read_master_tasks),
        asyncio.to_thread(read_recent_daily_logs, 3),
        asyncio.to_thread(get_recent_voice_logs, 3, True),
        asyncio.to_thread(get_todays_events),
        asyncio.to_thread(get_tomorrows_events),
        asyncio.to_thread(get_upcoming_events, 14),
        asyncio.to_thread(get_email_summary_for_briefing, 5),
        asyncio.to_thread(drive_service.get_drive_folder_summary),
        asyncio.to_thread(_read_morning_intake),
        asyncio.to_thread(get_tasks_with_due_dates),
    )

    calendar_today = _format_events(today_events, "today")
    calendar_tomorrow = _format_events(tomorrow_events, "tomorrow")
    upcoming_events_text = _format_upcoming_events(upcoming_events)
    due_date_tasks_text = _format_due_date_tasks(due_date_tasks)

    context = {
        "long_term": long_term or "(none)",
        "projects_status": projects_status or "(none)",
        "project_files": project_files,
        "tasks": tasks or "(none)",
        "recent_logs": recent_logs or "(none)",
        "calendar_today": calendar_today,
        "calendar_tomorrow": calendar_tomorrow,
        "emails": emails or "(none)",
        "drive_files": drive_summary,
        "morning_intake": morning_intake,
        "voice_logs": voice_logs,
        "upcoming_events": upcoming_events_text,
        "due_date_tasks": due_date_tasks_text,
    }

    context["assembled_system_prompt"] = assemble_system_prompt(context)
    context["token_estimate"] = estimate_tokens(context["assembled_system_prompt"])
    return context


def assemble_system_prompt(context: dict) -> str:
    """Build the full system prompt string from the context dict."""
    today_str = datetime.now(timezone.utc).strftime("%A, %B %-d, %Y")
    return f"""You are ResearchDesk, a direct and concise research assistant for the researcher described below.

Today's date: {today_str}

## Your researcher's profile
{context.get("long_term", "(none)")}

## Active project status
{context.get("projects_status", "(none)")}

## Research documents (from projects/ folder)
{context.get("project_files", "(none)")}

## Current task list
{context.get("tasks", "(none)")}

## Recent activity (last 3 days)
{context.get("recent_logs", "(none)")}

## Today's calendar
{context.get("calendar_today", "(none)")}

## Tomorrow's calendar
{context.get("calendar_tomorrow", "(none)")}

## Flagged emails
{context.get("emails", "(none)")}

## Google Drive documents
{context.get("drive_files", "(none)")}

## Morning check-in (today, voice)
{context.get("morning_intake", "(none)")}

## Recent voice logs (last 3 days)
{context.get("voice_logs", "(none)")}"""


def estimate_tokens(text: str) -> int:
    """Rough token estimate: characters / 4."""
    return int(len(text) / 4)


def get_context_health() -> dict:
    """Return token counts per layer, total, and budget-exceeded flags."""
    long_term = read_memory_file("long_term.md")
    projects_status = read_memory_file("projects_status.md")
    project_files = read_project_files_summary()
    tasks = read_master_tasks()
    recent_logs = read_recent_daily_logs(days=3)

    today_events = get_todays_events()
    tomorrow_events = get_tomorrows_events()
    emails = get_email_summary_for_briefing(max_emails=5)
    live_text = (
        _format_events(today_events, "today")
        + _format_events(tomorrow_events, "tomorrow")
        + (emails or "")
    )

    intake_path = Path(config.LOCAL_MEMORY_DIR) / "morning_intake.md"
    if intake_path.exists():
        intake_content = intake_path.read_text(encoding="utf-8")
        today_str = date.today().strftime("%Y-%m-%d")
        morning_intake = intake_content if today_str in intake_content else ""
    else:
        morning_intake = ""

    from services.voice_service import get_recent_voice_logs
    voice_logs = get_recent_voice_logs(days=3, summary_only=True)

    counts = {
        "long_term": estimate_tokens(long_term),
        "projects_status": estimate_tokens(projects_status),
        "project_files": estimate_tokens(project_files),
        "tasks": estimate_tokens(tasks),
        "recent_logs": estimate_tokens(recent_logs),
        "live_data": estimate_tokens(live_text),
        "drive_files": estimate_tokens(drive_service.get_drive_folder_summary()),
        "morning_intake": estimate_tokens(morning_intake),
        "voice_logs": estimate_tokens(voice_logs),
    }
    total = sum(counts.values())
    exceeded = {layer: counts[layer] > budget for layer, budget in BUDGETS.items()}

    return {
        "token_counts": counts,
        "budgets": BUDGETS,
        "total_tokens": total,
        "exceeded": exceeded,
        "any_exceeded": any(exceeded.values()),
    }


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _format_upcoming_events(events: list[dict]) -> str:
    """Format upcoming calendar events for the briefing context."""
    if not events:
        return "No upcoming deadline-relevant events in the next 14 days."
    lines = []
    for e in events:
        start = e.get("start_time", "")
        # All-day events have date-only start_time (no 'T')
        if start and "T" not in start:
            date_str = start
        else:
            date_str = _short_time(start) if start else "?"
        lines.append(f"- [{date_str}] {e['title']}")
    return "\n".join(lines)


def _format_due_date_tasks(tasks: list[dict]) -> str:
    """Format tasks-with-due-dates list for the briefing context."""
    if not tasks:
        return "No tasks with explicit due dates found."
    lines = [f"- [{t['due_date']}] {t['task']}" for t in tasks]
    return "\n".join(lines)


def _format_events(events: list[dict], label: str) -> str:
    if not events:
        return f"No events {label}."
    lines = []
    for e in events:
        start = _short_time(e.get("start_time", ""))
        end = _short_time(e.get("end_time", ""))
        attendees = e.get("attendees", [])
        attendee_str = f" (with {', '.join(attendees)})" if attendees else ""
        lines.append(f"- {start}–{end}  {e['title']}{attendee_str}")
    return "\n".join(lines)


def _short_time(iso: str) -> str:
    """Convert an ISO datetime string to a short HH:MM representation."""
    if not iso:
        return "?"
    try:
        dt = datetime.fromisoformat(iso)
        return dt.strftime("%H:%M")
    except ValueError:
        return iso[:10]  # fallback to date portion for all-day events
