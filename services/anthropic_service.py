import asyncio
import json
import logging
import re
from datetime import date, datetime
from pathlib import Path
from typing import AsyncIterator

import anthropic

from config import config

SKILLS_DIR = Path(__file__).parent.parent / "context" / "skills"

logger = logging.getLogger(__name__)

_MODEL = "claude-sonnet-4-20250514"


def _client() -> anthropic.Anthropic:
    return anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)


def _async_client() -> anthropic.AsyncAnthropic:
    return anthropic.AsyncAnthropic(api_key=config.ANTHROPIC_API_KEY)


def load_skill(skill_name: str, substitutions: dict) -> str:
    """
    Load a skill prompt template from context/skills/<skill_name>.md
    and substitute all {{VARIABLE}} placeholders with provided values.

    Args:
        skill_name: filename without extension, e.g. "morning_briefing"
        substitutions: dict mapping variable names to string values

    Returns:
        Rendered system prompt string, ready to pass to Anthropic API.

    Raises:
        FileNotFoundError if the skill file does not exist.
    """
    skill_path = SKILLS_DIR / f"{skill_name}.md"
    if not skill_path.exists():
        raise FileNotFoundError(
            f"Skill file not found: {skill_path}. "
            f"Expected skills directory at: {SKILLS_DIR}"
        )

    template = skill_path.read_text(encoding="utf-8")

    # Strip comment header lines (lines starting with "# " before first non-comment content)
    # These are metadata for humans, not instructions for Claude
    lines = template.split("\n")
    content_start = 0
    for i, line in enumerate(lines):
        if line.startswith("# ") or line.strip() == "":
            content_start = i + 1
        else:
            break
    template = "\n".join(lines[content_start:]).strip()

    # Substitute all {{VARIABLE}} placeholders
    for key, value in substitutions.items():
        placeholder = f"{{{{{key}}}}}"
        template = template.replace(placeholder, value if value else "(none)")

    # Warn about any unsubstituted placeholders
    remaining = re.findall(r"\{\{[A-Z_]+\}\}", template)
    if remaining:
        print(f"[WARN] Unsubstituted placeholders in skill '{skill_name}': {remaining}")

    return template


def generate_morning_briefing(context: dict) -> str:
    # Process any voice recordings uploaded to Drive inbox
    try:
        from services.voice_drive_service import process_inbox
        processed = process_inbox()
        if processed:
            print(f"[INFO] Processed {len(processed)} voice session(s) from Drive inbox")
            # Reload morning intake into context if it was updated
            intake_path = Path(config.LOCAL_MEMORY_DIR) / "morning_intake.md"
            if intake_path.exists():
                today_str = date.today().strftime("%Y-%m-%d")
                content = intake_path.read_text(encoding="utf-8")
                if today_str in content:
                    context["morning_intake"] = content
    except Exception as e:
        print(f"[WARN] Drive voice inbox processing skipped: {e}")
        # Never block briefing generation

    # Extract action items from voice logs since last briefing and add to task list
    try:
        from services.voice_service import extract_tasks_from_voice_logs
        from services.file_service import append_voice_tasks_to_master
        new_tasks = extract_tasks_from_voice_logs()
        if new_tasks:
            count = append_voice_tasks_to_master(new_tasks)
            if count > 0:
                print(f"[INFO] Added {count} task(s) from voice logs to master_tasks.md")
                # Reload tasks into context after update
                from services.file_service import read_master_tasks
                context["tasks"] = read_master_tasks()
    except Exception as e:
        print(f"[WARN] Voice-to-tasks extraction skipped: {e}")
        # Never block briefing generation on this

    system_prompt = load_skill("morning_briefing", {
        "CURRENT_DATE":       date.today().strftime("%A %d %B %Y"),
        "CURRENT_TIME":       datetime.now().strftime("%H:%M"),
        "RESEARCHER_PROFILE": context.get("long_term", ""),
        "PROJECTS_STATUS":    context.get("projects_status", ""),
        "PROJECT_FILES":      context.get("project_files", ""),
        "TASK_LIST":          context.get("tasks", ""),
        "RECENT_LOGS":        context.get("recent_logs", ""),
        "CALENDAR_TODAY":     context.get("calendar_today", ""),
        "CALENDAR_TOMORROW":  context.get("calendar_tomorrow", ""),
        "FLAGGED_EMAILS":     context.get("emails", ""),
        "DRIVE_FILES":        context.get("drive_files", ""),
        "MORNING_INTAKE":     context.get("morning_intake", "(no morning check-in today)"),
        "VOICE_LOGS":         context.get("voice_logs", ""),
        "UPCOMING_EVENTS":    context.get("upcoming_events", "(none)"),
        "DUE_DATE_TASKS":     context.get("due_date_tasks", "(none)"),
    })
    try:
        response = _client().messages.create(
            model=_MODEL,
            max_tokens=2000,
            system=system_prompt,
            messages=[{"role": "user", "content": "Good morning. Please give me today's briefing."}],
        )
        return response.content[0].text
    except Exception as exc:
        logger.error("generate_morning_briefing failed: %s", exc)
        return f"Error generating briefing: {exc}"


