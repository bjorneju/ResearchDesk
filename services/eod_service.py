import json
import logging
from datetime import date, datetime, timezone
from pathlib import Path

import anthropic

from config import config
from services.anthropic_service import load_skill

logger = logging.getLogger(__name__)

_MODEL = "claude-sonnet-4-20250514"


def _client() -> anthropic.Anthropic:
    return anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)


def _format_history(chat_history: list[dict]) -> str:
    return "\n".join(
        f"[{m['role'].upper()}]: {m['content']}" for m in chat_history
    )


def generate_daily_summary(
    chat_history: list[dict],
    worked_tasks: list[dict] | None = None,
    upcoming_events: list[dict] | None = None,
    upcoming_tasks: list[dict] | None = None,
) -> str:
    if not chat_history:
        return "_No conversation recorded today._"
    formatted_history = _format_history(chat_history)

    # Format worked tasks
    if worked_tasks:
        worked_lines = "\n".join(
            f"- {t.get('title', '?')} — {t.get('time_spent_hours', 0)} hrs"
            for t in worked_tasks
        )
    else:
        worked_lines = "(none)"

    # Format upcoming: merge events + tasks with due dates, sort by date
    upcoming_items: list[tuple[str, str]] = []
    for e in (upcoming_events or []):
        date_str = e.get("start_time", e.get("start", ""))[:10]
        upcoming_items.append((date_str, e.get("title", "?")))
    for t in (upcoming_tasks or []):
        upcoming_items.append((t.get("due_date", ""), t.get("task", "?")))
    upcoming_items.sort(key=lambda x: x[0])
    if upcoming_items:
        upcoming_lines = "\n".join(f"- {d}: {title}" for d, title in upcoming_items[:14])
    else:
        upcoming_lines = "(none)"

    system_prompt = load_skill("daily_summary", {
        "CURRENT_DATE":  date.today().strftime("%A %d %B %Y"),
        "CHAT_HISTORY":  formatted_history,
        "WORKED_TASKS":  worked_lines,
        "UPCOMING":      upcoming_lines,
    })
    try:
        response = _client().messages.create(
            model=_MODEL,
            max_tokens=800,
            system=system_prompt,
            messages=[{"role": "user", "content": "Please write today's daily log entry."}],
        )
        return response.content[0].text
    except Exception as exc:
        logger.error("generate_daily_summary failed: %s", exc)
        return f"Error generating summary: {exc}"


def extract_project_updates(
    chat_history: list[dict], current_projects_status: str
) -> str:
    formatted_history = _format_history(chat_history)
    system_prompt = load_skill("project_updates", {
        "CURRENT_DATE":    date.today().strftime("%A %d %B %Y"),
        "PROJECTS_STATUS": current_projects_status,
        "CHAT_HISTORY":    formatted_history,
    })
    try:
        response = _client().messages.create(
            model=_MODEL,
            max_tokens=2000,
            system=system_prompt,
            messages=[{"role": "user", "content": "Please update the project status file."}],
        )
        return response.content[0].text
    except Exception as exc:
        logger.error("extract_project_updates failed: %s", exc)
        return current_projects_status


def suggest_task_updates(chat_history: list[dict], current_tasks: str) -> str:
    user_message = (
        f"Current master_tasks.md:\n\n{current_tasks}\n\n"
        f"Today's conversation:\n\n{_format_history(chat_history)}\n\n"
        "Review the conversation for completed, new, or changed tasks. "
        "Return the updated master_tasks.md content as markdown."
    )
    try:
        response = _client().messages.create(
            model=_MODEL,
            max_tokens=1500,
            system=(
                "You are a task list manager. Update the task list based on today's conversation. "
                "Return only the updated markdown task list, no explanation."
            ),
            messages=[{"role": "user", "content": user_message}],
        )
        return response.content[0].text
    except Exception as exc:
        logger.error("suggest_task_updates failed: %s", exc)
        return current_tasks


