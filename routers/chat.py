import datetime
import logging

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from context.context_builder import build_morning_context
from services.anthropic_service import (
    generate_morning_briefing,
    generate_schedule,
    chat as anthropic_chat,
    update_task_list,
    generate_project_brief,
    suggest_task_fields,
)
from services.voice_service import get_voice_logs_since_last_briefing
from services.eod_service import (
    generate_daily_summary,
    extract_project_updates,
    suggest_task_updates,
    generate_weekly_summary,
)
from services.file_service import (
    read_master_tasks,
    write_master_tasks,
    read_memory_file,
    write_memory_file,
    append_to_daily_log,
    read_daily_log_list,
    read_project_source_files,
    write_project_brief,
    load_cached_briefing,
    save_briefing_cache,
)

logger = logging.getLogger(__name__)
router = APIRouter(tags=["chat"])


# ---------------------------------------------------------------------------
# POST /api/briefing/generate
# ---------------------------------------------------------------------------

def _run_briefing_pipeline() -> dict:
    """Run the full briefing generation pipeline and save to cache. Returns response dict."""
    today = datetime.date.today().strftime("%Y-%m-%d")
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
            "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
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


@router.post("/api/briefing/generate")
async def briefing_generate():
    try:
        return _run_briefing_pipeline()
    except Exception as exc:
        logger.error("briefing_generate failed: %s", exc)
        return JSONResponse(status_code=500, content={"error": str(exc)})


@router.post("/api/briefing/regenerate")
async def briefing_regenerate():
    """Bypass cache, run full generation, overwrite today's cache file."""
    try:
        return _run_briefing_pipeline()
    except Exception as exc:
        logger.error("briefing_regenerate failed: %s", exc)
        return JSONResponse(status_code=500, content={"error": str(exc)})


# ---------------------------------------------------------------------------
# POST /api/chat
# ---------------------------------------------------------------------------

class ChatBody(BaseModel):
    messages: list[dict]
    system_context_override: str | None = None


class FollowupRequest(BaseModel):
    briefing: str
    user_response: str


@router.post("/api/briefing/followup")
async def briefing_followup(req: FollowupRequest):
    """Generate a short addendum from a researcher follow-up response."""
    try:
        from services.anthropic_service import load_skill, _client, _MODEL
        system_prompt = load_skill("briefing_followup", {
            "CURRENT_DATE":  datetime.date.today().strftime("%A %d %B %Y"),
            "BRIEFING":      req.briefing,
            "USER_RESPONSE": req.user_response,
        })
        response = _client().messages.create(
            model=_MODEL,
            max_tokens=400,
            system=system_prompt,
            messages=[{"role": "user", "content": "Please produce the addendum."}],
        )
        return {"addendum": response.content[0].text.strip()}
    except Exception as exc:
        logger.error("briefing_followup failed: %s", exc)
        return JSONResponse(status_code=500, content={"error": str(exc)})


@router.post("/api/chat")
async def chat_endpoint(body: ChatBody):
    try:
        if body.system_context_override:
            response_text = anthropic_chat(
                messages=body.messages,
                context={},
                _system_override=body.system_context_override,
            )
        else:
            context = build_morning_context()
            response_text = anthropic_chat(
                messages=body.messages,
                context=context,
            )
        return {"response": response_text, "role": "assistant"}
    except Exception as exc:
        logger.error("chat_endpoint failed: %s", exc)
        return JSONResponse(status_code=500, content={"error": str(exc)})


# ---------------------------------------------------------------------------
# POST /api/tasks/update
# ---------------------------------------------------------------------------

class TaskUpdateBody(BaseModel):
    instruction: str


@router.post("/api/tasks/update")
async def tasks_update(body: TaskUpdateBody):
    try:
        current_tasks = read_master_tasks()
        new_tasks = update_task_list(
            current_tasks=current_tasks or "(empty)",
            instruction=body.instruction,
        )
        write_master_tasks(new_tasks)
        return {"new_tasks": new_tasks, "instruction_applied": body.instruction}
    except Exception as exc:
        logger.error("tasks_update failed: %s", exc)
        return JSONResponse(status_code=500, content={"error": str(exc)})


# ---------------------------------------------------------------------------
# POST /api/eod/summarize
# ---------------------------------------------------------------------------

class EodSummarizeBody(BaseModel):
    messages: list[dict]


@router.post("/api/eod/summarize")
async def eod_summarize(body: EodSummarizeBody):
    try:
        chat_history = body.messages

        # 1. Generate and persist daily log entry
        log_entry = generate_daily_summary(chat_history)
        append_to_daily_log(log_entry)

        # 2. Update projects_status.md
        current_status = read_memory_file("projects_status.md")
        project_updates = extract_project_updates(chat_history, current_status or "(empty)")
        write_memory_file("projects_status.md", project_updates)

        # 3. Update master_tasks.md
        current_tasks = read_master_tasks() or "(empty)"
        task_updates = suggest_task_updates(chat_history, current_tasks)
        write_master_tasks(task_updates)

        return {
            "log_entry": log_entry,
            "project_updates": project_updates,
            "task_updates": task_updates,
        }
    except Exception as exc:
        logger.error("eod_summarize failed: %s", exc)
        return JSONResponse(status_code=500, content={"error": str(exc)})


