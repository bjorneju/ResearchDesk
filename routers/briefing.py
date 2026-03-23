import logging
import re
from datetime import date, datetime, timezone
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from config import config
from context.context_builder import build_morning_context, get_context_health
from services.calendar_service import get_todays_events, get_tomorrows_events
from services.file_service import (
    list_project_files,
    list_project_subdirs,
    read_master_tasks,
    write_master_tasks,
    append_to_daily_log,
    load_cached_briefing,
    save_briefing_cache,
    get_tasks_unified,
    patch_task_state,
    read_task_state,
    write_task_state,
    read_daily_log,
    list_daily_log_dates,
    TASK_STATE_FILE,
)

logger = logging.getLogger(__name__)
router = APIRouter(tags=["briefing"])


# ---------------------------------------------------------------------------
# Calendar
# ---------------------------------------------------------------------------

@router.get("/api/calendar/today")
async def calendar_today():
    try:
        return get_todays_events()
    except Exception as exc:
        logger.error("calendar_today failed: %s", exc)
        return JSONResponse(status_code=500, content={"error": str(exc)})


@router.get("/api/calendar/tomorrow")
async def calendar_tomorrow():
    try:
        return get_tomorrows_events()
    except Exception as exc:
        logger.error("calendar_tomorrow failed: %s", exc)
        return JSONResponse(status_code=500, content={"error": str(exc)})


@router.get("/api/calendar/list")
async def list_calendars():
    """
    Returns all calendars accessible to the authenticated Google account.
    Use this to find the calendarId to set in your .env file.
    """
    try:
        from services.google_auth import get_credentials
        from googleapiclient.discovery import build
        creds = get_credentials()
        service = build("calendar", "v3", credentials=creds)
        calendar_list = service.calendarList().list().execute()
        calendars = [
            {
                "id": cal["id"],
                "name": cal.get("summary", ""),
                "primary": cal.get("primary", False),
                "access_role": cal.get("accessRole", ""),
            }
            for cal in calendar_list.get("items", [])
        ]
        return {
            "current_read_calendars": config.calendar_ids,
            "current_write_calendar": config.calendar_write_id,
            "available_calendars": calendars,
        }
    except Exception as e:
        return {"error": str(e)}


# ---------------------------------------------------------------------------
# Files
# ---------------------------------------------------------------------------

@router.get("/api/files/list")
async def files_list():
    try:
        return list_project_files()
    except Exception as exc:
        logger.error("files_list failed: %s", exc)
        return JSONResponse(status_code=500, content={"error": str(exc)})


# ---------------------------------------------------------------------------
# Tasks
# ---------------------------------------------------------------------------

@router.get("/api/tasks")
async def tasks_get():
    """Return all tasks as unified structured model plus raw markdown.

    Response: {"tasks": [...], "raw": "..."}
    The "tasks" array is the unified model (id, title, kanban_column, schedule fields, etc.).
    The "raw" field is the unmodified master_tasks.md content for AI/display use.
    """
    try:
        return {"tasks": get_tasks_unified(), "raw": read_master_tasks()}
    except Exception as exc:
        logger.error("tasks_get failed: %s", exc)
        return JSONResponse(status_code=500, content={"error": str(exc)})


class TasksBody(BaseModel):
    content: str


@router.post("/api/tasks")
async def tasks_post(body: TasksBody):
    try:
        write_master_tasks(body.content)
        return {"status": "ok"}
    except Exception as exc:
        logger.error("tasks_post failed: %s", exc)
        return JSONResponse(status_code=500, content={"error": str(exc)})


class TaskPatchBody(BaseModel):
    kanban_column: str | None = None
    scheduled_start: str | None = None
    scheduled_end: str | None = None
    scheduled_date: str | None = None
    status: str | None = None
    time_spent_hours: float | None = None