def generate_weekly_summary(log_files: list[str]) -> str:
    if not log_files:
        return "_No daily logs available for weekly summary._"
    combined = "\n\n---\n\n".join(log_files)
    system_prompt = load_skill("weekly_summary", {
        "CURRENT_DATE": date.today().strftime("%A %d %B %Y"),
        "RECENT_LOGS":  combined,
    })
    try:
        response = _client().messages.create(
            model=_MODEL,
            max_tokens=1000,
            system=system_prompt,
            messages=[{"role": "user", "content": "Please write this week's summary."}],
        )
        return response.content[0].text
    except Exception as exc:
        logger.error("generate_weekly_summary failed: %s", exc)
        return f"Error generating weekly summary: {exc}"


# ---------------------------------------------------------------------------
# EOD steps 4–7 (new)
# ---------------------------------------------------------------------------

def log_task_metrics(today_str: str) -> int:
    """Step 4: Append a task metrics table to today's daily log.

    Only includes tasks that were scheduled today (scheduled_date == today_str).
    Returns the count of tasks logged.
    """
    from services.file_service import get_tasks_unified, append_to_daily_log

    tasks = get_tasks_unified()
    scheduled = [
        t for t in tasks
        if t.get("scheduled_date") == today_str
    ]
    if not scheduled:
        return 0

    lines = [
        f"## Task Metrics — {today_str}",
        "| Task | Times Scheduled | Time Spent (hrs) | Final Column |",
        "|------|----------------|-----------------|--------------|",
    ]
    for t in scheduled:
        col = t.get("kanban_column") or "—"
        lines.append(
            f"| {t['title']} | {t.get('times_scheduled', 0)} "
            f"| {t.get('time_spent_hours', 0.0)} | {col} |"
        )
    append_to_daily_log("\n".join(lines))
    return len(scheduled)


def flush_in_progress_tasks(eod_time: datetime | None = None) -> int:
    """Step 5: Add actual elapsed time to any task still in_progress at EOD; clear in_progress_since.

    Appends a real work_session entry using in_progress_since as start and eod_time as end.
    Returns count of tasks flushed.
    """
    from services.file_service import read_task_state, write_task_state

    state = read_task_state()
    task_states = state.get("tasks", {})
    flushed = 0
    now = eod_time or datetime.now(timezone.utc)

    for task_id, entry in task_states.items():
        if entry.get("kanban_column") == "inprogress" and entry.get("in_progress_since"):
            since_iso = entry["in_progress_since"]
            try:
                since_dt = datetime.fromisoformat(since_iso)
                elapsed_h = round((now - since_dt).total_seconds() / 3600, 2)
                local_since = since_dt.astimezone()
                local_now = now.astimezone()
                session = {
                    "date": local_now.strftime("%Y-%m-%d"),
                    "start": local_since.strftime("%H:%M"),
                    "end": local_now.strftime("%H:%M"),
                    "hours": elapsed_h,
                }
            except Exception:
                elapsed_h = 1.0
                session = None

            prev = entry.get("time_spent_hours", 0.0)
            entry["time_spent_hours"] = round(prev + elapsed_h, 2)
            if session:
                sessions = list(entry.get("work_sessions", []))
                sessions.append(session)
                entry["work_sessions"] = sessions
            entry.pop("in_progress_since", None)
            flushed += 1

    if flushed:
        write_task_state(state)
    return flushed


