"""
Unit tests for long-recording chunking in transcribe_audio().

All external I/O is mocked:
- openai.OpenAI client (no real Whisper calls)
- pydub.AudioSegment (no real audio processing or ffmpeg)
- tempfile / os.unlink (verified in cleanup tests)
"""
import os
import pytest
from unittest.mock import patch, MagicMock, call


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_transcript_mock(text: str):
    """Return a mock that looks like a Whisper transcription response."""
    m = MagicMock()
    m.text = text
    return m


def _make_audio_segment_mock(duration_ms: int, num_slices: int):
    """
    Return a mock AudioSegment whose __len__ returns duration_ms
    and whose slicing returns a list of sub-mocks via side_effect.
    """
    segment = MagicMock()
    segment.__len__ = MagicMock(return_value=duration_ms)

    # Each slice produces a mock chunk with an export() method
    chunks = []
    for _ in range(num_slices):
        chunk = MagicMock()
        chunk.export = MagicMock()
        chunks.append(chunk)

    # pydub slicing: segment[start:end] calls __getitem__
    segment.__getitem__ = MagicMock(side_effect=chunks)
    return segment, chunks


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

SMALL = b"x" * (23 * 1024 * 1024)   # 23 MB — under limit
LARGE = b"x" * (50 * 1024 * 1024)   # 50 MB — over limit


@patch("services.voice_service.config")
@patch("services.voice_service.OpenAI")
def test_small_file_single_call(mock_openai_cls, mock_config):
    """File under 24 MB → Whisper called exactly once, result returned as-is."""
    mock_config.OPENAI_API_KEY = "test-key"
    client = mock_openai_cls.return_value
    client.audio.transcriptions.create.return_value = _make_transcript_mock("hello world")

    from services.voice_service import transcribe_audio
    result = transcribe_audio(SMALL, "short.m4a")

    assert result == "hello world"
    assert client.audio.transcriptions.create.call_count == 1


@patch("services.voice_service.config")
@patch("services.voice_service.AudioSegment")
@patch("services.voice_service.OpenAI")
def test_large_file_transcripts_joined(mock_openai_cls, mock_audio_cls, mock_config):
    """File over 24 MB → transcripts from each chunk joined with a space."""
    mock_config.OPENAI_API_KEY = "test-key"

    # 20-minute audio → 2 chunks of 10 min each
    duration_ms = 20 * 60 * 1000
    segment, chunks = _make_audio_segment_mock(duration_ms, num_slices=2)
    mock_audio_cls.from_file.return_value = segment

    client = mock_openai_cls.return_value
    client.audio.transcriptions.create.side_effect = [
        _make_transcript_mock("first chunk"),
        _make_transcript_mock("second chunk"),
    ]

    from services.voice_service import transcribe_audio
    result = transcribe_audio(LARGE, "long.m4a")

    assert result == "first chunk second chunk"


@patch("services.voice_service.config")
@patch("services.voice_service.AudioSegment")
@patch("services.voice_service.OpenAI")
def test_chunk_count_correct(mock_openai_cls, mock_audio_cls, mock_config):
    """30-minute audio → exactly 3 Whisper calls (3 × 10-minute chunks)."""
    mock_config.OPENAI_API_KEY = "test-key"

    duration_ms = 30 * 60 * 1000
    segment, chunks = _make_audio_segment_mock(duration_ms, num_slices=3)
    mock_audio_cls.from_file.return_value = segment

    client = mock_openai_cls.return_value
    client.audio.transcriptions.create.side_effect = [
        _make_transcript_mock(f"chunk {i}") for i in range(3)
    ]

    from services.voice_service import transcribe_audio
    transcribe_audio(LARGE, "30min.m4a")

    assert client.audio.transcriptions.create.call_count == 3


@patch("services.voice_service.config")
@patch("services.voice_service.AudioSegment")
@patch("services.voice_service.OpenAI")
@patch("os.unlink")
@patch("tempfile.NamedTemporaryFile")
def test_temp_files_cleaned_up_on_success(mock_ntf, mock_unlink, mock_openai_cls, mock_audio_cls, mock_config):
    """All temp files (source + chunks) are deleted after successful transcription."""
    mock_config.OPENAI_API_KEY = "test-key"

    # Two temp files: source + one chunk
    source_tmp = MagicMock()
    source_tmp.name = "/tmp/source.m4a"
    chunk_tmp = MagicMock()
    chunk_tmp.name = "/tmp/chunk0.m4a"
    mock_ntf.side_effect = [source_tmp, chunk_tmp]

    duration_ms = 10 * 60 * 1000  # exactly one chunk
    segment, chunks = _make_audio_segment_mock(duration_ms, num_slices=1)
    mock_audio_cls.from_file.return_value = segment

    client = mock_openai_cls.return_value
    client.audio.transcriptions.create.return_value = _make_transcript_mock("ok")

    from services.voice_service import transcribe_audio
    transcribe_audio(LARGE, "medium.m4a")

    deleted = [c.args[0] for c in mock_unlink.call_args_list]
    assert "/tmp/source.m4a" in deleted
    assert "/tmp/chunk0.m4a" in deleted


@patch("services.voice_service.config")
@patch("services.voice_service.AudioSegment")
@patch("services.voice_service.OpenAI")
@patch("os.unlink")
@patch("tempfile.NamedTemporaryFile")
def test_temp_files_cleaned_up_on_error(mock_ntf, mock_unlink, mock_openai_cls, mock_audio_cls, mock_config):
    """All temp files deleted even when a chunk transcription raises."""
    mock_config.OPENAI_API_KEY = "test-key"

    source_tmp = MagicMock()
    source_tmp.name = "/tmp/source.m4a"
    chunk_tmp = MagicMock()
    chunk_tmp.name = "/tmp/chunk0.m4a"
    mock_ntf.side_effect = [source_tmp, chunk_tmp]

    duration_ms = 10 * 60 * 1000
    segment, chunks = _make_audio_segment_mock(duration_ms, num_slices=1)
    mock_audio_cls.from_file.return_value = segment

    client = mock_openai_cls.return_value
    client.audio.transcriptions.create.side_effect = RuntimeError("Whisper failed")

    from services.voice_service import transcribe_audio
    with pytest.raises(RuntimeError):
        transcribe_audio(LARGE, "medium.m4a")

    deleted = [c.args[0] for c in mock_unlink.call_args_list]
    assert "/tmp/source.m4a" in deleted
    assert "/tmp/chunk0.m4a" in deleted
