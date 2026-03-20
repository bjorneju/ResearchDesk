# Long Recording Chunking Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make `transcribe_audio()` handle audio files larger than 25 MB by splitting them into 10-minute chunks, transcribing each with Whisper, and joining the results.

**Architecture:** Add a chunked code path inside `transcribe_audio()` in `services/voice_service.py`. If `len(audio_bytes) > WHISPER_MAX_BYTES`, load the audio with pydub, split into fixed-duration slices, transcribe each via Whisper, and return the joined transcript. The single-file path is unchanged. All callers are transparent to the change.

**Tech Stack:** pydub 0.25.1, ffmpeg (system), OpenAI Whisper API (existing), pytest (existing)

---

## File Map

| File | Change |
|------|--------|
| `services/voice_service.py` | Add constants + chunked branch inside `transcribe_audio()` |
| `requirements.txt` | Add `pydub==0.25.1` |
| `tests/test_voice_chunking.py` | New — 5 unit tests (all Whisper/pydub mocked) |
| `README.md` | Add ffmpeg install line to Prerequisites section |

---

### Task 1: Add pydub dependency

**Files:**
- Modify: `requirements.txt`
- Modify: `README.md`

- [ ] **Step 1: Add pydub to requirements.txt**

Open `requirements.txt`. After the `openai==2.29.0` line, add:

```
pydub==0.25.1
```

- [ ] **Step 2: Document ffmpeg in README**

Open `README.md`. Find the Prerequisites section (currently lists Python 3.11+, Anthropic API key, Google OAuth, OpenAI API key). Add a new bullet:

```markdown
- **ffmpeg** — required for long audio splitting (`apt install ffmpeg` / `brew install ffmpeg` / `choco install ffmpeg`)
```

- [ ] **Step 3: Commit**

```bash
git add requirements.txt README.md
git commit -m "deps: add pydub for audio chunking; document ffmpeg prerequisite"
```

---

### Task 2: Write failing tests

**Files:**
- Create: `tests/test_voice_chunking.py`

All tests mock pydub and the OpenAI client — no real audio processing or API calls.

- [ ] **Step 1: Create test file**

```python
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
```

- [ ] **Step 2: Run tests — verify they all fail**

```bash
pytest tests/test_voice_chunking.py -v
```