def archive_schedule_to_log(today_str: str) -> int:
    """Step 5b: Append Schedule Archive section to today's daily log.

    Writes two tables:
    - Approved Schedule (morning): tasks with scheduled_date == today
    - Confirmed Schedule (end of day): same tasks with actual session times

    Returns count of tasks archived.
    """
    from services.file_service import get_tasks_unified, append_to_daily_log

    tasks = get_tasks_unified()
    scheduled = [
        t for t in tasks
        if t.get("scheduled_date") == today_str and t.get("scheduled_start")
    ]
    if not scheduled:
        return 0

    lines = ["## Schedule Archive", ""]

    # Approved schedule (morning slots)
    lines += [
        "### Approved Schedule (morning)",
        "| Time | Task | Task ID |",
        "|------|------|---------|",
    ]
    for t in scheduled:
        slot = f"{t.get('scheduled_start', '?')}–{t.get('scheduled_end', '?')}"
        lines.append(f"| {slot} | {t['title']} | {t['id']} |")

    lines += ["", "### Confirmed Schedule (end of day)",
              "| Time | Task | Task ID | Time Spent (hrs) | Start | End |",
              "|------|------|---------|-----------------|-------|-----|"]

    for t in scheduled:
        slot = f"{t.get('scheduled_start', '?')}–{t.get('scheduled_end', '?')}"
        sessions = [s for s in t.get("work_sessions", []) if s.get("date") == today_str]
        if sessions:
            actual_start = sessions[0].get("start", t.get("scheduled_start", "?"))
            actual_end = sessions[-1].get("end", t.get("scheduled_end", "?"))
            hours = round(sum(s.get("hours", 0) for s in sessions), 2)
        else:
            actual_start = t.get("scheduled_start", "?")
            actual_end = t.get("scheduled_end", "?")
            hours = t.get("time_spent_hours", 0)
        lines.append(f"| {slot} | {t['title']} | {t['id']} | {hours} | {actual_start} | {actual_end} |")

    append_to_daily_log("\n".join(lines))
    return len(scheduled)


def archive_todays_briefing(today_str: str) -> bool:
    """Step 6: Append today's briefing JSON to the daily log under ## Briefing Archive.

    Includes both the briefing text and the schedule text.
    Returns True if a briefing was found and archived, False otherwise.
    """
    from services.file_service import load_cached_briefing, append_to_daily_log

    cached = load_cached_briefing(today_str)
    if not cached:
        append_to_daily_log("## Briefing Archive\nNo briefing generated.")
        return False

    briefing_text = cached.get("briefing_text", "(no briefing text)")
    schedule = cached.get("schedule", "")
    generated_at = cached.get("generated_at", "unknown")

    schedule_section = ""
    if schedule:
        if isinstance(schedule, str):
            schedule_section = f"\n\n### Schedule\n{schedule}"
        elif isinstance(schedule, dict):
            import json
            schedule_section = f"\n\n### Schedule\n```json\n{json.dumps(schedule, indent=2)}\n```"

    content = (
        f"## Briefing Archive\n"
        f"_Generated at: {generated_at}_\n\n"
        f"{briefing_text}"
        f"{schedule_section}"
    )
    append_to_daily_log(content)
    return True


def clear_daily_state(today_str: str) -> dict:
    """Step 7: Clear scheduled_date and in_progress_since; delete briefing cache.

    Does NOT clear times_scheduled or time_spent_hours (cumulative).
    Returns {"tasks_cleared": N, "briefing_deleted": bool}.
    """
    from services.file_service import read_task_state, write_task_state, delete_briefing_cache

    state = read_task_state()
    task_states = state.get("tasks", {})
    cleared = 0

    for task_id, entry in task_states.items():
        changed = False
        if entry.get("scheduled_date") == today_str:
            entry.pop("scheduled_date", None)
            changed = True
        # Clear any lingering in_progress_since (should already be flushed by step 5)
        if entry.get("in_progress_since"):
            entry.pop("in_progress_since", None)
            changed = True
        if changed:
            cleared += 1

    if cleared:
        write_task_state(state)

    briefing_deleted = delete_briefing_cache(today_str)
    return {"tasks_cleared": cleared, "briefing_deleted": briefing_deleted}


def clear_todays_scheduled_dates(today_str: str) -> int:
    """Legacy wrapper: clear scheduled_date for tasks scheduled today. Use clear_daily_state instead."""
    result = clear_daily_state(today_str)
    return result["tasks_cleared"]