async def preprocess_briefing_context(context: dict) -> None:
    """Run Drive inbox + voice-to-tasks preprocessing, updating *context* in place.

    Called explicitly before streaming so the SSE stream can send a stage event
    while this runs (prevents silent-connection timeout).
    """
    # Process Drive voice inbox (blocking — run in thread)
    try:
        from services.voice_drive_service import process_inbox
        processed = await asyncio.to_thread(process_inbox)
        if processed:
            logger.info("Processed %d voice session(s) from Drive inbox", len(processed))
            intake_path = Path(config.LOCAL_MEMORY_DIR) / "morning_intake.md"
            if intake_path.exists():
                today_str = date.today().strftime("%Y-%m-%d")
                content = intake_path.read_text(encoding="utf-8")
                if today_str in content:
                    context["morning_intake"] = content
    except Exception as e:
        logger.warning("Drive voice inbox processing skipped: %s", e)

    # Extract tasks from voice logs (blocking — run in thread)
    try:
        from services.voice_service import extract_tasks_from_voice_logs
        from services.file_service import append_voice_tasks_to_master, read_master_tasks
        new_tasks = await asyncio.to_thread(extract_tasks_from_voice_logs)
        if new_tasks:
            count = await asyncio.to_thread(append_voice_tasks_to_master, new_tasks)
            if count > 0:
                logger.info("Added %d task(s) from voice logs to master_tasks.md", count)
                context["tasks"] = await asyncio.to_thread(read_master_tasks)
    except Exception as e:
        logger.warning("Voice-to-tasks extraction skipped: %s", e)


async def stream_morning_briefing_async(context: dict) -> AsyncIterator[str]:
    """Async generator: streams Claude's morning briefing token by token.

    Assumes preprocess_briefing_context() has already been called.
    Yields plain text chunks as they arrive from the API.
    """
    system_prompt = load_skill("morning_briefing", {
        "CURRENT_DATE":       date.today().strftime("%A %d %B %Y"),
        "CURRENT_TIME":       datetime.now().strftime("%H:%M"),
        "RESEARCHER_PROFILE": context.get("long_term", ""),
        "PROJECTS_STATUS":    context.get("projects_status", ""),
        "PROJECT_FILES":      context.get("project_files", ""),
        "TASK_LIST":          context.get("tasks", ""),
        "RECENT_LOGS":        context.get("recent_logs", ""),
        "CALENDAR_TODAY":     context.get("calendar_today", ""),
        "CALENDAR_TOMORROW":  context.get("calendar_tomorrow", ""),
        "FLAGGED_EMAILS":     context.get("emails", ""),
        "DRIVE_FILES":        context.get("drive_files", ""),
        "MORNING_INTAKE":     context.get("morning_intake", "(no morning check-in today)"),
        "VOICE_LOGS":         context.get("voice_logs", ""),
        "UPCOMING_EVENTS":    context.get("upcoming_events", "(none)"),
        "DUE_DATE_TASKS":     context.get("due_date_tasks", "(none)"),
    })

    try:
        async with _async_client().messages.stream(
            model=_MODEL,
            max_tokens=2000,
            system=system_prompt,
            messages=[{"role": "user", "content": "Good morning. Please give me today's briefing."}],
        ) as stream:
            async for text in stream.text_stream:
                yield text
    except Exception as exc:
        logger.error("stream_morning_briefing_async failed: %s", exc)
        yield f"\n\n_Error generating briefing: {exc}_"


