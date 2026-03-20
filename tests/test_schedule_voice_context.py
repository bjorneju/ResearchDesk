"""
Tests for voice-context wiring in generate_schedule() and the briefing pipeline.
"""
import pytest
from unittest.mock import patch, MagicMock


# ---------------------------------------------------------------------------
# generate_schedule() — signature and substitution
# ---------------------------------------------------------------------------

@patch("services.anthropic_service._client")
@patch("services.anthropic_service.load_skill")
def test_generate_schedule_passes_morning_intake(mock_load_skill, mock_client):
    """generate_schedule() substitutes MORNING_INTAKE and VOICE_NOTES into the skill."""
    mock_load_skill.return_value = "rendered prompt"
    mock_resp = MagicMock()
    mock_resp.content = [MagicMock(text="| 09:30 | Morning start |")]
    mock_client.return_value.messages.create.return_value = mock_resp

    from services.anthropic_service import generate_schedule
    generate_schedule(
        tasks="- Task A",
        calendar_today="10:00 Meeting",
        morning_intake="Feeling good, high energy.",
        voice_notes="Reminded myself to focus on writing.",
    )

    _, kwargs = mock_load_skill.call_args
    subs = mock_load_skill.call_args[0][1]  # positional: skill_name, substitutions
    assert subs["MORNING_INTAKE"] == "Feeling good, high energy."
    assert subs["VOICE_NOTES"] == "Reminded myself to focus on writing."


@patch("services.anthropic_service._client")
@patch("services.anthropic_service.load_skill")
def test_generate_schedule_defaults_empty(mock_load_skill, mock_client):
    """generate_schedule() called with only 2 args — no KeyError, defaults to empty string."""
    mock_load_skill.return_value = "rendered prompt"
    mock_resp = MagicMock()
    mock_resp.content = [MagicMock(text="| 09:30 | Morning start |")]
    mock_client.return_value.messages.create.return_value = mock_resp

    from services.anthropic_service import generate_schedule
    # Must not raise
    generate_schedule(tasks="- Task A", calendar_today="(none)")

    subs = mock_load_skill.call_args[0][1]
    assert subs["MORNING_INTAKE"] == ""
    assert subs["VOICE_NOTES"] == ""
