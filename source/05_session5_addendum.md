# Session 5 Addendum — Skill File Loading

Paste this AFTER the main Session 5 prompt. It replaces the hardcoded system prompt
instructions with file-based loading.

---

## Addendum: Load skill prompts from context/skills/ directory

IMPORTANT: The system prompts for each skill function must NOT be hardcoded strings
in anthropic_service.py. Instead, implement a loader that reads them from the
context/skills/ directory. This allows skill prompts to be edited without touching Python.

### Implement this loader function in anthropic_service.py:

```python
from pathlib import Path
import re

SKILLS_DIR = Path("context/skills")

def load_skill(skill_name: str, substitutions: dict) -> str:
    """
    Load a skill prompt template and substitute {{VARIABLE}} placeholders.
    
    Args:
        skill_name: filename without extension, e.g. "morning_briefing"
        substitutions: dict of variable names to values, e.g. {"CURRENT_DATE": "Monday..."}
    
    Returns:
        The rendered system prompt string.
    
    Raises:
        FileNotFoundError if the skill file doesn't exist.
    """
    skill_path = SKILLS_DIR / f"{skill_name}.md"
    if not skill_path.exists():
        raise FileNotFoundError(f"Skill file not found: {skill_path}")
    
    template = skill_path.read_text(encoding="utf-8")
    
    # Substitute all {{VARIABLE}} placeholders
    for key, value in substitutions.items():
        placeholder = f"{{{{{key}}}}}"
        template = template.replace(placeholder, value if value else "(none)")
    
    # Warn about any unsubstituted placeholders (don't fail — just log)
    remaining = re.findall(r"\{\{[A-Z_]+\}\}", template)
    if remaining:
        print(f"[WARN] Unsubstituted placeholders in {skill_name}: {remaining}")
    
    return template
```

### Update each skill function to use load_skill():

```python
from datetime import date, datetime

def generate_morning_briefing(context: dict) -> str:
    system_prompt = load_skill("morning_briefing", {
        "CURRENT_DATE": date.today().strftime("%A %d %B %Y"),
        "CURRENT_TIME": datetime.now().strftime("%H:%M"),
        "RESEARCHER_PROFILE":  context.get("long_term", ""),
        "PROJECTS_STATUS":     context.get("projects_status", ""),
        "TASK_LIST":           context.get("tasks", ""),
        "RECENT_LOGS":         context.get("recent_logs", ""),
        "CALENDAR_TODAY":      context.get("calendar_today", ""),
        "CALENDAR_TOMORROW":   context.get("calendar_tomorrow", ""),
        "FLAGGED_EMAILS":      context.get("emails", ""),
    })
    response = client.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=2000,
        system=system_prompt,
        messages=[{"role": "user", "content": "Good morning. Please give me today's briefing."}]
    )
    return response.content[0].text


def generate_schedule(tasks: str, calendar_today: str) -> str:
    system_prompt = load_skill("schedule", {
        "CURRENT_DATE":    date.today().strftime("%A %d %B %Y"),
        "TASK_LIST":       tasks,
        "CALENDAR_TODAY":  calendar_today,
    })
    response = client.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=800,
        system=system_prompt,
        messages=[{"role": "user", "content": "Please generate today's schedule."}]
    )
    return response.content[0].text


def chat(messages: list[dict], context: dict) -> str:
    system_prompt = load_skill("chat", {
        "CURRENT_DATE":      date.today().strftime("%A %d %B %Y"),
        "CURRENT_TIME":      datetime.now().strftime("%H:%M"),
        "RESEARCHER_PROFILE": context.get("long_term", ""),
        "PROJECTS_STATUS":   context.get("projects_status", ""),
        "TASK_LIST":         context.get("tasks", ""),
        "RECENT_LOGS":       context.get("recent_logs", ""),
        "CALENDAR_TODAY":    context.get("calendar_today", ""),
        "FLAGGED_EMAILS":    context.get("emails", ""),
    })
    response = client.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=1500,
        system=system_prompt,
        messages=messages
    )
    return response.content[0].text


def update_task_list(current_tasks: str, instruction: str) -> str:
    system_prompt = load_skill("update_tasks", {
        "CURRENT_DATE": date.today().strftime("%A %d %B %Y"),
        "TASK_LIST":    current_tasks,
        "INSTRUCTION":  instruction,
    })
    response = client.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=800,
        system=system_prompt,
        messages=[{"role": "user", "content": "Please apply the instruction and return the updated task list."}]
    )
    return response.content[0].text


def generate_daily_summary(chat_history: list[dict]) -> str:
    # Format chat history as readable text for the skill
    formatted = "\n".join(
        f"[{msg['role'].upper()}]: {msg['content']}" for msg in chat_history
    )
    system_prompt = load_skill("daily_summary", {
        "CURRENT_DATE": date.today().strftime("%A %d %B %Y"),
        "CHAT_HISTORY": formatted,
    })
    response = client.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=400,
        system=system_prompt,
        messages=[{"role": "user", "content": "Please write today's log entry."}]
    )
    return response.content[0].text


def extract_project_updates(chat_history: list[dict], current_projects_status: str) -> str:
    formatted = "\n".join(
        f"[{msg['role'].upper()}]: {msg['content']}" for msg in chat_history
    )
    system_prompt = load_skill("project_updates", {
        "CURRENT_DATE":    date.today().strftime("%A %d %B %Y"),
        "PROJECTS_STATUS": current_projects_status,
        "CHAT_HISTORY":    formatted,
    })
    response = client.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=1500,
        system=system_prompt,
        messages=[{"role": "user", "content": "Please return the updated projects_status.md."}]
    )
    return response.content[0].text


def generate_weekly_summary(recent_logs: str) -> str:
    """Only call this on Fridays: datetime.date.today().weekday() == 4"""
    system_prompt = load_skill("weekly_summary", {
        "CURRENT_DATE": date.today().strftime("%A %d %B %Y"),
        "RECENT_LOGS":  recent_logs,
    })
    response = client.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=1000,
        system=system_prompt,
        messages=[{"role": "user", "content": "Please write this week's summary."}]
    )
    return response.content[0].text
```

### Add a reload endpoint (optional but useful)

```python
# In routers/briefing.py or a new routers/admin.py
@router.post("/api/skills/reload")
async def reload_skills():
    """
    No-op endpoint — skill files are read fresh on every call already.
    This endpoint exists to confirm the skill directory is accessible.
    """
    skills = list(Path("context/skills").glob("*.md"))
    return {"skills_found": [s.stem for s in skills if s.stem != "README"]}
```

### Note on the skill files themselves

The skill .md files in context/skills/ have comment header lines (lines starting with #).
These are stripped by the load_skill() function because # in a system prompt template
can confuse some models into treating them as markdown headings rather than comments.

Add this to load_skill() after reading the file:

```python
# Strip comment header lines (lines starting with "# " that precede the first blank line)
lines = template.split("\n")
content_start = 0
for i, line in enumerate(lines):
    if line.startswith("# ") or line.strip() == "":
        content_start = i + 1
    else:
        break
template = "\n".join(lines[content_start:]).strip()
```
