from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from services.calendar_service import get_todays_events, get_tomorrows_events
from services.file_service import (
    list_project_files,
    read_master_tasks,
    write_master_tasks,
    append_to_daily_log,
)

router = APIRouter(tags=["briefing"])


# ---------------------------------------------------------------------------
# Calendar
# ---------------------------------------------------------------------------

@router.get("/api/calendar/today")
async def calendar_today():
    return get_todays_events()


@router.get("/api/calendar/tomorrow")
async def calendar_tomorrow():
    return get_tomorrows_events()


# ---------------------------------------------------------------------------
# Files
# ---------------------------------------------------------------------------

@router.get("/api/files/list")
async def files_list():
    return list_project_files()


# ---------------------------------------------------------------------------
# Tasks
# ---------------------------------------------------------------------------

@router.get("/api/tasks")
async def tasks_get():
    return read_master_tasks()


class TasksBody(BaseModel):
    content: str


@router.post("/api/tasks")
async def tasks_post(body: TasksBody):
    write_master_tasks(body.content)
    return {"status": "ok"}


# ---------------------------------------------------------------------------
# Daily log
# ---------------------------------------------------------------------------

class LogBody(BaseModel):
    content: str


@router.post("/api/log")
async def log_post(body: LogBody):
    try:
        append_to_daily_log(body.content)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"status": "ok"}
