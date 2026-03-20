"""
Voice check-in service.
Handles: Whisper transcription, question sets, entry processing, storage.
"""
import re
import tempfile
import os
from pathlib import Path
from datetime import date, datetime
from config import config
from pydub import AudioSegment
from openai import OpenAI

WHISPER_MAX_BYTES = 24 * 1024 * 1024   # 24 MB — 1 MB margin below Whisper's 25 MB limit
CHUNK_DURATION_MS = 10 * 60 * 1000     # 10 minutes per chunk (~9.6 MB at 128 kbps)


def is_voice_enabled() -> bool:
    return bool(config.OPENAI_API_KEY)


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
            source_tmp = tempfile.NamedTemporaryFile(suffix=suffix, delete=False)
            source_tmp_path = source_tmp.name
            source_tmp.write(audio_bytes)
            source_tmp.close()

            audio = AudioSegment.from_file(source_tmp_path)
            total_ms = len(audio)
            num_chunks = max(1, -(-total_ms // CHUNK_DURATION_MS))  # ceiling division
            chunk_ms = total_ms / num_chunks

            transcripts = []
            for i in range(num_chunks):
                start_ms = int(i * chunk_ms)
                end_ms = int((i + 1) * chunk_ms) if i < num_chunks - 1 else total_ms
                chunk = audio[start_ms:end_ms]

                chunk_tmp = tempfile.NamedTemporaryFile(suffix=suffix, delete=False)
                chunk_tmp_path = chunk_tmp.name
                chunk_tmp_paths.append(chunk_tmp_path)
                chunk.export(chunk_tmp_path, format=suffix.lstrip("."))
                chunk_tmp.seek(0)

                result = client.audio.transcriptions.create(
                    model="whisper-1",
                    file=chunk_tmp,
                )
                chunk_tmp.close()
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


# --- Question sets ---

MORNING_QUESTIONS = [
    {"id": "energy",     "text": "How are you feeling this morning? What's your energy and focus level like today?"},
    {"id": "priority",   "text": "What is the single most important thing you want to accomplish today, and why does it matter right now?"},
    {"id": "concerns",   "text": "Is there anything on your mind — a worry, a blocker, or something unresolved — that might affect your focus today?"},
    {"id": "intentions", "text": "Any specific intentions for how you want to work today — anything you want to do differently or protect?"},
]

AFTERNOON_QUESTIONS = [
    {"id": "progress",   "text": "How has the morning gone? What have you actually worked on and what did you get done?"},
    {"id": "energy_now", "text": "How is your energy and focus right now, compared to how you expected the day to go?"},
    {"id": "blockers",   "text": "Has anything come up that is blocking you or competing for your attention this afternoon?"},
    {"id": "afternoon",  "text": "What do you most want to focus on for the rest of the day?"},
]

EVENING_QUESTIONS = [
    {"id": "accomplishments",   "text": "What did you actually get done today? Walk me through the main things you worked on."},
    {"id": "energy_reflection", "text": "How did your energy and focus hold up? When were you in flow, and when did you struggle?"},
    {"id": "friction",          "text": "What got in the way today? Any blockers, distractions, or things that took longer than expected?"},
    {"id": "tomorrow",          "text": "What do you most want to carry forward into tomorrow? Anything that shouldn't be forgotten?"},
]

QUESTION_SETS = {
    "morning": MORNING_QUESTIONS,
    "afternoon": AFTERNOON_QUESTIONS,
    "evening": EVENING_QUESTIONS,
}


# --- Storage helpers ---

def _ensure_voice_dirs():
    voice_dir = Path(config.VOICE_LOGS_DIR)
    notes_dir = voice_dir / "notes"
    voice_dir.mkdir(parents=True, exist_ok=True)
    notes_dir.mkdir(parents=True, exist_ok=True)
    gitkeep = voice_dir / ".gitkeep"
    if not gitkeep.exists():
        gitkeep.touch()
    gitkeep2 = notes_dir / ".gitkeep"
    if not gitkeep2.exists():
        gitkeep2.touch()


def _get_week_file_path() -> Path:
    """Returns path to this week's voice log file (YYYY-Www.md)."""
    _ensure_voice_dirs()
    week_str = date.today().strftime("%Y-W%W")
    return Path(config.VOICE_LOGS_DIR) / f"{week_str}.md"


def _append_to_week_log(entry_type: str, transcript: str, summary: str):
    """Appends a full entry (transcript + summary) to this week's log file."""
    now = datetime.now()
    header = f"## {entry_type.upper()} — {now.strftime('%Y-%m-%d %H:%M')}"
    entry = (
        f"\n\n{header}\n\n"
        f"### Transcript\n{transcript}\n\n"
        f"### Summary\n{summary}\n\n"
        f"---"
    )
    week_file = _get_week_file_path()
    with open(week_file, "a", encoding="utf-8") as f:
        f.write(entry)


def save_voice_note(transcript: str, summary: str, project_tag: str = "general") -> Path:
    """
    Saves a voice note as an individual file in memory/voice_logs/notes/.
    Returns the file path.
    """
    _ensure_voice_dirs()
    now = datetime.now()
    safe_tag = project_tag.lower().replace(" ", "-")[:30]
    filename = f"{now.strftime('%Y-%m-%d_%H%M')}_{safe_tag}.md"
    note_path = Path(config.VOICE_LOGS_DIR) / "notes" / filename
    content = (
        f"# Voice note — {now.strftime('%Y-%m-%d %H:%M')}\n"
        f"**Project:** {project_tag}\n\n"
        f"## Transcript\n{transcript}\n\n"
        f"## Summary\n{summary}\n"
    )
    note_path.write_text(content, encoding="utf-8")
    return note_path


def _strip_transcripts(text: str) -> str:
    """
    Remove all ### Transcript blocks from a voice log string.
    Strips from '### Transcript\n' up to (but not including) '### Summary\n'.
    If a Transcript block has no following Summary (corrupted entry), it is
    left unchanged.
    """
    return re.sub(
        r'### Transcript\n.*?(?=### Summary\n)',
        '',
        text,
        flags=re.DOTALL,
    )


def get_recent_voice_logs(days: int = 3, summary_only: bool = False) -> str:
    """
    Returns combined voice log content for the last N days.
    Reads from weekly log files, filters to relevant date range.
    Used for injecting into morning briefing context.

    Args:
        days: Number of days of logs to include.
        summary_only: If True, strip raw transcript blocks before returning.
                      Summaries and entry headers are preserved.
    """
    _ensure_voice_dirs()
    from datetime import timedelta

    # Get unique week files we need to check
    week_files = set()
    for i in range(days + 1):
        d = date.today() - timedelta(days=i)
        week_str = d.strftime("%Y-W%W")
        week_files.add(Path(config.VOICE_LOGS_DIR) / f"{week_str}.md")

    combined = []
    for wf in sorted(week_files):
        if wf.exists():
            combined.append(wf.read_text(encoding="utf-8"))

    result = "\n\n".join(combined) if combined else "(no recent voice logs)"

    if summary_only:
        result = _strip_transcripts(result)

    return result


def search_voice_notes(query: str = "", project: str = "", days: int = 30) -> list[dict]:
    """
    Search voice notes by keyword and/or project tag.
    Returns list of {filename, path, preview} dicts.
    """
    _ensure_voice_dirs()
    from datetime import timedelta
    notes_dir = Path(config.VOICE_LOGS_DIR) / "notes"
    results = []
    for note_file in sorted(notes_dir.glob("*.md"), reverse=True):
        if note_file.name == ".gitkeep":
            continue
        content = note_file.read_text(encoding="utf-8")
        if query and query.lower() not in content.lower():
            continue
        if project and project.lower() not in note_file.name.lower():
            continue
        preview = content[:200].replace("\n", " ")
        results.append({
            "filename": note_file.name,
            "path": str(note_file),
            "preview": preview,
        })
    return results


# --- Processing functions ---

def _call_claude(system_prompt: str, user_message: str, max_tokens: int = 600) -> str:
    from anthropic import Anthropic
    client = Anthropic(api_key=config.ANTHROPIC_API_KEY)
    response = client.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=max_tokens,
        system=system_prompt,
        messages=[{"role": "user", "content": user_message}],
    )
    return response.content[0].text


def get_voice_logs_since_last_briefing() -> str:
    """
    Returns voice log content recorded since the last morning briefing was generated.
    Uses morning_intake.md modification time as a proxy for last briefing time.
    Falls back to last 24 hours if no morning intake exists.
    """
    from datetime import timedelta

    # Use last morning intake file as proxy for last briefing time
    intake_path = Path(config.LOCAL_MEMORY_DIR) / "morning_intake.md"
    if intake_path.exists():
        last_briefing_time = datetime.fromtimestamp(intake_path.stat().st_mtime)
    else:
        last_briefing_time = datetime.now() - timedelta(hours=24)

    # Read this week's voice log and filter to entries after last briefing
    week_file = _get_week_file_path()
    if not week_file.exists():
        return ""

    content = week_file.read_text(encoding="utf-8")

    # Filter sections — keep only entries with timestamps after last_briefing_time
    sections = content.split("\n\n## ")
    relevant = []
    for section in sections:
        # Look for timestamp in header line: "TYPE — YYYY-MM-DD HH:MM"
        for line in section.split("\n")[:2]:
            if " — " in line:
                try:
                    ts_str = line.split(" — ")[-1].strip()
                    ts = datetime.strptime(ts_str, "%Y-%m-%d %H:%M")
                    if ts > last_briefing_time:
                        relevant.append(section)
                except ValueError:
                    pass
                break

    return "\n\n## ".join(relevant) if relevant else ""


def extract_tasks_from_voice_logs() -> list[dict]:
    """
    Scans voice logs since last briefing and extracts action items as task dicts.
    Returns list of {"title", "estimate", "priority", "project", "source"} dicts.
    Returns empty list if no action items found or on any error.
    """
    logs = get_voice_logs_since_last_briefing()
    if not logs.strip():
        return []

    try:
        from services.anthropic_service import load_skill
        from anthropic import Anthropic
        import json

        system_prompt = load_skill("voice_to_tasks", {
            "CURRENT_DATE": date.today().strftime("%A %d %B %Y"),
            "VOICE_LOGS_SINCE_BRIEFING": logs,
        })

        client = Anthropic(api_key=config.ANTHROPIC_API_KEY)
        response = client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=2000,
            system=system_prompt,
            messages=[{"role": "user", "content": "Extract action items from these voice logs."}],
        )

        raw = response.content[0].text.strip()
        # Strip any accidental markdown fences
        raw = raw.replace("```json", "").replace("```", "").strip()
        return json.loads(raw)

    except Exception as e:
        print(f"[WARN] voice_to_tasks extraction failed: {e}")
        return []


