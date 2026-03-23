import asyncio
import datetime
import json
import logging

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel

from context.context_builder import build_morning_context, build_morning_context_async
from services.anthropic_service import (
    generate_morning_briefing,
    generate_schedule,
    stream_morning_briefing_async,
    preprocess_briefing_context,
    chat as anthropic_chat,
    update_task_list,
    generate_project_brief,
    suggest_task_fields,
    generate_briefing_addendum,
)
from services.voice_service import get_voice_logs_since_last_briefing
from services.eod_service import (
    generate_daily_summary,
    extract_project_updates,
    suggest_task_updates,
    generate_weekly_summary,
    log_task_metrics,
    flush_in_progress_tasks,
    archive_schedule_to_log,
    archive_todays_briefing,
    clear_daily_state,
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
    log_scheduled_tasks,
    get_tasks_unified,
    get_tasks_with_due_dates,
)
from services.calendar_service import get_upcoming_events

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
# GET /api/briefing/stream  — SSE streaming generation
# ---------------------------------------------------------------------------

@router.get("/api/briefing/stream")
async def briefing_stream(force: bool = Query(default=False)):
    """
    Server-Sent Events endpoint that streams briefing generation progress.

    Events emitted:
      event: stage  — {"stage": str, "label": str}
      event: chunk  — {"text": str}   (one per Claude token)
      event: done   — {"schedule": str, "context_health": dict,
                        "generated_at": str, "cached": bool,
                        "briefing": str|None}  (briefing only for cache hits)
      event: error  — {"error": str}
    """
    async def _generate():
        today = datetime.date.today().strftime("%Y-%m-%d")

        def _sse(event: str, data: dict) -> str:
            return f"event: {event}\ndata: {json.dumps(data)}\n\n"

        try:
            # Check cache first (unless force-regenerate)
            if not force:
                cached = load_cached_briefing(today)
                if cached:
                    yield _sse("stage", {"stage": "loading_cache", "label": "Loading cached briefing…"})
                    yield _sse("done", {
                        "briefing": cached.get("briefing_text", ""),
                        "schedule": cached.get("schedule", ""),
                        "context_health": {
                            "token_estimate": (cached.get("context_tokens") or {}).get("token_estimate"),
                        },
                        "cached": True,
                        "generated_at": cached.get("generated_at"),
                    })
                    return

            # Stage 1 — parallel context assembly
            yield _sse("stage", {"stage": "assembling_context", "label": "Assembling context…"})
            context = await build_morning_context_async()

            # Stage 2 — preprocessing (Drive inbox, voice-to-tasks)
            # Done here so the SSE event keeps the connection alive during this step.
            yield _sse("stage", {"stage": "preprocessing", "label": "Processing voice notes…"})
            await preprocess_briefing_context(context)

            # Stage 3 — stream Claude briefing
            yield _sse("stage", {"stage": "generating_briefing", "label": "Generating briefing…"})
            briefing_text = ""
            async for chunk in stream_morning_briefing_async(context):
                briefing_text += chunk
                yield _sse("chunk", {"text": chunk})

            # Stage 3 — generate schedule (blocking, run in thread)
            yield _sse("stage", {"stage": "generating_schedule", "label": "Generating schedule…"})
            from services.voice_service import get_voice_logs_since_last_briefing
            voice_notes = await asyncio.to_thread(get_voice_logs_since_last_briefing)
            schedule = await asyncio.to_thread(
                generate_schedule,
                context.get("tasks", "(none)"),
                context.get("calendar_today", "(none)"),
                context.get("morning_intake", ""),
                voice_notes,
            )

            # Persist cache
            generated_at = datetime.datetime.now(datetime.timezone.utc).isoformat()
            try:
                save_briefing_cache(today, {
                    "date": today,
                    "generated_at": generated_at,
                    "briefing_text": briefing_text,
                    "schedule": schedule,
                    "tasks_snapshot": context.get("tasks", "(none)"),
                    "context_tokens": {"token_estimate": context.get("token_estimate")},
                })
            except Exception as save_err:
                logger.error("save_briefing_cache failed: %s", save_err)

            yield _sse("done", {
                "schedule": schedule,
                "context_health": {"token_estimate": context.get("token_estimate")},
                "cached": False,
                "generated_at": generated_at,
            })

        except Exception as exc:
            logger.error("briefing_stream failed: %s", exc)
            yield _sse("error", {"error": str(exc)})

    return StreamingResponse(
        _generate(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


# ---------------------------------------------------------------------------
# POST /api/briefing/followup
# ---------------------------------------------------------------------------

class FollowupRequest(BaseModel):
    briefing: str
    user_response: str


@router.post("/api/briefing/followup")
async def briefing_followup(req: FollowupRequest):
    """Generate a short addendum from a researcher follow-up response."""
    try:
        addendum = generate_briefing_addendum(req.briefing, req.user_response)
        return {"addendum": addendum}
    except Exception as exc:
        logger.error("briefing_followup failed: %s", exc)
        return JSONResponse(status_code=500, content={"error": str(exc)})


# ---------------------------------------------------------------------------
# POST /api/chat
# ---------------------------------------------------------------------------

class ChatBody(BaseModel):
    messages: list[dict]
    system_context_override: str | None = None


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
        today_str = datetime.date.today().strftime("%Y-%m-%d")

        # Step 1 — Gather EOD context data
        all_tasks = get_tasks_unified()
        worked_tasks = [t for t in all_tasks if (t.get("time_spent_hours") or 0) > 0]
        upcoming_events: list[dict] = []
        try:
            upcoming_events = get_upcoming_events(days=7)
        except Exception as e:
            logger.warning("get_upcoming_events failed (non-fatal): %s", e)
        upcoming_tasks: list[dict] = []
        try:
            upcoming_tasks = get_tasks_with_due_dates()
        except Exception as e:
            logger.warning("get_tasks_with_due_dates failed (non-fatal): %s", e)

        # Step 1 — Generate and persist daily log entry
        log_entry = generate_daily_summary(
            chat_history,
            worked_tasks=worked_tasks,
            upcoming_events=upcoming_events,
            upcoming_tasks=upcoming_tasks,
        )
        append_to_daily_log(log_entry)

        # Step 2 — Update projects_status.md
        current_status = read_memory_file("projects_status.md")
        project_updates = extract_project_updates(chat_history, current_status or "(empty)")
        write_memory_file("projects_status.md", project_updates)

        # Step 3 — Update master_tasks.md
        current_tasks = read_master_tasks() or "(empty)"
        task_updates = suggest_task_updates(chat_history, current_tasks)
        write_master_tasks(task_updates)

        # Step 3b — Snapshot today's scheduled tasks to history
        try:
            log_scheduled_tasks(today_str)
        except Exception as hist_err:
            logger.warning("log_scheduled_tasks failed (non-fatal): %s", hist_err)

        # Step 4 — Log task metrics snapshot to daily log
        metrics_logged = 0
        try:
            metrics_logged = log_task_metrics(today_str)
        except Exception as e:
            logger.warning("log_task_metrics failed (non-fatal): %s", e)

        # Step 5 — Flush any tasks still in_progress at EOD (creates real session entries)
        eod_now = datetime.datetime.now(datetime.timezone.utc)
        try:
            flush_in_progress_tasks(eod_time=eod_now)
        except Exception as e:
            logger.warning("flush_in_progress_tasks failed (non-fatal): %s", e)

        # Step 5b — Archive schedule to daily log (approved + confirmed tables)
        schedule_archived = 0
        try:
            schedule_archived = archive_schedule_to_log(today_str)
        except Exception as e:
            logger.warning("archive_schedule_to_log failed (non-fatal): %s", e)

        # Step 6 — Archive today's briefing into the daily log
        briefing_archived = False
        try:
            briefing_archived = archive_todays_briefing(today_str)
        except Exception as e:
            logger.warning("archive_todays_briefing failed (non-fatal): %s", e)

        # Step 7 — Clear scheduled_date, in_progress_since, and briefing cache
        try:
            clear_daily_state(today_str)
        except Exception as e:
            logger.warning("clear_daily_state failed (non-fatal): %s", e)

        return {
            "log_entry": log_entry,
            "project_updates": project_updates,
            "task_updates": task_updates,
            "metrics_logged": metrics_logged,
            "schedule_archived": schedule_archived,
            "briefing_archived": briefing_archived,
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