# ---------------------------------------------------------------------------
# POST /api/projects/{project_name}/generate-brief
# ---------------------------------------------------------------------------

@router.post("/api/projects/{project_name}/generate-brief")
async def project_generate_brief(project_name: str):
    try:
        source_content, sources_read, sources_skipped = read_project_source_files(project_name)
        if not source_content.strip():
            return JSONResponse(
                status_code=400,
                content={"error": f"No readable source files found in project '{project_name}'."},
            )
        brief = generate_project_brief(project_name, source_content)
        write_project_brief(project_name, brief)
        return {
            "project": project_name,
            "brief": brief,
            "sources_read": sources_read,
            "sources_skipped": sources_skipped,
        }
    except ValueError as exc:
        return JSONResponse(status_code=400, content={"error": str(exc)})
    except Exception as exc:
        logger.error("project_generate_brief failed: %s", exc)
        return JSONResponse(status_code=500, content={"error": str(exc)})


# ---------------------------------------------------------------------------
# POST /api/tasks/reconcile
# ---------------------------------------------------------------------------

@router.post("/api/tasks/reconcile")
async def reconcile_tasks(body: dict):
    """
    Asks Claude to compare the schedule and task list, then adds any
    scheduled tasks that are missing from master_tasks.md.
    Body: {"schedule_text": "..."}
    """
    try:
        from anthropic import Anthropic
        from config import config as _config

        schedule_text = body.get("schedule_text", "")
        current_tasks = read_master_tasks()

        if not schedule_text:
            return {"message": "No schedule text provided", "changes": 0}

        client = Anthropic(api_key=_config.ANTHROPIC_API_KEY)

        system_prompt = f"""You are a task list manager. Compare a time-blocked schedule
against a task list and add any tasks from the schedule that are missing from the list.

Today is {datetime.date.today().strftime("%A %d %B %Y")}.

## Today's schedule
{schedule_text}

## Current task list
{current_tasks or "(empty)"}

Your job:
1. Identify work blocks in the schedule that do not have a matching task in the task list
   (ignore: Morning start, Lunch, Break, Physical break, End-of-day wrap, Email+admin,
   Meeting prep blocks, and any fixed calendar events)
2. For each missing task, add it to the THIS WEEK section of the task list
   with a ~60min estimate and a note: _(scheduled today)_
3. Return the complete updated task list in full

If no tasks are missing, return the task list unchanged.
Return raw markdown only. No preamble. No code fences."""

        response = client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=1000,
            system=system_prompt,
            messages=[{"role": "user", "content": "Please reconcile the schedule and task list."}],
        )

        updated_tasks = response.content[0].text.strip()

        if updated_tasks != current_tasks:
            write_master_tasks(updated_tasks)
            return {"message": "Task list updated", "changes": 1, "new_tasks": updated_tasks}
        else:
            return {"message": "No changes needed", "changes": 0}

    except Exception as e:
        logger.error("reconcile_tasks failed: %s", e)
        raise HTTPException(status_code=500, detail=str(e))


# ---------------------------------------------------------------------------
# POST /api/tasks/suggest-fields
# ---------------------------------------------------------------------------

class SuggestFieldsBody(BaseModel):
    title: str
    project: str | None = None
    dueDate: str | None = None
    estimate: str | None = None
    projects: list[str] = []


@router.post("/api/tasks/suggest-fields")
async def tasks_suggest_fields(body: SuggestFieldsBody):
    try:
        existing = {
            "project":  body.project,
            "dueDate":  body.dueDate,
            "estimate": body.estimate,
        }
        result = suggest_task_fields(
            title=body.title,
            existing=existing,
            projects=body.projects,
            today=datetime.date.today().strftime("%Y-%m-%d"),
        )
        return result
    except ValueError as exc:
        logger.error("tasks_suggest_fields failed: %s", exc)
        return JSONResponse(status_code=500, content={"error": str(exc)})
    except Exception as exc:
        logger.error("tasks_suggest_fields failed: %s", exc)
        return JSONResponse(status_code=500, content={"error": str(exc)})


# ---------------------------------------------------------------------------
# GET /api/eod/weekly
# ---------------------------------------------------------------------------

@router.get("/api/eod/weekly")
async def eod_weekly():
    try:
        if datetime.date.today().weekday() != 4:
            return {"message": "Weekly summary available on Fridays"}
        log_files = read_daily_log_list(days=7)
        summary = generate_weekly_summary(log_files)
        return {"summary": summary}
    except Exception as exc:
        logger.error("eod_weekly failed: %s", exc)
        return JSONResponse(status_code=500, content={"error": str(exc)})
