# Voice Note Summary Fix — Design Spec
_Date: 2026-03-20_

## Problem

`context/skills/voice_note.md` instructs Claude to include a `**Raw transcript:**` field in its output. This causes the `summary` stored in voice notes and weekly logs to contain a verbatim copy of the Whisper transcript — the same text already stored in the separate `## Transcript` section via `save_voice_note(transcript=transcript, ...)`. The summary is therefore not a clean, readable summary.

## Goal

The `## Summary` section of saved voice notes (and weekly log entries) should contain only structured, polished insight — not a copy of the raw transcript.

## Scope

Single file change: `context/skills/voice_note.md`.

No changes to:
- `voice_service.py`
- `routers/voice.py`
- `file_service.py`
- Any saved note files (existing notes are unaffected)

## Design

Remove the `**Raw transcript:**` output field from the skill template.

### Before (6 fields)

```
**Project:** [Most relevant project name, or "general" if none]
**Main message:** [1-2 sentences — the core point of this note]
**Action items:** [Bullet list of concrete next actions — or "(none)"]
**Follow-up questions:** [Questions raised that need answers — or "(none)"]
**Key decisions/insights:** [Any decisions made or insights worth preserving — or "(none)"]
**Raw transcript:** [Full verbatim transcript, unedited]
```

### After (5 fields)

```
**Project:** [Most relevant project name, or "general" if none]
**Main message:** [1-2 sentences — the core point of this note]
**Action items:** [Bullet list of concrete next actions — or "(none)"]
**Follow-up questions:** [Questions raised that need answers — or "(none)"]
**Key decisions/insights:** [Any decisions made or insights worth preserving — or "(none)"]
```

The raw transcript is preserved verbatim in the `## Transcript` section of each saved note, written directly from the Whisper output before Claude is called.

## Data flow (unchanged)

1. Whisper transcribes audio → `transcript` string
2. `process_voice_note(transcript)` → Claude processes via `voice_note.md` → returns `{"summary": <5 fields>, "project_tag": <str>}`
3. `save_voice_note(transcript=transcript, summary=result["summary"])` → writes both sections to file
4. `_append_to_week_log("note", transcript, result["summary"])` → writes both sections to weekly log

## Success criteria

- New voice notes have a clean `## Summary` section with no embedded transcript
- The `## Transcript` section continues to hold verbatim Whisper text
- No existing saved notes are modified
