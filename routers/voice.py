from fastapi import APIRouter, UploadFile, File, HTTPException
from fastapi.responses import FileResponse
from pathlib import Path
from datetime import date, datetime
from config import config
from services import voice_service
from services.file_service import append_to_daily_log

router = APIRouter()


@router.get("/voice")
async def voice_page():
    return FileResponse("frontend/voice.html")


@router.get("/api/voice/status")
async def voice_status():
    return {
        "enabled": voice_service.is_voice_enabled(),
        "message": "Ready" if voice_service.is_voice_enabled()
                   else "Add OPENAI_API_KEY to .env to enable voice check-in"
    }


@router.get("/api/voice/questions/{mode}")
async def get_questions(mode: str):
    if mode not in voice_service.QUESTION_SETS:
        raise HTTPException(status_code=400, detail="mode must be morning, afternoon, or evening")
    return {"mode": mode, "questions": voice_service.QUESTION_SETS[mode]}


@router.post("/api/voice/transcribe")
async def transcribe(audio: UploadFile = File(...)):
    if not voice_service.is_voice_enabled():
        raise HTTPException(status_code=503, detail="Voice not configured")
    try:
        audio_bytes = await audio.read()
        transcript = voice_service.transcribe_audio(
            audio_bytes, filename=audio.filename or "recording.webm"
        )
        return {"transcript": transcript}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/api/voice/process/checkin")
async def process_checkin(body: dict):
    """
    Process morning, afternoon, or evening check-in.
    Body: {"mode": "morning"|"afternoon"|"evening", "qa_pairs": [...]}
    """
    if not voice_service.is_voice_enabled():
        raise HTTPException(status_code=503, detail="Voice not configured")
    mode = body.get("mode")
    qa_pairs = body.get("qa_pairs", [])
    if mode not in ("morning", "afternoon", "evening"):
        raise HTTPException(status_code=400, detail="Invalid mode")
    if not qa_pairs:
        raise HTTPException(status_code=400, detail="No answers provided")
    try:
        summary = voice_service.process_checkin(mode, qa_pairs)

        # Build full transcript from qa_pairs
        transcript = "\n\n".join(
            f"Q: {qa['question']}\nA: {qa.get('answer', '')}"
            for qa in qa_pairs
        )

        # Store in weekly log
        voice_service._append_to_week_log(mode, transcript, summary)

        # Morning: also save to morning_intake.md for briefing injection.
        # Prepend YYYY-MM-DD so context_builder can verify it's today's entry.
        if mode == "morning":
            intake_path = Path(config.LOCAL_MEMORY_DIR) / "morning_intake.md"
            dated_summary = f"<!-- date:{date.today().strftime('%Y-%m-%d')} -->\n{summary}"
            intake_path.write_text(dated_summary, encoding="utf-8")

        # Afternoon + evening: append to daily log
        if mode in ("afternoon", "evening"):
            append_to_daily_log(f"\n\n---\n\n{summary}")

        return {
            "status": "success",
            "mode": mode,
            "summary": summary,
            "message": {
                "morning":   "Check-in saved. Generate your briefing when ready.",
                "afternoon": "Afternoon log saved to today's daily log.",
                "evening":   "Evening reflection saved to today's daily log.",
            }[mode]
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/api/voice/process/note")
async def process_note(body: dict):
    """
    Process a freeform voice note.
    Body: {"transcript": "..."}
    """
    if not voice_service.is_voice_enabled():
        raise HTTPException(status_code=503, detail="Voice not configured")
    transcript = body.get("transcript", "").strip()
    if not transcript:
        raise HTTPException(status_code=400, detail="No transcript provided")
    try:
        result = voice_service.process_voice_note(transcript)
        note_path = voice_service.save_voice_note(
            transcript=transcript,
            summary=result["summary"],
            project_tag=result["project_tag"]
        )
        voice_service._append_to_week_log("note", transcript, result["summary"])
        return {
            "status": "success",
            "summary": result["summary"],
            "project_tag": result["project_tag"],
            "saved_to": note_path.name,
            "message": f"Note saved under project: {result['project_tag']}"
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/api/voice/notes")
async def search_notes(query: str = "", project: str = "", days: int = 30):
    """Search voice notes. Query params: query, project, days."""
    results = voice_service.search_voice_notes(query=query, project=project, days=days)
    return {"results": results, "count": len(results)}


@router.get("/api/voice/logs/recent")
async def recent_logs(days: int = 7):
    """Returns recent voice log content for review."""
    content = voice_service.get_recent_voice_logs(days=days)
    return {"content": content, "days": days}


@router.get("/api/voice/upload-token")
async def get_upload_token():
    """
    Generates a fresh Google Drive upload token for the mobile voice page.
    Call this from your desktop before your commute if the token may have expired.
    Tokens typically last 1 hour; the phone page will show an error if expired.
    """
    try:
        from services.voice_drive_service import generate_upload_token
        token_data = generate_upload_token()
        return {
            "status": "ok",
            "inbox_folder_id": token_data["inbox_folder_id"],
            "expires_at": token_data["expires_at"],
            "token_file": config.VOICE_UPLOAD_TOKEN_FILE,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/api/voice/inbox/status")
async def inbox_status():
    """Shows unprocessed recordings waiting in Drive inbox."""
    try:
        from services.voice_drive_service import get_unprocessed_recordings
        recordings = get_unprocessed_recordings()
        return {
            "unprocessed_count": len(recordings),
            "recordings": [
                {"name": r["name"], "created": r.get("createdTime", "")}
                for r in recordings
            ]
        }
    except Exception as e:
        return {"error": str(e), "unprocessed_count": 0}
