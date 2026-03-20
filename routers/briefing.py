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
    try:
        return read_master_tasks()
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
