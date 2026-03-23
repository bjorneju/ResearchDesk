# ResearchDesk Skill Files

Each `.md` file in this directory defines one AI skill used by `services/anthropic_service.py`.

## What is a skill file?

A skill file is a system prompt template. When a skill is called, `anthropic_service.py`
reads the corresponding file, substitutes any `{{VARIABLE}}` placeholders with live data,
and passes the result as the `system` parameter to the Anthropic API.

This means you can modify any skill's behavior — tone, output format, focus areas —
by editing the `.md` file directly. No Python required.

## Placeholder convention

All placeholders use double curly braces: `{{VARIABLE_NAME}}`

| Placeholder | What it contains |
|---|---|
| `{{RESEARCHER_PROFILE}}` | Contents of memory/long_term.md |
| `{{PROJECTS_STATUS}}` | Contents of memory/projects_status.md |
| `{{PROJECT_FILES}}` | Contents of projects/ folder (summaries) |
| `{{TASK_LIST}}` | Contents of tasks/master_tasks.md |
| `{{RECENT_LOGS}}` | Last 3 daily logs, concatenated |
| `{{CALENDAR_TODAY}}` | Today's calendar events (formatted list) |
| `{{CALENDAR_TOMORROW}}` | Tomorrow's calendar events |
| `{{FLAGGED_EMAILS}}` | Starred/important emails summary |
| `{{CHAT_HISTORY}}` | Full conversation history (formatted) |
| `{{CURRENT_DATE}}` | Today's date, e.g. "Wednesday 15 January 2025" |
| `{{CURRENT_TIME}}` | Current time, e.g. "08:47" |
| `{{INSTRUCTION}}` | User's natural language instruction (for task updates) |

## Skill files

| File | Called by | When |
|---|---|---|
| `morning_briefing.md` | `generate_morning_briefing()` | Every morning on [Generate Briefing] |
| `schedule.md` | `generate_schedule()` | Every morning, separate call after briefing |
| `chat.md` | `chat()` | Every chat message sent |
| `update_tasks.md` | `update_task_list()` | When task changes are requested |
| `daily_summary.md` | `generate_daily_summary()` | When [End Day] is clicked |
| `project_updates.md` | `extract_project_updates()` | When [End Day] is clicked |
| `weekly_summary.md` | `generate_weekly_summary()` | Automatically on Fridays |

## How anthropic_service.py loads a skill

```python
def load_skill(skill_name: str, substitutions: dict) -> str:
    skill_path = Path("context/skills") / f"{skill_name}.md"
    template = skill_path.read_text(encoding="utf-8")
    for key, value in substitutions.items():
        template = template.replace(f"{{{{{key}}}}}", value or "(none)")
    return template
```

## Editing tips

- Keep each skill focused. If you find yourself adding "also do X" to a skill that
  was originally about Y, consider whether X deserves its own skill.
- Output format instructions matter. If the briefing isn't structured the way you want,
  edit the "Output format" section of morning_briefing.md — be very explicit.
- When in doubt, be more prescriptive. Claude follows detailed format instructions well.
- Test changes by clicking [Generate Briefing] or sending a chat message. Changes take
  effect immediately — no restart required.
