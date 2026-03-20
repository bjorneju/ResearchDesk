# Voice Log Context Filtering Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Strip raw `### Transcript` blocks from voice logs before injecting them into the AI context, reducing token usage while keeping full content on disk.

**Architecture:** Extract the stripping logic into a pure helper `_strip_transcripts(text)` in `voice_service.py` (easy to unit-test with no file I/O), add a `summary_only` parameter to `get_recent_voice_logs()` that calls it, then update the two call sites in `context_builder.py`.

**Tech Stack:** Python, `re` (stdlib), pytest

---

## Files

| File | Change |
|---|---|
| `services/voice_service.py` | Add `_strip_transcripts()` helper + `summary_only` param to `get_recent_voice_logs()` |
| `context/context_builder.py` | Update two call sites to pass `summary_only=True` |
| `tests/test_voice_log_filtering.py` | New test file: unit tests for `_strip_transcripts()` and `get_recent_voice_logs()` default behaviour |

---

### Task 1: Write failing tests for the stripping helper

**Files:**
- Create: `tests/test_voice_log_filtering.py`

The stripping logic is the only non-trivial code in this feature. Test it as a pure function with string fixtures — no file system, no mocking.

The function to test is `_strip_transcripts(text: str) -> str` — it doesn't exist yet, so all tests will fail with `ImportError`.

- [ ] **Step 1: Create the test file**

```python
# tests/test_voice_log_filtering.py
"""
Unit tests for voice log transcript stripping.

Tests _strip_transcripts() directly — a pure function with no file I/O.
Also tests that get_recent_voice_logs() signature accepts summary_only kwarg.
"""
import pytest
from services.voice_service import _strip_transcripts, get_recent_voice_logs

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

SINGLE_NOTE = """\


## NOTE — 2026-03-20 10:00

### Transcript
Quick test. Need to follow up with Silje next week.

### Summary
**Project:** CovertConsciousness
**Main message:** Follow up with Silje next week.
**Action items:**
- Follow up with Silje
**Follow-up questions:** (none)
**Key decisions/insights:** (none)

---"""

MULTI_ENTRY = """\


## MORNING — 2026-03-20 09:00

### Transcript
Q: How are you feeling?
A: Good, ready to work.

### Summary
**Energy:** Good
**Priorities:** Work on the protocol draft.

---


## NOTE — 2026-03-20 14:00

### Transcript
Remembered I need to book travel for the conference.

### Summary
**Project:** general
**Main message:** Book conference travel.
**Action items:**
- Book travel
**Follow-up questions:** (none)
**Key decisions/insights:** (none)

---"""

# ---------------------------------------------------------------------------
# Tests for _strip_transcripts()
# ---------------------------------------------------------------------------

def test_strip_removes_transcript_heading():
    result = _strip_transcripts(SINGLE_NOTE)
    assert "### Transcript" not in result


def test_strip_removes_transcript_body():
    result = _strip_transcripts(SINGLE_NOTE)
    assert "Quick test. Need to follow up with Silje next week." not in result


def test_strip_preserves_summary_heading():
    result = _strip_transcripts(SINGLE_NOTE)
    assert "### Summary" in result


def test_strip_preserves_summary_body():
    result = _strip_transcripts(SINGLE_NOTE)
    assert "**Main message:** Follow up with Silje next week." in result


def test_strip_preserves_entry_header():
    result = _strip_transcripts(SINGLE_NOTE)
    assert "## NOTE — 2026-03-20 10:00" in result


def test_strip_handles_multiple_entries():
    result = _strip_transcripts(MULTI_ENTRY)
    assert "### Transcript" not in result
    assert "Q: How are you feeling?" not in result
    assert "Remembered I need to book travel" not in result
    assert "### Summary" in result
    assert "**Energy:** Good" in result
    assert "Book conference travel." in result


def test_strip_empty_string():
    assert _strip_transcripts("") == ""


def test_strip_no_transcripts_unchanged():
    text = "## NOTE — 2026-03-20\n\n### Summary\nSome summary.\n\n---"
    assert _strip_transcripts(text) == text


# ---------------------------------------------------------------------------
# Smoke test: get_recent_voice_logs accepts summary_only kwarg
# ---------------------------------------------------------------------------

def test_get_recent_voice_logs_accepts_summary_only_false():
    # Should not raise TypeError — just needs to accept the kwarg
    # (May return "(no recent voice logs)" in test environment, that's fine)
    result = get_recent_voice_logs(days=0, summary_only=False)
    assert isinstance(result, str)


def test_get_recent_voice_logs_accepts_summary_only_true():
    result = get_recent_voice_logs(days=0, summary_only=True)
    assert isinstance(result, str)
```