@router.patch("/api/tasks/{task_id}")
async def tasks_patch(task_id: str, body: TaskPatchBody):
    """Partial update for a task's kanban/schedule state (sidecar only).

    Accepts any subset of: kanban_column, scheduled_start, scheduled_end,
    scheduled_date, status. Pass null to clear a field.

    Automatically tracks in_progress timing:
    - Moving TO 'inprogress' sets in_progress_since timestamp.
    - Moving AWAY FROM 'inprogress' appends a work_session with precise start/end.
    Returns the updated unified task list.
    """
    try:
        fields = body.model_dump(exclude_unset=True)

        # Track in_progress timing transitions
        new_column = fields.get("kanban_column")
        if new_column is not None:
            state = read_task_state()
            entry = state.get("tasks", {}).get(task_id, {})
            old_column = entry.get("kanban_column")

            if new_column == "inprogress" and old_column != "inprogress":
                # Starting work — record UTC timestamp
                fields["in_progress_since"] = datetime.now(timezone.utc).isoformat()

            elif old_column == "inprogress" and new_column != "inprogress":
                # Stopping work — compute elapsed and append a real session entry
                since_iso = entry.get("in_progress_since")
                if since_iso:
                    try:
                        since_dt = datetime.fromisoformat(since_iso)
                        now_dt = datetime.now(timezone.utc)
                        elapsed_h = round((now_dt - since_dt).total_seconds() / 3600, 2)
                        # Local times for display
                        local_since = since_dt.astimezone()
                        local_now = now_dt.astimezone()
                        session = {
                            "date": local_now.strftime("%Y-%m-%d"),
                            "start": local_since.strftime("%H:%M"),
                            "end": local_now.strftime("%H:%M"),
                            "hours": elapsed_h,
                        }
                        sessions = list(entry.get("work_sessions", []))
                        sessions.append(session)
                        fields["work_sessions"] = sessions
                        prev_spent = entry.get("time_spent_hours", 0.0)
                        fields["time_spent_hours"] = round(prev_spent + elapsed_h, 2)
                    except Exception:
                        pass
                fields["in_progress_since"] = None  # clear sentinel

        patch_task_state(task_id, fields)
        return {"tasks": get_tasks_unified(), "status": "ok"}
    except Exception as exc:
        logger.error("tasks_patch failed: %s", exc)
        return JSONResponse(status_code=500, content={"error": str(exc)})


# ---------------------------------------------------------------------------
# PATCH /api/tasks/{task_id}/sessions
# ---------------------------------------------------------------------------

class SessionsPatchBody(BaseModel):
    sessions: list[dict]


@router.patch("/api/tasks/{task_id}/sessions")
async def tasks_patch_sessions(task_id: str, body: SessionsPatchBody):
    """Overwrite work_sessions for a task and recompute cumulative time_spent_hours."""
    try:
        state = read_task_state()
        entry = state.setdefault("tasks", {}).setdefault(task_id, {})
        entry["work_sessions"] = body.sessions
        entry["time_spent_hours"] = round(
            sum(s.get("hours", 0) for s in body.sessions), 2
        )
        write_task_state(state)
        return {"tasks": get_tasks_unified(), "status": "ok"}
    except Exception as exc:
        logger.error("tasks_patch_sessions failed: %s", exc)
        return JSONResponse(status_code=500, content={"error": str(exc)})


# ---------------------------------------------------------------------------
# Schedule approval
# ---------------------------------------------------------------------------

class ScheduleApproveBody(BaseModel):
    task_ids: list[str]


@router.post("/api/schedule/approve")
async def schedule_approve(body: ScheduleApproveBody):
    """Approve the suggested schedule.

    For each task ID in the request:
    - Increment times_scheduled by 1
    - Set scheduled_date to today

    Returns updated task list.
    """
    try:
        today_str = date.today().strftime("%Y-%m-%d")
        state = read_task_state()
        task_states = state.setdefault("tasks", {})

        for task_id in body.task_ids:
            entry = task_states.setdefault(task_id, {})
            entry["times_scheduled"] = entry.get("times_scheduled", 0) + 1
            entry["scheduled_date"] = today_str

        write_task_state(state)
        return {"status": "approved", "tasks_approved": len(body.task_ids), "tasks": get_tasks_unified()}
    except Exception as exc:
        logger.error("schedule_approve failed: %s", exc)
        return JSONResponse(status_code=500, content={"error": str(exc)})


# ---------------------------------------------------------------------------
# Daily log
# ---------------------------------------------------------------------------

class LogBody(BaseModel):
    content: str


@router.post("/api/log")
async def log_post(body: LogBody):
    try:
        append_to_daily_log(body.content)
        return {"status": "ok"}
    except ValueError as exc:
        return JSONResponse(status_code=400, content={"error": str(exc)})
    except Exception as exc:
        logger.error("log_post failed: %s", exc)
        return JSONResponse(status_code=500, content={"error": str(exc)})


# ---------------------------------------------------------------------------
# Context / briefing
# ---------------------------------------------------------------------------

@router.get("/api/briefing/status")
async def briefing_status():
    """Return whether a cached briefing exists for today (ready to serve instantly)."""
    today = date.today().strftime("%Y-%m-%d")
    cached = load_cached_briefing(today)
    return {
        "ready": cached is not None,
        "date": today,
        "generated_at": cached.get("generated_at") if cached else None,
    }


