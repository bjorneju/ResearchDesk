"""
Tests for voice-context wiring in generate_schedule() and the briefing pipeline.
"""
from unittest.mock import patch, MagicMock

# Import modules to ensure they're available for patching
import routers.chat
import routers.briefing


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

@patch("routers.chat.get_voice_logs_since_last_briefing", return_value="voice log content")
@patch("routers.chat.generate_schedule", return_value="| 09:30 | Morning start |")
@patch("routers.chat.generate_morning_briefing", return_value="Briefing text\n\n---\n**Follow-up:** Test?")
@patch("routers.chat.build_morning_context", return_value={
    "tasks": "- Task A",
    "calendar_today": "10:00 Meeting",
    "morning_intake": "High energy today.",
    "token_estimate": 100,
})
@patch("routers.chat.save_briefing_cache")
def test_briefing_pipeline_passes_voice_context_to_schedule(
    mock_cache, mock_context, mock_briefing, mock_schedule, mock_voice
):
    """_run_briefing_pipeline() passes morning_intake and voice_notes to generate_schedule()."""
    routers.chat._run_briefing_pipeline()

    mock_schedule.assert_called_once_with(
        tasks="- Task A",
        calendar_today="10:00 Meeting",
        morning_intake="High energy today.",
        voice_notes="voice log content",
    )


@patch("services.voice_service.get_voice_logs_since_last_briefing", return_value="voice log content")
@patch("services.anthropic_service.generate_schedule", return_value="| 09:30 | Morning start |")
@patch("services.anthropic_service.generate_morning_briefing", return_value="Briefing text\n\n---\n**Follow-up:** Test?")
@patch("routers.briefing.build_morning_context", return_value={
    "tasks": "- Task A",
    "calendar_today": "10:00 Meeting",
    "morning_intake": "High energy today.",
    "token_estimate": 100,
})
@patch("routers.briefing.save_briefing_cache")
@patch("routers.briefing.load_cached_briefing", return_value=None)
def test_briefing_morning_cache_miss_passes_voice_context(
    mock_load_cache, mock_save_cache, mock_context, mock_briefing, mock_schedule, mock_voice
):
    """briefing.py cache-miss path also passes morning_intake and voice_notes to generate_schedule()."""
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    resp = client.get("/api/briefing/morning")
    assert resp.status_code == 200

    mock_schedule.assert_called_once_with(
        tasks="- Task A",
        calendar_today="10:00 Meeting",
        morning_intake="High energy today.",
        voice_notes="voice log content",
    )


# ---------------------------------------------------------------------------
# briefing_followup.md skill exists with correct placeholders
# ---------------------------------------------------------------------------

def test_briefing_followup_skill_exists():
    """briefing_followup.md exists and contains all three required placeholders."""
    from pathlib import Path
    skill_path = Path("context/skills/briefing_followup.md")
    assert skill_path.exists(), "context/skills/briefing_followup.md not found"
    content = skill_path.read_text(encoding="utf-8")
    assert "{{CURRENT_DATE}}" in content
    assert "{{BRIEFING}}" in content
    assert "{{USER_RESPONSE}}" in content


# ---------------------------------------------------------------------------
# POST /api/briefing/followup endpoint
# ---------------------------------------------------------------------------

@patch("services.anthropic_service.load_skill", return_value="rendered prompt")
@patch("services.anthropic_service._client")
def test_followup_endpoint_returns_addendum(mock_client, mock_load_skill):
    """POST /api/briefing/followup returns {"addendum": str}."""
    mock_resp = MagicMock()
    mock_resp.content = [MagicMock(text="- Focus on writing today\n- Drop the admin task")]
    mock_client.return_value.messages.create.return_value = mock_resp

    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    resp = client.post("/api/briefing/followup", json={
        "briefing": "Today's briefing text...",
        "user_response": "I want to prioritise writing.",
    })
    assert resp.status_code == 200
    body = resp.json()
    assert "addendum" in body
    assert isinstance(body["addendum"], str)
    assert len(body["addendum"]) > 0