- [ ] **Step 2: Run tests — expect ImportError (function doesn't exist yet)**

```bash
cd /home/bjorn/projects/ResearchDesk
python -m pytest tests/test_voice_log_filtering.py -v
```

Expected: All tests **FAIL** with `ImportError: cannot import name '_strip_transcripts'`

- [ ] **Step 3: Commit the tests**

```bash
git add tests/test_voice_log_filtering.py
git commit -m "test: add failing tests for voice log transcript stripping"
```

---

### Task 2: Implement `_strip_transcripts()` and `summary_only` param

**Files:**
- Modify: `services/voice_service.py` — add helper before `get_recent_voice_logs()`, update signature

- [ ] **Step 1: Add `_strip_transcripts()` helper and update `get_recent_voice_logs()`**

In `services/voice_service.py`, add `import re` at the top of the file (if not already present), then insert this function immediately before `get_recent_voice_logs()`:

```python
def _strip_transcripts(text: str) -> str:
    """
    Remove all ### Transcript blocks from a voice log string.
    Strips from '### Transcript\n' up to (but not including) '### Summary\n'.
    If a Transcript block has no following Summary (corrupted entry), it is
    left unchanged.
    """
    return re.sub(
        r'### Transcript\n.*?(?=### Summary\n)',
        '',
        text,
        flags=re.DOTALL,
    )
```

Then update `get_recent_voice_logs()` signature and body:

```python
def get_recent_voice_logs(days: int = 3, summary_only: bool = False) -> str:
    """
    Returns combined voice log content for the last N days.
    Reads from weekly log files, filters to relevant date range.
    Used for injecting into morning briefing context.

    Args:
        days: Number of days of logs to include.
        summary_only: If True, strip raw transcript blocks before returning.
                      Summaries and entry headers are preserved.
    """
    _ensure_voice_dirs()
    from datetime import timedelta

    # Get unique week files we need to check
    week_files = set()
    for i in range(days + 1):
        d = date.today() - timedelta(days=i)
        week_str = d.strftime("%Y-W%W")
        week_files.add(Path(config.VOICE_LOGS_DIR) / f"{week_str}.md")

    combined = []
    for wf in sorted(week_files):
        if wf.exists():
            combined.append(wf.read_text(encoding="utf-8"))

    result = "\n\n".join(combined) if combined else "(no recent voice logs)"

    if summary_only:
        result = _strip_transcripts(result)

    return result
```

- [ ] **Step 2: Add `import re` if missing**

Check the top of `services/voice_service.py`. If `import re` is not present, add it with the other stdlib imports.

- [ ] **Step 3: Run the tests — all must pass**

```bash
python -m pytest tests/test_voice_log_filtering.py -v
```

Expected:
```
PASSED  tests/test_voice_log_filtering.py::test_strip_removes_transcript_heading
PASSED  tests/test_voice_log_filtering.py::test_strip_removes_transcript_body
PASSED  tests/test_voice_log_filtering.py::test_strip_preserves_summary_heading
PASSED  tests/test_voice_log_filtering.py::test_strip_preserves_summary_body
PASSED  tests/test_voice_log_filtering.py::test_strip_preserves_entry_header
PASSED  tests/test_voice_log_filtering.py::test_strip_handles_multiple_entries
PASSED  tests/test_voice_log_filtering.py::test_strip_empty_string
PASSED  tests/test_voice_log_filtering.py::test_strip_no_transcripts_unchanged
PASSED  tests/test_voice_log_filtering.py::test_get_recent_voice_logs_accepts_summary_only_false
PASSED  tests/test_voice_log_filtering.py::test_get_recent_voice_logs_accepts_summary_only_true
```

- [ ] **Step 4: Run the full test suite to check for regressions**

```bash
python -m pytest tests/ -v
```

Expected: All 14 tests pass (10 new + 4 from `test_voice_note_skill.py`).

- [ ] **Step 5: Commit**

```bash
git add services/voice_service.py
git commit -m "feat: add summary_only param to get_recent_voice_logs

Extracts _strip_transcripts() helper using regex to remove ### Transcript
blocks before context injection. Reduces voice_logs token usage by 60-80%
on typical days while keeping full content on disk."
```

---

### Task 3: Update context_builder.py call sites

**Files:**
- Modify: `context/context_builder.py` — two call sites

Both `build_morning_context()` (line 77) and `get_context_health()` (line 170) call `get_recent_voice_logs(days=3)`. Both must pass `summary_only=True`.

- [ ] **Step 1: Update `build_morning_context()`**

Find this line in `build_morning_context()`:
```python
    voice_logs = get_recent_voice_logs(days=3)
```

Change to:
```python
    voice_logs = get_recent_voice_logs(days=3, summary_only=True)
```

- [ ] **Step 2: Update `get_context_health()`**

Find this line in `get_context_health()`:
```python
    voice_logs = get_recent_voice_logs(days=3)
```

Change to:
```python
    voice_logs = get_recent_voice_logs(days=3, summary_only=True)
```

- [ ] **Step 3: Run all tests**

```bash
python -m pytest tests/ -v
```

Expected: All 14 tests pass.

- [ ] **Step 4: Commit**

```bash
git add context/context_builder.py
git commit -m "feat: use summary_only voice logs in context builder

Both build_morning_context() and get_context_health() now inject
summaries-only voice log content, keeping the voice_logs context
layer within its 600-token budget."
```