@router.get("/api/context/health")
async def context_health():
    try:
        return get_context_health()
    except Exception as exc:
        logger.error("context_health failed: %s", exc)
        return JSONResponse(status_code=500, content={"error": str(exc)})


@router.get("/api/briefing/morning")
async def morning_briefing():
    """Return cached briefing for today, or generate fresh if no cache exists."""
    try:
        today = date.today().strftime("%Y-%m-%d")
        cached = load_cached_briefing(today)
        if cached:
            return {
                "briefing": cached.get("briefing_text", ""),
                "schedule": cached.get("schedule", ""),
                "context_health": {
                    "token_estimate": (cached.get("context_tokens") or {}).get("token_estimate"),
                },
                "cached": True,
                "generated_at": cached.get("generated_at"),
            }

        # Cache miss — run full generation pipeline
        from services.anthropic_service import generate_morning_briefing, generate_schedule
        from services.voice_service import get_voice_logs_since_last_briefing
        context = build_morning_context()
        briefing = generate_morning_briefing(context)
        schedule = generate_schedule(
            tasks=context.get("tasks", "(none)"),
            calendar_today=context.get("calendar_today", "(none)"),
            morning_intake=context.get("morning_intake", ""),
            voice_notes=get_voice_logs_since_last_briefing(),
        )
        try:
            save_briefing_cache(today, {
                "date": today,
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "briefing_text": briefing,
                "schedule": schedule,
                "tasks_snapshot": context.get("tasks", "(none)"),
                "context_tokens": {"token_estimate": context.get("token_estimate")},
            })
        except Exception as save_err:
            logger.error("save_briefing_cache failed: %s", save_err)

        return {
            "briefing": briefing,
            "schedule": schedule,
            "context_health": {"token_estimate": context.get("token_estimate")},
            "cached": False,
            "generated_at": None,
        }
    except Exception as exc:
        logger.error("morning_briefing failed: %s", exc)
        return JSONResponse(status_code=500, content={"error": str(exc)})


# ---------------------------------------------------------------------------
# Projects
# ---------------------------------------------------------------------------

@router.post("/api/briefing/schedule/refresh")
async def refresh_schedule():
    """Regenerate today's schedule from current task state without regenerating the briefing."""
    try:
        from services.anthropic_service import generate_schedule
        from services.voice_service import get_voice_logs_since_last_briefing

        today = date.today().strftime("%Y-%m-%d")
        context = build_morning_context()
        voice_notes = get_voice_logs_since_last_briefing()
        schedule = generate_schedule(
            tasks=context.get("tasks", "(none)"),
            calendar_today=context.get("calendar_today", "(none)"),
            morning_intake=context.get("morning_intake", ""),
            voice_notes=voice_notes,
        )

        # Update the cached schedule without changing the briefing text
        cached = load_cached_briefing(today) or {}
        cached["schedule"] = schedule
        cached.setdefault("date", today)
        try:
            save_briefing_cache(today, cached)
        except Exception as save_err:
            logger.error("save_briefing_cache failed: %s", save_err)

        return {"schedule": schedule}
    except Exception as exc:
        logger.error("refresh_schedule failed: %s", exc)
        return JSONResponse(status_code=500, content={"error": str(exc)})


@router.get("/api/projects/list")
async def projects_list():
    try:
        return list_project_subdirs()
    except Exception as exc:
        logger.error("projects_list failed: %s", exc)
        return JSONResponse(status_code=500, content={"error": str(exc)})


@router.get("/api/projects/{project_name}/brief")
async def get_project_brief(project_name: str):
    from services.file_service import PROJECTS_DIR
    try:
        brief_path = PROJECTS_DIR / project_name / "_brief.md"
        if not brief_path.exists():
            return {"project": project_name, "exists": False, "content": None}
        content = brief_path.read_text(encoding="utf-8")
        return {"project": project_name, "exists": True, "content": content}
    except Exception as exc:
        logger.error("get_project_brief failed: %s", exc)
        return JSONResponse(status_code=500, content={"error": str(exc)})


# ---------------------------------------------------------------------------
# History
# ---------------------------------------------------------------------------

def _parse_md_table_approved(text: str) -> list[dict]:
    """Parse a markdown table with columns: Time | Task | Task ID."""
    rows = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("|") or re.match(r"^\|[\s\-:|]+\|", line):
            continue
        cols = [c.strip() for c in line.split("|") if c.strip()]
        if len(cols) >= 2:
            rows.append({"slot": cols[0], "task": cols[1], "task_id": cols[2] if len(cols) > 2 else ""})
    return rows


