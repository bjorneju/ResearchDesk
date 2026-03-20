# Voice Note Summary Fix — Design Spec
_Date: 2026-03-20_

## Problem

`context/skills/voice_note.md` has two distinct sections involving the transcript:

- **Line 9** — `## Raw transcript` — an *input* section heading that wraps `{{TRANSCRIPT}}` so Claude receives the text to summarise. This is correct and must stay.
- **Line 21** — `**Raw transcript:** [Full verbatim transcript, unedited]` — an *output* field that instructs Claude to re-emit the full verbatim transcript inside the summary. This is the problem.

Because the output field echoes the transcript back, the `summary` stored in voice notes and weekly logs duplicates the verbatim text that is already written to the separate `## Transcript` section via `save_voice_note(transcript=transcript, ...)`. The summary is therefore not a clean, readable summary.

**Secondary impact:** `extract_tasks_from_voice_logs()` feeds the weekly log (`memory/voice_logs/YYYY-Www.md`) to the `voice_to_tasks` skill. Each note entry in that log currently contains the transcript twice (once under `### Transcript`, once embedded in `### Summary`). This bloats the context window and risks skewing task extraction by over-weighting duplicated text.

**Token budget impact:** The skill runs with `max_tokens=800`. Including the full transcript in the output risks truncation on any non-trivial note. Removing the output field makes the 800-token budget realistic.

## Goal

The `## Summary` section of saved voice notes and weekly log entries should contain only structured, polished insight — not a copy of the raw transcript.

## Scope

Single file change: `context/skills/voice_note.md` — remove the `**Raw transcript:**` *output* field (line 21). The `## Raw transcript` *input* heading (line 9) is unchanged.

No changes to:
- `voice_service.py`
- `routers/voice.py`
- `file_service.py`
- Any saved note files (see below)

## Design

### Change

Remove the `**Raw transcript:**` output field from the skill template.

**Before (6 output fields):**
```
**Project:** [Most relevant project name, or "general" if none]
**Main message:** [1-2 sentences — the core point of this note]
**Action items:** [Bullet list of concrete next actions — or "(none)"]
**Follow-up questions:** [Questions raised that need answers — or "(none)"]
**Key decisions/insights:** [Any decisions made or insights worth preserving — or "(none)"]
**Raw transcript:** [Full verbatim transcript, unedited]
```

**After (5 output fields):**
```
**Project:** [Most relevant project name, or "general" if none]
**Main message:** [1-2 sentences — the core point of this note]
**Action items:** [Bullet list of concrete next actions — or "(none)"]
**Follow-up questions:** [Questions raised that need answers — or "(none)"]
**Key decisions/insights:** [Any decisions made or insights worth preserving — or "(none)"]
```

### Existing saved notes

Existing notes (e.g. `memory/voice_logs/notes/2026-03-19_1608_general.md`) already contain the duplicated transcript in their `## Summary` sections. These are **not migrated**. Rationale: saved notes are treated as immutable records of what was captured at the time; parsing and rewriting semi-structured markdown across an arbitrary number of files is fragile and the volume is small enough to accept the inconsistency. Future notes will be clean.

## Data flow (unchanged)

1. Whisper transcribes audio → `transcript` string
2. `process_voice_note(transcript)` → Claude processes via `voice_note.md` → returns `{"summary": <5 fields>, "project_tag": <str>}`
3. `save_voice_note(transcript=transcript, summary=result["summary"])` → writes `## Transcript` (verbatim) and `## Summary` (clean) to note file
4. `_append_to_week_log("note", transcript, result["summary"])` → writes `### Transcript` and `### Summary` to weekly log

## Success criteria

- New voice notes have a `## Summary` section containing only the 5 structured fields with no embedded transcript text
- The `## Transcript` section of new notes continues to hold the verbatim Whisper text unchanged
- The weekly log entries for new notes show the transcript once (under `### Transcript`) not twice
- Claude output stays well within the 800-token budget for typical notes
- Manual verification: inspect the first 2–3 notes saved after deployment to confirm the summary is clean

## Risks

Claude's instruction-following is not validated against the new template until notes are actually saved in production. If model drift causes it to re-include a raw transcript field anyway, the system has no stripping layer. Mitigation: manually inspect the first few notes after deployment.
