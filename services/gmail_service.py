import base64
import logging
from datetime import datetime, timezone
from email.mime.text import MIMEText

from googleapiclient.discovery import build

from services.google_auth import get_credentials

logger = logging.getLogger(__name__)


def _build_service():
    return build("gmail", "v1", credentials=get_credentials())


def _parse_message(msg: dict) -> dict:
    headers = {h["name"]: h["value"] for h in msg.get("payload", {}).get("headers", [])}
    label_ids = msg.get("labelIds", [])
    raw_date = headers.get("Date", "")
    try:
        from email.utils import parsedate_to_datetime
        date_str = parsedate_to_datetime(raw_date).isoformat() if raw_date else ""
    except Exception:
        date_str = raw_date

    snippet = msg.get("snippet", "")[:200]

    return {
        "id": msg.get("id"),
        "subject": headers.get("Subject", "(no subject)"),
        "sender": headers.get("From", ""),
        "date": date_str,
        "snippet": snippet,
        "is_unread": "UNREAD" in label_ids,
    }


def get_flagged_emails(max_results: int = 10) -> list[dict]:
    """Return starred or important emails from the last 48 hours."""
    try:
        service = _build_service()
        query = "newer_than:2d (label:starred OR label:important)"
        result = (
            service.users()
            .messages()
            .list(userId="me", q=query, maxResults=max_results)
            .execute()
        )
        messages = result.get("messages", [])
        emails = []
        for m in messages:
            full = (
                service.users()
                .messages()
                .get(userId="me", id=m["id"], format="full")
                .execute()
            )
            emails.append(_parse_message(full))
        return emails
    except RuntimeError as exc:
        logger.warning("Gmail not available (not authenticated): %s", exc)
        return []
    except Exception as exc:
        logger.warning("Failed to fetch flagged emails: %s", exc)
        return []


# STATUS: uncalled — needs wiring
# REASON: Returns inbox unread count; no router endpoint or context layer uses it yet.
def get_unread_count() -> int:
    """Return the total number of unread emails in the inbox."""
    try:
        service = _build_service()
        profile = service.users().getProfile(userId="me").execute()
        # messagesTotal doesn't give unread; use labels endpoint instead
        label = service.users().labels().get(userId="me", id="INBOX").execute()
        return label.get("messagesUnread", 0)
    except RuntimeError as exc:
        logger.warning("Gmail not available (not authenticated): %s", exc)
        return 0
    except Exception as exc:
        logger.warning("Failed to fetch unread count: %s", exc)
        return 0


# STATUS: uncalled — needs wiring
# REASON: Creates a Gmail draft reply; no router endpoint exposes it yet.
def create_draft_reply(thread_id: str, body: str) -> dict:
    """Create a draft reply to the given thread. Does NOT send it."""
    service = _build_service()
    # Fetch the thread to get the last message's headers for Reply-To
    thread = service.users().threads().get(userId="me", id=thread_id, format="metadata").execute()
    messages = thread.get("messages", [])
    if not messages:
        raise ValueError(f"Thread {thread_id} has no messages.")

    last_msg = messages[-1]
    headers = {h["name"]: h["value"] for h in last_msg.get("payload", {}).get("headers", [])}
    to = headers.get("From", "")
    subject = headers.get("Subject", "")
    if not subject.lower().startswith("re:"):
        subject = f"Re: {subject}"
    message_id_header = headers.get("Message-ID", "")

    mime = MIMEText(body)
    mime["To"] = to
    mime["Subject"] = subject
    if message_id_header:
        mime["In-Reply-To"] = message_id_header
        mime["References"] = message_id_header

    raw = base64.urlsafe_b64encode(mime.as_bytes()).decode()
    draft_body = {"message": {"threadId": thread_id, "raw": raw}}
    draft = service.users().drafts().create(userId="me", body=draft_body).execute()

    preview = body[:200]
    return {"draft_id": draft.get("id"), "preview": preview}


def get_email_summary_for_briefing(max_emails: int = 5) -> str:
    """Return a plain-text numbered summary of flagged emails for morning briefing."""
    emails = get_flagged_emails(max_results=max_emails)
    if not emails:
        return "No starred or important emails in the last 48 hours."

    lines = []
    for i, email in enumerate(emails, start=1):
        unread_tag = " [UNREAD]" if email["is_unread"] else ""
        lines.append(
            f"{i}. {email['subject']}{unread_tag}\n"
            f"   From: {email['sender']}\n"
            f"   {email['snippet']}"
        )
    return "\n\n".join(lines)