def _parse_md_table_confirmed(text: str) -> list[dict]:
    """Parse a markdown table with columns: Time | Task | Task ID | Hours | Start | End."""
    rows = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("|") or re.match(r"^\|[\s\-:|]+\|", line):
            continue
        cols = [c.strip() for c in line.split("|") if c.strip()]
        if len(cols) >= 2:
            rows.append({
                "slot":    cols[0],
                "task":    cols[1],
                "task_id": cols[2] if len(cols) > 2 else "",
                "hours":   float(cols[3]) if len(cols) > 3 and cols[3].replace(".", "").isdigit() else 0,
                "start":   cols[4] if len(cols) > 4 else "",
                "end":     cols[5] if len(cols) > 5 else "",
            })
    return rows


@router.get("/api/history/available-dates")
async def history_available_dates():
    """Return list of dates that have a daily log file."""
    try:
        return {"dates": list_daily_log_dates()}
    except Exception as exc:
        logger.error("history_available_dates failed: %s", exc)
        return JSONResponse(status_code=500, content={"error": str(exc)})


@router.get("/api/history/{date_str}")
async def history_get(date_str: str):
    """Return structured history data for a given date parsed from its daily log."""
    try:
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", date_str):
            return JSONResponse(status_code=400, content={"error": "Invalid date format"})

        content = read_daily_log(date_str)
        if not content:
            return {
                "date": date_str, "has_data": False,
                "briefing": None, "approved_schedule": None,
                "confirmed_schedule": None, "daily_log": None,
            }

        # Parse ## Schedule Archive section
        approved_schedule = None
        confirmed_schedule = None
        sched_m = re.search(r"## Schedule Archive\n(.*?)(?=\n## \d{2}:\d{2}|\Z)", content, re.DOTALL)
        if sched_m:
            sched_text = sched_m.group(1)
            app_m = re.search(r"### Approved Schedule[^\n]*\n([\s\S]*?)(?=\n### |\Z)", sched_text)
            if app_m:
                approved_schedule = _parse_md_table_approved(app_m.group(1))
            con_m = re.search(r"### Confirmed Schedule[^\n]*\n([\s\S]*?)(?=\n### |\Z)", sched_text)
            if con_m:
                confirmed_schedule = _parse_md_table_confirmed(con_m.group(1))

        # Parse ## Briefing Archive section
        briefing = None
        brief_m = re.search(r"## Briefing Archive\n(.*?)(?=\n## \d{2}:\d{2}|\Z)", content, re.DOTALL)
        if brief_m:
            briefing = brief_m.group(1).strip()
            if briefing.startswith("_Generated at:"):
                # strip the generated_at line
                briefing = "\n".join(briefing.splitlines()[1:]).strip()

        return {
            "date": date_str,
            "has_data": True,
            "briefing": briefing,
            "approved_schedule": approved_schedule,
            "confirmed_schedule": confirmed_schedule,
            "daily_log": content,
        }
    except Exception as exc:
        logger.error("history_get failed: %s", exc)
        return JSONResponse(status_code=500, content={"error": str(exc)})


# ---------------------------------------------------------------------------
# Skills
# ---------------------------------------------------------------------------

@router.get("/api/drive/status")
async def drive_status():
    """Returns Drive configuration status and file list."""
    from services import drive_service
    return {
        "read_configured": drive_service.is_read_configured(),
        "write_configured": drive_service.is_write_configured(),
        "read_folder_ids": config.drive_read_folder_ids,
        "write_folder_id": config.GOOGLE_DRIVE_WRITE_FOLDER_ID or "(not set)",
        "files": drive_service.list_drive_files() if drive_service.is_read_configured() else [],
    }


@router.get("/api/skills")
async def list_skills():
    """Lists all available skill files and confirms they are readable."""
    skills_dir = Path("context/skills")
    results = {}
    for skill_file in sorted(skills_dir.glob("*.md")):
        if skill_file.stem == "README":
            continue
        try:
            content = skill_file.read_text(encoding="utf-8")
            placeholders = re.findall(r"\{\{[A-Z_]+\}\}", content)
            results[skill_file.stem] = {
                "found": True,
                "size_chars": len(content),
                "placeholders": list(set(placeholders)),
            }
        except Exception as e:
            results[skill_file.stem] = {"found": False, "error": str(e)}
    return {"skills_dir": str(skills_dir.resolve()), "skills": results}
