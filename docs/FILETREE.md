# File Tree
_Generated: 2026-03-21_
_Regenerate this file after any session that adds, removes, or renames files._

## Tree

```
ResearchDesk/
├── main.py
├── config.py
├── requirements.txt
├── CLAUDE.md
├── NOTES.md
├── README.md
├── SETUP_PROMPT.md
├── .claude/
│   └── commands/
│       ├── startup.md
│       ├── workon.md
│       └── wrapup.md
├── context/
│   ├── __init__.py
│   ├── context_builder.py
│   ├── skills/
│   │   ├── README.md
│   │   ├── briefing_followup.md
│   │   ├── chat.md
│   │   ├── daily_summary.md
│   │   ├── morning_briefing.md
│   │   ├── project_brief.md
│   │   ├── project_updates.md
│   │   ├── schedule.md
│   │   ├── update_tasks.md
│   │   ├── voice_afternoon.md
│   │   ├── voice_evening.md
│   │   ├── voice_morning.md
│   │   ├── voice_note.md
│   │   ├── voice_to_tasks.md
│   │   └── weekly_summary.md
│   └── templates/
│       └── .gitkeep
├── docs/
│   ├── CODEBASE.md
│   ├── FILETREE.md
│   └── superpowers/
│       ├── plans/
│       │   ├── 2026-03-20-conversational-briefings.md
│       │   ├── 2026-03-20-long-recording-chunking.md
│       │   ├── 2026-03-20-task-completeness.md
│       │   ├── 2026-03-20-voice-log-context-filtering.md
│       │   └── 2026-03-20-voice-note-summary-fix.md
│       └── specs/
│           ├── 2026-03-20-conversational-briefings-design.md
│           ├── 2026-03-20-long-recording-chunking-design.md
│           ├── 2026-03-20-task-completeness-design.md
│           ├── 2026-03-20-voice-log-context-filtering-design.md
│           └── 2026-03-20-voice-note-summary-fix-design.md
├── frontend/
│   ├── app.js
│   ├── index.html
│   ├── styles.css
│   ├── voice.html
│   └── voice_mobile.html
├── memory/
│   ├── long_term.md
│   ├── morning_intake.md
│   ├── projects_status.md
│   ├── voice_upload_token.json
│   ├── briefings/
│   │   ├── 2026-03-20.json
│   │   └── 2026-03-21.json
│   ├── daily_logs/
│   │   ├── 2026-03-19.md
│   │   └── 2026-03-20.md
│   └── voice_logs/
│       ├── 2026-W11.md
│       └── notes/
│           ├── 2026-03-19_1608_general.md
│           ├── 2026-03-19_1720_general.md
│           ├── 2026-03-19_1954_covert-consciousness-project.md
│           ├── 2026-03-19_1954_general.md
│           └── 2026-03-20_0950_researchdesk.md
├── plans/
│   ├── _index.md
│   ├── _prompts.md
│   └── _template.md
├── projects/
│   ├── README.md
│   └── CovertConsciousness/
│       ├── _brief.md
│       └── 20220202_Project-description_Final.docx
├── routers/
│   ├── __init__.py
│   ├── auth.py
│   ├── briefing.py
│   ├── chat.py
│   └── voice.py
├── scripts/
│   ├── first_time_setup.py
│   └── start.bat
├── services/
│   ├── __init__.py
│   ├── anthropic_service.py
│   ├── calendar_service.py
│   ├── drive_service.py
│   ├── eod_service.py
│   ├── file_service.py
│   ├── gmail_service.py
│   ├── google_auth.py
│   ├── voice_drive_service.py
│   └── voice_service.py
├── source/
│   ├── README.md
│   ├── 01_claude_code_prompts.md
│   ├── 02_build_timeline.md
│   ├── 03_file_structure.md
│   ├── 04_context_management.md
│   ├── 05_session5_addendum.md
│   ├── chat.md
│   ├── daily_summary.md
│   ├── morning_briefing.md
│   ├── project_updates.md
│   ├── schedule.md
│   ├── update_tasks.md
│   └── weekly_summary.md
├── tasks/
│   ├── master_tasks.md
│   └── task_state.json
└── tests/
    ├── test_schedule_voice_context.py
    ├── test_voice_chunking.py
    ├── test_voice_log_filtering.py
    └── test_voice_note_skill.py
```

## File Count Summary

| Type | Count |
|------|-------|
| Python files (.py) | 24 |
| Markdown files (.md) | 62 |
| HTML / CSS / JS | 5 |
| Other | 12 |
| **Total** | **103** |

## Recently Changed

Based on git log (last 10 commits, all 2026-03-20):

| File | Change |
|------|--------|
| `frontend/app.js` | Conversational briefings: follow-up panel |
| `frontend/index.html` | Briefing UI updates |
| `frontend/styles.css` | Briefing UI styles |
| `routers/briefing.py` | POST /api/briefing/followup endpoint |
| `routers/chat.py` | Chat router updates |
| `routers/voice.py` | Voice router updates |
| `services/anthropic_service.py` | generate_briefing_addendum extracted |
| `context/skills/briefing_followup.md` | New skill: briefing follow-up |
| `context/skills/morning_briefing.md` | Context-dependent follow-up question |
| `context/skills/schedule.md` | Voice context + scheduling rules |