Expected: 5 failures (ImportError on `AudioSegment` or attribute errors — the chunked path doesn't exist yet).

- [ ] **Step 3: Commit failing tests**

```bash
git add tests/test_voice_chunking.py
git commit -m "test: add failing tests for long recording chunking"
```

---

### Task 3: Implement chunking in transcribe_audio()

**Files:**
- Modify: `services/voice_service.py`

- [ ] **Step 1: Add constants and import at top of file**

After the existing imports block (after `from config import config`), add:

```python
from pydub import AudioSegment

WHISPER_MAX_BYTES = 24 * 1024 * 1024   # 24 MB — 1 MB margin below Whisper's 25 MB limit
CHUNK_DURATION_MS = 10 * 60 * 1000     # 10 minutes per chunk (~9.6 MB at 128 kbps)
```

- [ ] **Step 2: Replace transcribe_audio() with chunked version**

The current function is at lines 17–44. Replace the entire function body with:

```python
def transcribe_audio(audio_bytes: bytes, filename: str = "recording.webm") -> str:
    """
    Transcribe audio using OpenAI Whisper API.
    Accepts webm, mp4, mp3, wav, m4a.
    Files over 24 MB are split into 10-minute chunks and transcribed sequentially.
    Returns transcribed text. Raises on failure.
    """
    if not is_voice_enabled():
        raise RuntimeError("Set OPENAI_API_KEY in .env to enable voice.")
    try:
        from openai import OpenAI
        client = OpenAI(api_key=config.OPENAI_API_KEY)
        suffix = Path(filename).suffix or ".webm"

        if len(audio_bytes) <= WHISPER_MAX_BYTES:
            # --- Single-file path (unchanged) ---
            with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
                tmp.write(audio_bytes)
                tmp_path = tmp.name
            try:
                with open(tmp_path, "rb") as f:
                    transcript = client.audio.transcriptions.create(
                        model="whisper-1",
                        file=f,
                    )
                return transcript.text.strip()
            finally:
                os.unlink(tmp_path)

        # --- Chunked path for large files ---
        print(f"[INFO] Audio file is {len(audio_bytes) / 1024 / 1024:.1f} MB — splitting into chunks.")
        source_tmp_path = None
        chunk_tmp_paths = []
        try:
            # Write full audio to disk so pydub can read it
            with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as source_tmp:
                source_tmp.write(audio_bytes)
                source_tmp_path = source_tmp.name

            audio = AudioSegment.from_file(source_tmp_path)
            total_ms = len(audio)
            num_chunks = max(1, -(-total_ms // CHUNK_DURATION_MS))  # ceiling division
            chunk_ms = total_ms / num_chunks

            transcripts = []
            for i in range(num_chunks):
                start_ms = int(i * chunk_ms)
                end_ms = int((i + 1) * chunk_ms) if i < num_chunks - 1 else total_ms
                chunk = audio[start_ms:end_ms]

                with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as chunk_tmp:
                    chunk_tmp_path = chunk_tmp.name
                    chunk_tmp_paths.append(chunk_tmp_path)
                chunk.export(chunk_tmp_path, format=suffix.lstrip("."))

                with open(chunk_tmp_path, "rb") as f:
                    result = client.audio.transcriptions.create(
                        model="whisper-1",
                        file=f,
                    )
                transcripts.append(result.text.strip())

            return " ".join(transcripts).strip()

        finally:
            if source_tmp_path is not None:
                os.unlink(source_tmp_path)
            for p in chunk_tmp_paths:
                os.unlink(p)

    except Exception as e:
        print(f"[ERROR] Whisper transcription failed: {e}")
        raise
```

- [ ] **Step 3: Run all tests — verify all 5 new tests pass**

```bash
pytest tests/test_voice_chunking.py -v
```

Expected: 5 PASSED.

- [ ] **Step 4: Run full test suite — verify no regressions**

```bash
pytest tests/ -v
```

Expected: all existing tests still pass.

- [ ] **Step 5: Commit implementation**

```bash
git add services/voice_service.py
git commit -m "feat: split large audio files into chunks before Whisper transcription"
```

---

### Task 4: Manual smoke test (optional but recommended)

This task requires a real audio file and a running OpenAI key — skip in CI.

- [ ] **Step 1: Verify small file still works**

Start ResearchDesk and use the voice check-in page (`/voice`) to record a short clip (<1 min). Confirm the transcript appears as expected.

- [ ] **Step 2: Verify a large file is chunked**

If you have a long recording in Drive voice_inbox, trigger a briefing generation. Watch the server logs for `[INFO] Audio file is X MB — splitting into chunks.` Confirm the transcript is returned.

---

## Notes for implementer

- **pydub install:** Run `pip install pydub==0.25.1` (or `pip install -r requirements.txt` after Task 1).
- **ffmpeg:** Must be installed system-wide before pydub can process m4a/mp3/webm. `apt install ffmpeg` on Linux/WSL.
- **ceiling division:** `max(1, -(-total_ms // CHUNK_DURATION_MS))` is Python's idiom for `ceil(a/b)` using integer arithmetic. Do not simplify to `//` — that would floor-divide.
- **format arg in export:** `suffix.lstrip(".")` converts `.m4a` → `"m4a"`. pydub needs the format without the leading dot.
- **No config changes needed:** `WHISPER_MAX_BYTES` and `CHUNK_DURATION_MS` are module-level constants, not env vars — they are not user-configurable and don't belong in `config.py`.
