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
        source_tmp_path = None
        chunk_tmp_paths = []
        try:
          1. Write full audio to source_tmp (NamedTemporaryFile, same suffix); close it
          2. Load with AudioSegment.from_file(source_tmp_path)
          3. num_chunks = ceil(total_ms / CHUNK_DURATION_MS)  — equal-distribution
             chunk_ms  = total_ms / num_chunks
          4. For each chunk i in range(num_chunks):
               a. slice audio[i*chunk_ms : (i+1)*chunk_ms]  (last slice ends at total_ms)
               b. Create chunk_tmp (NamedTemporaryFile); append path to chunk_tmp_paths
               c. Export slice to chunk_tmp_path; seek(0); call Whisper with the handle
               d. Collect transcript string; close chunk_tmp
          5. Return " ".join(transcripts).strip()
        finally:
          - if source_tmp_path is not None: os.unlink(source_tmp_path)
          - for each path in chunk_tmp_paths: os.unlink(path)
```

All chunks are equal-duration (not fixed-width with a shorter tail), producing uniform
chunk sizes and the same maximum chunk count as fixed-width slicing.

The source temp file and all chunk temp files are tracked before any operation that
could raise, and deleted unconditionally in the `finally` block regardless of success
or failure.

### Import placement

`pydub` (`AudioSegment`) and `openai` (`OpenAI`) are imported at **module level**, not
inside the function. This ensures an `ImportError` is surfaced immediately when
`services/voice_service.py` is first imported — consistent startup behaviour, and
required for test patching via `@patch("services.voice_service.AudioSegment")`.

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
audioop-lts==0.2.2   # Python 3.13 compatibility — stdlib audioop was removed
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
| `test_large_file_transcripts_joined` | File > 24 MB → Whisper called N times, transcripts joined with `" "` |
| `test_chunk_count_correct` | 30-min audio at CHUNK_DURATION_MS=10min → exactly 3 Whisper calls |
| `test_temp_files_cleaned_up_on_success` | Source tmp + all chunk tmps deleted after successful transcription |
| `test_temp_files_cleaned_up_on_error` | Source tmp + all chunk tmps deleted even when a chunk raises |

## Out of scope

- Silence-based splitting (adds complexity, negligible quality gain for Whisper)
- Changing the Whisper model or parameters
- Changes to `voice_drive_service.py`, `routers/voice.py`, or any other caller