def process_checkin(mode: str, qa_pairs: list[dict]) -> str:
    """
    Process any interview-style check-in (morning, afternoon, evening).
    Returns structured summary markdown.
    """
    from services.anthropic_service import load_skill
    formatted_qa = "\n\n".join(
        f"Q: {qa['question']}\nA: {qa['answer']}"
        for qa in qa_pairs if qa.get("answer", "").strip()
    )
    skill_name = f"voice_{mode}"
    system_prompt = load_skill(skill_name, {
        "CURRENT_DATE": date.today().strftime("%A %d %B %Y"),
        "CURRENT_TIME": datetime.now().strftime("%H:%M"),
        "QA_PAIRS": formatted_qa,
    })
    return _call_claude(system_prompt, f"Please process this {mode} check-in.")


def process_voice_note(transcript: str) -> dict:
    """
    Process a freeform voice note into structured summary.
    Returns {"summary": str, "project_tag": str}
    """
    from services.anthropic_service import load_skill
    system_prompt = load_skill("voice_note", {
        "CURRENT_DATE": date.today().strftime("%A %d %B %Y"),
        "CURRENT_TIME": datetime.now().strftime("%H:%M"),
        "TRANSCRIPT": transcript,
    })
    result = _call_claude(system_prompt, "Please process this voice note.", max_tokens=800)

    # Extract project tag from result (look for "Project: X" line)
    project_tag = "general"
    for line in result.split("\n"):
        if line.lower().startswith("**project"):
            tag = line.split(":", 1)[-1].strip().strip("*").strip()
            if tag and tag.lower() != "none":
                project_tag = tag
            break

    return {"summary": result, "project_tag": project_tag}
