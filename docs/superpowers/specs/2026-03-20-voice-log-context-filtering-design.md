# Voice Log Context Filtering — Design Spec
_Date: 2026-03-20_

## Problem

`get_recent_voice_logs(days=3)` in `voice_service.py` reads entire weekly log files and returns all content verbatim — both `### Transcript` (raw Whisper text) and `### Summary` (structured Claude output) for every entry. This combined content is injected into the `voice_logs` context layer in `build_morning_context()` with a 600-token budget.

A typical 2-minute check-in transcript is 200–400 tokens; its structured summary is 50–80 tokens. With several entries across 3 days, the `voice_logs` layer routinely exceeds its 600-token budget and bloats the system prompt with verbatim speech that Claude does not need — the structured summaries carry all the actionable content.

## Goal

When voice logs are loaded into context (briefing and chat), include only the `### Summary` sections. Raw transcripts are retained in the log files on disk for personal record-keeping; they are simply not injected into the AI context.

## Scope

Two files modified:

- **`services/voice_service.py`** — add `summary_only` parameter to `get_recent_voice_logs()`
- **`context/context_builder.py`** — pass `summary_only=True` at both call sites

No changes to:
- Weekly log files on disk (`memory/voice_logs/YYYY-Www.md`) — full content preserved
- `get_voice_logs_since_last_briefing()` — used by `extract_tasks_from_voice_logs()` for task extraction, which benefits from the full transcript to find action items
- `routers/`, `voice_drive_service.py`, note files in `memory/voice_logs/notes/`

## Design

### `services/voice_service.py` — `get_recent_voice_logs()`

Add `summary_only: bool = False` parameter. When `True`, strip all `### Transcript` blocks from the combined file content before returning.

**Stripping logic:**

```python
import re

if summary_only:
    combined_text = re.sub(
        r'### Transcript\n.*?(?=### Summary\n)',
        '',
        combined_text,
        flags=re.DOTALL,
    )
```

**Why this regex is correct for the happy path:** `_append_to_week_log()` always writes `### Transcript\n{transcript}\n\n### Summary\n{summary}` in that exact order, so `### Summary\n` always follows `### Transcript\n` in every entry. The non-greedy `.*?` stops at the first `### Summary\n`, stripping exactly one transcript block per match.

**Fallback for corrupted entries:** If a `### Transcript` block has no following `### Summary\n` (e.g. a partial write), the lookahead will not match and that block is left in the output unchanged. This is the safe fallback — better to show too much than silently corrupt a summary.

**Default `summary_only=False`** preserves backwards-compatible behaviour for all callers. Verified callers of `get_recent_voice_logs()`:
- `context_builder.py` — `build_morning_context()` and `get_context_health()` — **will both be updated** to pass `summary_only=True`
- `routers/voice.py` — `GET /api/voice/logs/recent` — **left unchanged**; full content is appropriate for user-facing log review

### `context/context_builder.py` — two call sites

Both `build_morning_context()` and `get_context_health()` call `get_recent_voice_logs(days=3)`. Both update to:

```python
voice_logs = get_recent_voice_logs(days=3, summary_only=True)
```

No other changes to `context_builder.py`.

## Data flow

```
_append_to_week_log()
  → YYYY-Www.md: [## ENTRY — date]\n### Transcript\n[verbatim]\n\n### Summary\n[structured]\n\n---

get_recent_voice_logs(days=3, summary_only=True)
  → reads YYYY-Www.md
  → strips ### Transcript blocks
  → returns summaries-only string

build_morning_context()
  → context["voice_logs"] = summaries-only string
  → injected into system prompt under "## Recent voice logs"
```

## Token impact

| Scenario | Before | After |
|---|---|---|
| 3 days, 1 check-in/day | ~900 tokens | ~150–240 tokens |
| 3 days, 2 entries/day | ~1800 tokens | ~300–480 tokens |

The 600-token budget becomes achievable for typical usage.

## Success criteria

- `get_recent_voice_logs(days=3, summary_only=True)` returns content containing no `### Transcript` heading lines
- `get_recent_voice_logs(days=3)` (default) returns full content unchanged (both `### Transcript` and `### Summary` sections present)
- `get_recent_voice_logs(days=3, summary_only=True)` still contains entry-level headers (`## NOTE — ...`, `## MORNING — ...`, etc.), `### Summary` headings, and summary body text
- Token count for `voice_logs` in `get_context_health()` reflects the filtered content
- Weekly log files on disk are unmodified after any call
- `extract_tasks_from_voice_logs()` behaviour is unchanged (uses `get_voice_logs_since_last_briefing()`, not this function)
