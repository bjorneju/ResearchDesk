from services.google_auth import get_credentials
from googleapiclient.discovery import build
from config import config

# SETUP REQUIRED: Drive access needs the drive.readonly OAuth scope.
# If Drive calls return 403 errors:
# 1. Google Cloud Console → APIs & Services → OAuth consent screen → add scope:
#    https://www.googleapis.com/auth/drive.readonly
# 2. Delete token.json from the project root
# 3. Restart the app and re-authenticate at /auth/google/start
#
# NOTE: Folders shared with you ("Shared with me") work fine as read sources —
# use the folder ID from the URL just like any other folder.


def _get_drive_service():
    creds = get_credentials()
    return build("drive", "v3", credentials=creds)


def is_read_configured() -> bool:
    return len(config.drive_read_folder_ids) > 0


def is_write_configured() -> bool:
    return bool(config.GOOGLE_DRIVE_WRITE_FOLDER_ID)


def list_drive_files(max_per_folder: int = 20) -> list[dict]:
    """
    Lists files from ALL configured read folders, including shared folders.
    Returns [] if no read folders configured or on error.
    Each dict: id, name, mime_type, modified_time, size, folder_id.
    """
    if not is_read_configured():
        return []
    try:
        service = _get_drive_service()
        all_files = []
        for folder_id in config.drive_read_folder_ids:
            query = f"'{folder_id}' in parents and trashed = false"
            results = service.files().list(
                q=query,
                pageSize=max_per_folder,
                fields="files(id, name, mimeType, modifiedTime, size)"
            ).execute()
            for f in results.get("files", []):
                all_files.append({
                    "id": f["id"],
                    "name": f["name"],
                    "mime_type": f.get("mimeType", ""),
                    "modified_time": f.get("modifiedTime", ""),
                    "size": f.get("size", "unknown"),
                    "folder_id": folder_id,
                })
        return all_files
    except Exception as e:
        if "403" in str(e) or "insufficient" in str(e).lower():
            print(
                "[ERROR] Drive access denied (403). You may need to add the "
                "drive.readonly scope in Google Cloud Console and re-authenticate. "
                "See the comment at the top of drive_service.py for instructions."
            )
        else:
            print(f"[ERROR] Drive list_drive_files: {e}")
        return []


def read_drive_file_as_text(file_id: str) -> str:
    """
    Downloads and returns text content of a Drive file.
    Supports plain text files and Google Docs (exported as plain text).
    Only call this with file_ids obtained from list_drive_files().
    Returns "" on failure.
    """
    if not is_read_configured():
        return ""
    try:
        service = _get_drive_service()
        meta = service.files().get(fileId=file_id, fields="mimeType, name").execute()
        mime = meta.get("mimeType", "")

        if mime == "application/vnd.google-apps.document":
            content = service.files().export(
                fileId=file_id, mimeType="text/plain"
            ).execute()
        else:
            content = service.files().get_media(fileId=file_id).execute()

        if isinstance(content, bytes):
            return content.decode("utf-8", errors="replace")
        return str(content)
    except Exception as e:
        print(f"[ERROR] Drive read_drive_file_as_text({file_id}): {e}")
        return ""


def get_drive_folder_summary(max_files: int = 15, chars_per_file: int = 2000) -> str:
    """
    Returns combined text summary of readable files across all read folders.
    Used for injecting Drive context into Claude's morning context.
    """
    if not is_read_configured():
        return "(Drive read access not configured — set GOOGLE_DRIVE_READ_FOLDER_IDS in .env)"

    files = list_drive_files(max_per_folder=max_files)
    if not files:
        return "(No files found in configured Drive folders)"

    readable_mime_fragments = ["text", "document", "sheet", "presentation"]
    parts = []
    for f in files:
        if any(t in f["mime_type"] for t in readable_mime_fragments):
            content = read_drive_file_as_text(f["id"])
            if content:
                truncated = content[:chars_per_file]
                if len(content) > chars_per_file:
                    truncated += "\n[...truncated]"
                parts.append(f"### {f['name']}\n{truncated}")

    if not parts:
        return "(No readable text files found in configured Drive folders)"

    return "\n\n---\n\n".join(parts)


def write_file_to_drive(filename: str, content: str, mime_type: str = "text/plain") -> dict:
    """
    Creates or updates a file in the configured WRITE folder only.
    Never writes to any read folder.
    Returns {"id", "name", "url", "action"} on success.
    Raises RuntimeError if write folder is not configured.
    """
    if not is_write_configured():
        raise RuntimeError(
            "Drive write access not configured. Set GOOGLE_DRIVE_WRITE_FOLDER_ID in .env"
        )
    try:
        service = _get_drive_service()
        from googleapiclient.http import MediaInMemoryUpload

        # Check if file already exists in write folder to avoid duplicates
        query = (
            f"name='{filename}' and "
            f"'{config.GOOGLE_DRIVE_WRITE_FOLDER_ID}' in parents and "
            f"trashed = false"
        )
        existing = service.files().list(q=query, fields="files(id, name)").execute()
        existing_files = existing.get("files", [])
        media = MediaInMemoryUpload(content.encode("utf-8"), mimetype=mime_type)

        if existing_files:
            file_id = existing_files[0]["id"]
            updated = service.files().update(
                fileId=file_id,
                media_body=media,
                fields="id, name, webViewLink"
            ).execute()
            return {
                "id": updated["id"],
                "name": updated["name"],
                "url": updated.get("webViewLink", ""),
                "action": "updated",
            }
        else:
            metadata = {
                "name": filename,
                "parents": [config.GOOGLE_DRIVE_WRITE_FOLDER_ID],
            }
            created = service.files().create(
                body=metadata,
                media_body=media,
                fields="id, name, webViewLink"
            ).execute()
            return {
                "id": created["id"],
                "name": created["name"],
                "url": created.get("webViewLink", ""),
                "action": "created",
            }
    except Exception as e:
        print(f"[ERROR] Drive write_file_to_drive({filename}): {e}")
        raise