def chat(messages: list[dict], context: dict, _system_override: str | None = None) -> str:
    if _system_override:
        system_prompt = _system_override
    else:
        system_prompt = load_skill("chat", {
            "CURRENT_DATE":       date.today().strftime("%A %d %B %Y"),
            "CURRENT_TIME":       datetime.now().strftime("%H:%M"),
            "RESEARCHER_PROFILE": context.get("long_term", ""),
            "PROJECTS_STATUS":    context.get("projects_status", ""),
            "PROJECT_FILES":      context.get("project_files", ""),
            "TASK_LIST":          context.get("tasks", ""),
            "RECENT_LOGS":        context.get("recent_logs", ""),
            "CALENDAR_TODAY":     context.get("calendar_today", ""),
            "FLAGGED_EMAILS":     context.get("emails", ""),
            "DRIVE_FILES":        context.get("drive_files", ""),
            "MORNING_INTAKE":     context.get("morning_intake", "(no morning check-in today)"),
            "VOICE_LOGS":         context.get("voice_logs", ""),
        })
    try:
        response = _client().messages.create(
            model=_MODEL,
            max_tokens=1500,
            system=system_prompt,
            messages=messages,
        )
        return response.content[0].text
    except Exception as exc:
        logger.error("chat failed: %s", exc)
        return f"Error generating response: {exc}"


def generate_briefing_addendum(briefing: str, user_response: str) -> str:
    """Generate a short follow-up addendum from a researcher's response to the briefing."""
    system_prompt = load_skill("briefing_followup", {
        "CURRENT_DATE":  date.today().strftime("%A %d %B %Y"),
        "BRIEFING":      briefing,
        "USER_RESPONSE": user_response,
    })
    try:
        response = _client().messages.create(
            model=_MODEL,
            max_tokens=400,
            system=system_prompt,
            messages=[{"role": "user", "content": "Please produce the addendum."}],
        )
        return response.content[0].text.strip()
    except Exception as exc:
        logger.error("generate_briefing_addendum failed: %s", exc)
        return f"Error generating addendum: {exc}"


def generate_schedule(
    tasks: str,
    calendar_today: str,
    morning_intake: str = "",
    voice_notes: str = "",
) -> dict:
    """Generate today's fixed-template schedule.

    Returns a dict with a "slots" list of 5 task assignments:
        {"slots": [{"slot": 1, "time": "10:00–11:00", "task_id": "...", "rationale": "..."}, ...]}

    On parse failure, returns {"slots": [], "raw": "<raw text>", "error": "<msg>"}.
    """
    system_prompt = load_skill("schedule", {
        "CURRENT_DATE":   date.today().strftime("%A %d %B %Y"),
        "TASK_LIST":      tasks,
        "CALENDAR_TODAY": calendar_today,
        "MORNING_INTAKE": morning_intake,
        "VOICE_NOTES":    voice_notes,
    })
    try:
        response = _client().messages.create(
            model=_MODEL,
            max_tokens=600,
            system=system_prompt,
            messages=[{"role": "user", "content": "Generate today's schedule."}],
        )
        raw = response.content[0].text.strip()

        # Strip markdown fences if Claude wraps the JSON
        cleaned = raw
        if cleaned.startswith("```"):
            cleaned = re.sub(r"^```[a-z]*\n?", "", cleaned)
            cleaned = re.sub(r"\n?```$", "", cleaned.rstrip())

        slots = json.loads(cleaned)
        if not isinstance(slots, list):
            raise ValueError(f"Expected JSON array, got: {type(slots)}")

        return {"slots": slots}

    except (json.JSONDecodeError, ValueError) as parse_exc:
        logger.warning("generate_schedule: JSON parse failed: %s", parse_exc)
        # Return raw text so frontend can fall back gracefully
        raw_text = ""
        try:
            raw_text = response.content[0].text  # type: ignore[possibly-undefined]
        except Exception:
            pass
        return {"slots": [], "raw": raw_text, "error": str(parse_exc)}
    except Exception as exc:
        logger.error("generate_schedule failed: %s", exc)
        return {"slots": [], "error": str(exc)}


