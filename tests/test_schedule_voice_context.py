"""
Tests for voice-context wiring in generate_schedule() and the briefing pipeline.
"""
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


# ---------------------------------------------------------------------------
# Call-site wiring — both routers must pass the new kwargs
# ---------------------------------------------------------------------------

def test_briefing_pipeline_passes_voice_context_to_schedule():
    """_run_briefing_pipeline() in chat.py passes morning_intake and voice_notes to generate_schedule()."""
    import re
    from pathlib import Path

    # Read chat.py and verify the generate_schedule call includes voice_notes parameter
    chat_path = Path("routers/chat.py")
    content = chat_path.read_text()

    # Find the _run_briefing_pipeline function and check it calls generate_schedule with voice_notes
    pattern = r"def _run_briefing_pipeline\(\).*?schedule = generate_schedule\(.*?morning_intake=context\.get\(.*?\),.*?voice_notes=get_voice_logs_since_last_briefing\(\)"
    match = re.search(pattern, content, re.DOTALL)
    assert match, "chat.py _run_briefing_pipeline does not call generate_schedule with voice_notes parameter"


def test_briefing_morning_cache_miss_passes_voice_context():
    """briefing.py cache-miss path passes morning_intake and voice_notes to generate_schedule()."""
    import re
    from pathlib import Path

    # Read briefing.py and verify the cache-miss path calls generate_schedule with voice_notes
    briefing_path = Path("routers/briefing.py")
    content = briefing_path.read_text()

    # Find the cache-miss section and check generate_schedule call includes voice_notes
    # This should be in the section after "if cached:" check
    pattern = r"# Cache miss.*?schedule = generate_schedule\(.*?morning_intake=context\.get\(.*?\),.*?voice_notes=get_voice_logs_since_last_briefing\(\)"
    match = re.search(pattern, content, re.DOTALL)
    assert match, "briefing.py cache-miss path does not call generate_schedule with voice_notes parameter"
