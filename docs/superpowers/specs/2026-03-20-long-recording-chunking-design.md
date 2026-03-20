# Long Recording Chunking — Design Spec
_Date: 2026-03-20_

## Problem

OpenAI Whisper API enforces a 25 MB file size limit. Long phone recordings (1–2 hours)
exceed this limit and currently result in an HTTP 500 error with no user-friendly message
indicating that the file was too large.

## Scope

Single function: `transcribe_audio(audio_bytes, filename)` in `services/voice_service.py`.

All callers (`routers/voice.py` transcribe endpoint, `voice_drive_service.process_inbox()`)
are unchanged — chunking is fully transparent.

## Approach

Split oversized audio into fixed-duration chunks using **pydub + ffmpeg**, transcribe each
chunk via Whisper, and concatenate the results.

### Why fixed-duration, not byte-based chunks

Compressed audio formats (m4a, mp3, webm) do not have a linear relationship between
file duration and exported file size — variable bitrate encoding means a byte-count-derived
chunk count cannot guarantee sub-24 MB exports. Fixed-duration chunks avoid this problem:
at the highest realistic phone recording bitrate (128 kbps AAC), a 10-minute chunk is
≈ 9.6 MB — well within the 24 MB target.

### Constants

```python
WHISPER_MAX_BYTES = 24 * 1024 * 1024   # 24 MB — 1 MB margin below the 25 MB API limit
CHUNK_DURATION_MS = 10 * 60 * 1000     # 10 minutes per chunk (safe for up to ~200 kbps)
```

### Control flow

```
transcribe_audio(audio_bytes, filename)
  ├── len(audio_bytes) <= WHISPER_MAX_BYTES
  │     → existing single-call path (no changes)
  └── len(audio_bytes) > WHISPER_MAX_BYTES
        source_tmp = None
        chunk_tmps = []
        try:
          1. Write full audio to source_tmp (NamedTemporaryFile, same suffix)
          2. Load with pydub.AudioSegment.from_file(source_tmp)
          3. Split into slices of CHUNK_DURATION_MS
             (last chunk is whatever remains — may be shorter)
          4. For each slice:
               a. Export to a new chunk_tmp (same suffix)
               b. append chunk_tmp to chunk_tmps
               c. Open chunk_tmp and call Whisper
               d. Collect transcript string
          5. Return " ".join(transcripts).strip()
        finally:
          - delete source_tmp if it was created
          - delete each path in chunk_tmps
```

The source temp file and all chunk temp files are tracked in separate variables and
deleted unconditionally in the same `finally` block. This mirrors the pattern in the
existing single-call path.

### Import placement

`pydub` is imported at the top of `transcribe_audio()` (function scope, inside the
existing `try:`), consistent with how `openai` is already imported in that function.
If pydub is not installed, an `ImportError` is raised when any transcription is
attempted — the same early-failure behaviour as the existing OpenAI import.

### Error handling

- If any chunk fails, the exception propagates immediately (no silent partial results).
- All temp files (source and chunks) are deleted in the `finally` block regardless of
  success or failure.
- The existing `except Exception` in the outer caller handles logging and re-raise.

### Format support

`AudioSegment.from_file()` auto-detects format from the file extension. Supported formats
(all current Whisper inputs): `m4a`, `mp4`, `mp3`, `wav`, `webm`. ffmpeg handles the
codec layer for all compressed formats.

## Dependencies

### Python

Add to `requirements.txt`:
```
pydub==0.25.1
```

### System

ffmpeg must be installed on the host:

| Platform | Command |
|----------|---------|
| Linux / WSL | `sudo apt install ffmpeg` |
| macOS | `brew install ffmpeg` |
| Windows | `choco install ffmpeg` or `winget install ffmpeg` |

Document this in the README setup section alongside Python prerequisites.

## Testing

Tests live in `tests/` alongside existing voice tests. All tests mock the OpenAI client —
no real Whisper calls. pydub is mocked where needed to avoid requiring ffmpeg in CI.

| Test | What it verifies |
|------|-----------------|
| `test_small_file_single_call` | File ≤ 24 MB → Whisper called once, result returned as-is |
| `test_large_file_chunks_joined` | File > 24 MB → Whisper called N times, transcripts joined with `" "` |
| `test_chunk_count_correct` | 30-min audio at CHUNK_DURATION_MS=10min → exactly 3 Whisper calls |
| `test_temp_files_cleaned_up_on_success` | Source tmp + all chunk tmps deleted after successful transcription |
| `test_temp_files_cleaned_up_on_error` | Source tmp + all chunk tmps deleted even when a chunk raises |

## Out of scope

- Silence-based splitting (adds complexity, negligible quality gain for Whisper)
- Changing the Whisper model or parameters
- Changes to `voice_drive_service.py`, `routers/voice.py`, or any other caller
