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