def generate_project_brief(project_name: str, source_content: str) -> str:
    system_prompt = load_skill("project_brief", {
        "CURRENT_DATE":   date.today().strftime("%A %d %B %Y"),
        "PROJECT_NAME":   project_name,
        "SOURCE_CONTENT": source_content,
    })
    try:
        response = _client().messages.create(
            model=_MODEL,
            max_tokens=800,
            system=system_prompt,
            messages=[{"role": "user", "content": "Generate the project brief."}],
        )
        return response.content[0].text
    except Exception as exc:
        logger.error("generate_project_brief failed: %s", exc)
        return f"Error generating brief: {exc}"


def update_task_list(current_tasks: str, instruction: str) -> str:
    system_prompt = load_skill("update_tasks", {
        "CURRENT_DATE": date.today().strftime("%A %d %B %Y"),
        "TASK_LIST":    current_tasks,
        "INSTRUCTION":  instruction,
    })
    try:
        response = _client().messages.create(
            model=_MODEL,
            max_tokens=1500,
            system=system_prompt,
            messages=[{"role": "user", "content": "Please apply the instruction to the task list."}],
        )
        return response.content[0].text
    except Exception as exc:
        logger.error("update_task_list failed: %s", exc)
        return f"Error updating tasks: {exc}"


def suggest_task_fields(
    title: str,
    existing: dict,
    projects: list[str],
    today: str,
) -> dict:
    """
    Suggest missing fields (project, dueDate, estimate) for a task.

    Args:
        title:    Task title text.
        existing: Dict with keys 'project', 'dueDate', 'estimate' — None for missing ones.
        projects: List of known project names the researcher uses.
        today:    Today's date as YYYY-MM-DD string.

    Returns:
        Dict with keys 'project', 'dueDate', 'estimate'.
        Missing fields get a suggested string value; already-filled fields get None.

    Raises:
        ValueError: If Claude returns unparseable JSON.
    """
    missing = [k for k, v in existing.items() if v is None]
    if not missing:
        return {"project": None, "dueDate": None, "estimate": None}

    projects_list = ", ".join(projects) if projects else "(none)"

    prompt = f"""You are helping fill in missing metadata for a research task.

Task title: "{title}"
Today's date: {today}
Known projects: {projects_list}

Already provided: {", ".join(f"{k}={v!r}" for k, v in existing.items() if v is not None) or "nothing"}
Missing fields to suggest: {", ".join(missing)}

Return ONLY a raw JSON object (no markdown fences, no explanation) with these exact keys:
- "project": string matching one of the known projects, or null if already provided
- "dueDate": string in YYYY-MM-DD format (pick a realistic near-future date), or null if already provided
- "estimate": string like "2h" or "90min" (any positive integer hours or minutes), or null if already provided

For already-provided fields, return null. For missing fields, return your best suggestion."""

    response = _client().messages.create(
        model=_MODEL,
        max_tokens=200,
        messages=[{"role": "user", "content": prompt}],
    )
    raw = response.content[0].text.strip()
    # Strip markdown fences if Claude ignores the instruction
    if raw.startswith("```"):
        raw = re.sub(r"^```[a-z]*\n?", "", raw)
        raw = re.sub(r"\n?```$", "", raw)
    try:
        return json.loads(raw)
    except (ValueError, json.JSONDecodeError) as exc:
        raise ValueError(f"suggest_task_fields: unparseable response: {raw!r}") from exc
