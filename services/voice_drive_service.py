"""
Manages the async voice recording flow via Google Drive.
Phone uploads audio to Drive voice_inbox/, desktop processes on next run.
"""
import json
import os
from pathlib import Path
from datetime import datetime, date, timedelta
from config import config


def _get_drive_service():
    from services.google_auth import get_credentials
    from googleapiclient.discovery import build
    creds = get_credentials()
    return build("drive", "v3", credentials=creds)


def get_or_create_voice_inbox_folder() -> str:
    """
    Gets or creates the voice_inbox/ folder inside the configured Drive write folder.
    Returns the folder ID.
    """
    service = _get_drive_service()
    write_folder_id = config.GOOGLE_DRIVE_WRITE_FOLDER_ID
    if not write_folder_id:
        raise RuntimeError("GOOGLE_DRIVE_WRITE_FOLDER_ID not configured")

    folder_name = config.VOICE_INBOX_FOLDER_NAME

    # Check if folder already exists
    query = (
        f"name='{folder_name}' and "
        f"'{write_folder_id}' in parents and "
        f"mimeType='application/vnd.google-apps.folder' and "
        f"trashed=false"
    )
    results = service.files().list(q=query, fields="files(id, name)").execute()
    folders = results.get("files", [])

    if folders:
        return folders[0]["id"]

    # Create it
    metadata = {
        "name": folder_name,
        "mimeType": "application/vnd.google-apps.folder",
        "parents": [write_folder_id],
    }
    folder = service.files().create(body=metadata, fields="id").execute()
    print(f"[INFO] Created voice_inbox folder: {folder['id']}")
    return folder["id"]


def get_or_create_processed_folder(inbox_folder_id: str) -> str:
    """Gets or creates voice_inbox/processed/ subfolder."""
    service = _get_drive_service()
    query = (
        f"name='processed' and "
        f"'{inbox_folder_id}' in parents and "
        f"mimeType='application/vnd.google-apps.folder' and "
        f"trashed=false"
    )
    results = service.files().list(q=query, fields="files(id, name)").execute()
    folders = results.get("files", [])
    if folders:
        return folders[0]["id"]

    metadata = {
        "name": "processed",
        "mimeType": "application/vnd.google-apps.folder",
        "parents": [inbox_folder_id],
    }
    folder = service.files().create(body=metadata, fields="id").execute()
    return folder["id"]


def generate_upload_token() -> dict:
    """
    Generates a fresh upload token for the phone page.
    Returns a dict with: access_token, inbox_folder_id, expires_at.
    Saves to VOICE_UPLOAD_TOKEN_FILE for the phone page to read.
    """
    from services.google_auth import get_credentials

    creds = get_credentials()

    # Refresh if needed
    if creds.expired and creds.refresh_token:
        from google.auth.transport.requests import Request
        creds.refresh(Request())

    inbox_folder_id = get_or_create_voice_inbox_folder()

    token_data = {
        "access_token": creds.token,
        "inbox_folder_id": inbox_folder_id,
        "expires_at": creds.expiry.isoformat() if creds.expiry else None,
        "generated_at": datetime.now().isoformat(),
    }

    token_path = Path(config.VOICE_UPLOAD_TOKEN_FILE)
    token_path.parent.mkdir(parents=True, exist_ok=True)
    token_path.write_text(json.dumps(token_data, indent=2), encoding="utf-8")

    return token_data


def get_unprocessed_recordings() -> list[dict]:
    """
    Lists unprocessed audio files in voice_inbox/.
    Returns list of {id, name, created_time, size} dicts.
    """
    try:
        inbox_folder_id = get_or_create_voice_inbox_folder()
        service = _get_drive_service()

        query = (
            f"'{inbox_folder_id}' in parents and "
            f"trashed=false and "
            f"mimeType contains 'audio'"
        )
        results = service.files().list(
            q=query,
            fields="files(id, name, createdTime, size)",
            orderBy="createdTime",
        ).execute()

        return results.get("files", [])
    except Exception as e:
        print(f"[WARN] Could not list voice inbox: {e}")
        return []


def download_recording(file_id: str) -> bytes:
    """Downloads an audio file from Drive as bytes."""
    service = _get_drive_service()
    content = service.files().get_media(fileId=file_id).execute()
    return content if isinstance(content, bytes) else content.read()


