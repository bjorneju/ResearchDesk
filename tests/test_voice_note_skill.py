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
