# Long Recording Chunking — Design Spec
_Date: 2026-03-20_

## Problem

OpenAI Whisper API enforces a 25 MB file size limit. Long phone recordings (1–2 hours)
routinely exceed this. Currently `transcribe_audio()` fails silently — no error is surfaced
to the user and no transcript is returned.

## Scope

Single function: `transcribe_audio(audio_bytes, filename)` in `services/voice_service.py`.

All callers (`routers/voice.py` transcribe endpoint, `voice_drive_service.process_inbox()`)
are unchanged — chunking is fully transparent.

## Approach

Split oversized audio into equal-duration chunks using **pydub + ffmpeg**, transcribe each
chunk via Whisper, and concatenate the results.

### Constants

```python
WHISPER_MAX_BYTES = 24 * 1024 * 1024  # 24 MB — 1 MB margin below the 25 MB API limit
```

### Control flow

```
transcribe_audio(audio_bytes, filename)
  ├── len(audio_bytes) <= WHISPER_MAX_BYTES
  │     → existing single-call path (no changes)
  └── len(audio_bytes) > WHISPER_MAX_BYTES
        1. Write full audio to a single temp file
        2. Load with pydub.AudioSegment.from_file()  ← auto-detects m4a/mp3/webm/wav
        3. num_chunks = ceil(file_size / WHISPER_MAX_BYTES)
        4. chunk_duration_ms = len(audio_segment) / num_chunks
        5. For i in range(num_chunks):
             a. Slice segment[i*chunk_ms : (i+1)*chunk_ms]
             b. Export to temp file (same suffix as original)
             c. Call Whisper on that temp file
             d. Collect transcript string
        6. Delete all temp files (try/finally — guaranteed cleanup)
        7. Return " ".join(transcripts).strip()
```

### Error handling

- If any chunk fails, the exception propagates immediately (no silent partial results).
- All temp files are deleted in a `finally` block regardless of success or failure.
- The existing `except Exception` in the function's outer try handles logging and re-raise.

### Format support

pydub's `AudioSegment.from_file()` auto-detects format from the file extension. Supported
formats (all current Whisper inputs): `m4a`, `mp4`, `mp3`, `wav`, `webm`. ffmpeg handles
the codec layer for all compressed formats.

## Dependencies

### Python

Add to `requirements.txt`:
```
pydub==0.25.1
```

pydub is imported only inside the chunked code path (`if len(audio_bytes) > WHISPER_MAX_BYTES`),
so it does not affect startup or the common (<25 MB) case.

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
no real Whisper calls.

| Test | What it verifies |
|------|-----------------|
| `test_small_file_single_call` | File ≤ 24 MB → Whisper called once, result returned as-is |
| `test_large_file_chunks_joined` | File > 24 MB → Whisper called N times, transcripts joined with `" "` |
| `test_chunk_count_correct` | 3× 24 MB file → exactly 3 Whisper calls |
| `test_temp_files_cleaned_up` | All temp files deleted even when a chunk transcription raises |

## Out of scope

- Silence-based splitting (adds complexity, negligible quality gain for Whisper)
- Changing the Whisper model or parameters
- Changes to `voice_drive_service.py`, `routers/voice.py`, or any other caller
