# Voice Note Summary Fix Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Remove the redundant `**Raw transcript:**` output field from the voice note skill so that Claude's summary is clean structured insight, not a copy of the raw transcript.

**Architecture:** Single-line deletion in `context/skills/voice_note.md`. The Whisper verbatim transcript is already stored separately by `save_voice_note()` and `_append_to_week_log()` — no code changes needed. A lightweight test script verifies the skill file is in the correct state before and after.

**Tech Stack:** Python (test script), markdown (skill template)

---

### Task 1: Write and run a failing test

**Files:**
- Create: `tests/test_voice_note_skill.py`

The test asserts that the skill output section does NOT contain `**Raw transcript:**`, and that the input section heading `## Raw transcript` is still present (Claude still needs the transcript to summarise).

- [ ] **Step 1: Create the tests directory and test file**

```bash
mkdir -p tests
```

```python
# tests/test_voice_note_skill.py
"""
Smoke test: verify voice_note.md skill template structure.

- The output section must NOT instruct Claude to re-emit the raw transcript.
- The input section heading (## Raw transcript) must still be present so
  Claude receives the transcript to summarise.
"""
from pathlib import Path

SKILL_PATH = Path(__file__).parent.parent / "context" / "skills" / "voice_note.md"


def test_skill_file_exists():
    assert SKILL_PATH.exists(), f"Skill file not found: {SKILL_PATH}"


def test_output_does_not_contain_raw_transcript_field():
    content = SKILL_PATH.read_text(encoding="utf-8")
    assert "**Raw transcript:**" not in content, (
        "The output field '**Raw transcript:**' should be removed from the skill. "
        "The raw transcript is already stored separately by save_voice_note()."
    )


def test_input_heading_still_present():
    content = SKILL_PATH.read_text(encoding="utf-8")
    assert "## Raw transcript" in content, (
        "The input section heading '## Raw transcript' must stay — "
        "Claude needs the transcript as input to summarise."
    )


def test_output_fields_present():
    """The five expected output fields should all be present."""
    content = SKILL_PATH.read_text(encoding="utf-8")
    expected_fields = [
        "**Project:**",
        "**Main message:**",
        "**Action items:**",
        "**Follow-up questions:**",
        "**Key decisions/insights:**",
    ]
    for field in expected_fields:
        assert field in content, f"Expected output field missing: {field}"
```

- [ ] **Step 2: Run the test — expect it to FAIL on `test_output_does_not_contain_raw_transcript_field`**

```bash
cd /home/bjorn/projects/ResearchDesk
python -m pytest tests/test_voice_note_skill.py -v
```

Expected output:
```
PASSED  tests/test_voice_note_skill.py::test_skill_file_exists
FAILED  tests/test_voice_note_skill.py::test_output_does_not_contain_raw_transcript_field
PASSED  tests/test_voice_note_skill.py::test_input_heading_still_present
PASSED  tests/test_voice_note_skill.py::test_output_fields_present
```

If all four pass, the skill was already fixed. If the file is not found, check the path.

- [ ] **Step 3: Commit the test**

```bash
git add tests/test_voice_note_skill.py
git commit -m "test: assert voice_note skill has no raw transcript output field"
```

---

### Task 2: Fix the skill template

**Files:**
- Modify: `context/skills/voice_note.md:21`

- [ ] **Step 1: Remove the `**Raw transcript:**` output field**

Open `context/skills/voice_note.md`. The output block currently looks like this:

```markdown
**Project:** [Most relevant project name, or "general" if none]
**Main message:** [1-2 sentences — the core point of this note]
**Action items:** [Bullet list of concrete next actions — or "(none)"]
**Follow-up questions:** [Questions raised that need answers — or "(none)"]
**Key decisions/insights:** [Any decisions made or insights worth preserving — or "(none)"]
**Raw transcript:** [Full verbatim transcript, unedited]
```

Delete the last line so it becomes:

```markdown
**Project:** [Most relevant project name, or "general" if none]
**Main message:** [1-2 sentences — the core point of this note]
**Action items:** [Bullet list of concrete next actions — or "(none)"]
**Follow-up questions:** [Questions raised that need answers — or "(none)"]
**Key decisions/insights:** [Any decisions made or insights worth preserving — or "(none)"]
```

- [ ] **Step 2: Run the tests — all four must PASS**

```bash
python -m pytest tests/test_voice_note_skill.py -v
```

Expected output:
```
PASSED  tests/test_voice_note_skill.py::test_skill_file_exists
PASSED  tests/test_voice_note_skill.py::test_output_does_not_contain_raw_transcript_field
PASSED  tests/test_voice_note_skill.py::test_input_heading_still_present
PASSED  tests/test_voice_note_skill.py::test_output_fields_present
```

- [ ] **Step 3: Commit the fix**

```bash
git add context/skills/voice_note.md
git commit -m "fix: remove raw transcript from voice note skill output

The raw Whisper transcript is already stored separately by save_voice_note().
Having Claude re-emit it in the summary caused duplication in saved notes and
weekly logs, wasted token budget, and bloated voice_to_tasks context."
```

---

### Task 3: Post-deployment verification

- [ ] **Step 1: Record a short voice note via the ResearchDesk UI** (or simulate by calling the API directly)

If testing manually via the API:

```bash
# Transcribe a short audio file and process as a voice note
curl -X POST http://localhost:8000/api/voice/process/note \
  -H "Content-Type: application/json" \
  -d '{"transcript": "Quick test note. Need to follow up with Silje about the department presentation next week."}'
```

- [ ] **Step 2: Check the saved note file**

```bash
ls -t memory/voice_logs/notes/ | head -1
# Then read the most recent note:
cat memory/voice_logs/notes/<most-recent-file>.md
```

Confirm:
- `## Transcript` section contains the verbatim input text
- `## Summary` section contains only the 5 structured fields with no embedded transcript

- [ ] **Step 3: Check the weekly log entry**

```bash
cat memory/voice_logs/$(python -c "from datetime import date; print(date.today().strftime('%Y-W%V'))").md | tail -40
```

Confirm: the `### Summary` block for the new note does not contain the transcript text.