def move_to_processed(file_id: str):
    """Moves a processed recording to voice_inbox/processed/."""
    try:
        inbox_folder_id = get_or_create_voice_inbox_folder()
        processed_folder_id = get_or_create_processed_folder(inbox_folder_id)
        service = _get_drive_service()
        # Move file by updating parents
        service.files().update(
            fileId=file_id,
            addParents=processed_folder_id,
            removeParents=inbox_folder_id,
            fields="id, parents",
        ).execute()
    except Exception as e:
        print(f"[WARN] Could not move file {file_id} to processed: {e}")


def process_inbox() -> list[dict]:
    """
    Main processing function. Called when ResearchDesk generates a morning briefing.
    1. Lists unprocessed recordings in voice_inbox/
    2. For each: downloads, transcribes, processes, saves, moves to processed/
    3. Returns list of processed results

    Filename convention the phone page must follow:
    {mode}_{YYYY-MM-DD_HHMM}_{question_index}.webm
    e.g. morning_2026-03-19_0742_0.webm
         note_2026-03-19_0815_0.webm
    """
    from services.voice_service import (
        transcribe_audio, process_checkin, process_voice_note,
        QUESTION_SETS, _append_to_week_log, save_voice_note
    )
    from services.file_service import append_to_daily_log, write_memory_file
    from pathlib import Path

    recordings = get_unprocessed_recordings()
    if not recordings:
        return []

    print(f"[INFO] Found {len(recordings)} unprocessed voice recording(s)")

    # Group recordings by session (mode + date + time prefix)
    sessions = {}
    for rec in recordings:
        name = rec["name"]
        # Parse filename: {mode}_{date}_{time}_{index}.{ext}
        try:
            parts = name.rsplit(".", 1)[0].split("_")
            mode = parts[0]          # morning / afternoon / evening / note
            rec_date = parts[1]      # YYYY-MM-DD
            rec_time = parts[2]      # HHMM
            q_index = int(parts[3])  # question index
            session_key = f"{mode}_{rec_date}_{rec_time}"

            if session_key not in sessions:
                sessions[session_key] = {
                    "mode": mode,
                    "date": rec_date,
                    "time": rec_time,
                    "recordings": [],
                }
            sessions[session_key]["recordings"].append({
                **rec,
                "q_index": q_index,
            })
        except (IndexError, ValueError) as e:
            print(f"[WARN] Could not parse filename {name}: {e}")
            continue

    results = []

    for session_key, session in sessions.items():
        mode = session["mode"]
        # Sort recordings by question index
        session["recordings"].sort(key=lambda r: r["q_index"])

        try:
            if mode == "note":
                # Single recording, freeform
                rec = session["recordings"][0]
                audio = download_recording(rec["id"])
                transcript = transcribe_audio(audio, filename=rec["name"])
                result = process_voice_note(transcript)
                note_path = save_voice_note(
                    transcript=transcript,
                    summary=result["summary"],
                    project_tag=result["project_tag"],
                )
                _append_to_week_log("note", transcript, result["summary"])
                for r in session["recordings"]:
                    move_to_processed(r["id"])
                results.append({"mode": "note", "summary": result["summary"]})

            elif mode in ("morning", "afternoon", "evening"):
                questions = QUESTION_SETS.get(mode, [])
                qa_pairs = []
                full_transcript = ""

                for rec in session["recordings"]:
                    q_index = rec["q_index"]
                    if q_index < len(questions):
                        audio = download_recording(rec["id"])
                        transcript = transcribe_audio(audio, filename=rec["name"])
                        qa_pairs.append({
                            "id": questions[q_index]["id"],
                            "question": questions[q_index]["text"],
                            "answer": transcript,
                        })
                        full_transcript += f"Q: {questions[q_index]['text']}\nA: {transcript}\n\n"

                if qa_pairs:
                    summary = process_checkin(mode, qa_pairs)
                    _append_to_week_log(mode, full_transcript, summary)

                    if mode == "morning":
                        intake_path = Path(config.LOCAL_MEMORY_DIR) / "morning_intake.md"
                        intake_path.write_text(summary, encoding="utf-8")
                        print(f"[INFO] Morning intake saved from Drive recording")

                    elif mode in ("afternoon", "evening"):
                        append_to_daily_log(f"\n\n---\n\n{summary}")

                for r in session["recordings"]:
                    move_to_processed(r["id"])

                results.append({"mode": mode, "summary": summary})

        except Exception as e:
            print(f"[ERROR] Failed to process session {session_key}: {e}")
            continue

    return results
