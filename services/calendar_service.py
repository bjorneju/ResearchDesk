import logging
from datetime import datetime, timedelta, timezone

from googleapiclient.discovery import build

from config import config
from services.google_auth import get_credentials

logger = logging.getLogger(__name__)

DEADLINE_KEYWORDS = {"deadline", "due", "submit", "review", "meeting"}


def _build_service():
    return build("calendar", "v3", credentials=get_credentials())


def _day_bounds(date: datetime) -> tuple[str, str]:
    """Return RFC3339 start/end for a full calendar day in UTC."""
    start = date.replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=timezone.utc)
    end = start + timedelta(days=1)
    return start.isoformat(), end.isoformat()


def _parse_event(event: dict) -> dict:
    start = event.get("start", {})
    end = event.get("end", {})
    attendees = [a.get("email", "") for a in event.get("attendees", [])]
    return {
        "id": event.get("id"),
        "title": event.get("summary", "(no title)"),
        "start_time": start.get("dateTime") or start.get("date"),
        "end_time": end.get("dateTime") or end.get("date"),
        "description": event.get("description", ""),
        "attendees": attendees,
    }


def _sort_key(event: dict) -> str:
    """Sort key for calendar events — uses start_time string (ISO format sorts correctly)."""
    return event.get("start_time", "") or ""


def _fetch_events(time_min: str, time_max: str) -> list[dict]:
    try:
        service = _build_service()
        all_events = []
        for calendar_id in config.calendar_ids:
            try:
                result = (
                    service.events()
                    .list(
                        calendarId=calendar_id,
                        timeMin=time_min,
                        timeMax=time_max,
                        singleEvents=True,
                        orderBy="startTime",
                    )
                    .execute()
                )
                all_events.extend(_parse_event(e) for e in result.get("items", []))
            except Exception as exc:
                logger.warning("Could not fetch calendar %s: %s", calendar_id, exc)
        return sorted(all_events, key=_sort_key)
    except RuntimeError as exc:
        logger.warning("Calendar not available (not authenticated): %s", exc)
        return []
    except Exception as exc:
        logger.warning("Failed to fetch calendar events: %s", exc)
        return []


def get_todays_events() -> list[dict]:
    """Return today's calendar events sorted chronologically."""
    today = datetime.now(timezone.utc)
    time_min, time_max = _day_bounds(today)
    return _fetch_events(time_min, time_max)


def get_tomorrows_events() -> list[dict]:
    """Return tomorrow's calendar events sorted chronologically."""
    tomorrow = datetime.now(timezone.utc) + timedelta(days=1)
    time_min, time_max = _day_bounds(tomorrow)
    return _fetch_events(time_min, time_max)


def get_upcoming_events(days: int = 14) -> list[dict]:
    """Return all events in the next N days.

    Includes: events whose title/description contain deadline keywords, AND all-day events.
    Sorted chronologically.
    """
    now = datetime.now(timezone.utc)
    time_min = now.isoformat()
    time_max = (now + timedelta(days=days)).isoformat()
    all_events = _fetch_events(time_min, time_max)

    result = []
    for e in all_events:
        start = e.get("start_time", "")
        title = e.get("title", "")
        description = e.get("description") or ""

        # Include all-day events (start_time is a date string, not datetime)
        is_all_day = start and "T" not in start

        # Include events with deadline-like keywords
        has_keyword = any(
            kw in (title + " " + description).lower()
            for kw in DEADLINE_KEYWORDS
        )

        if is_all_day or has_keyword:
            result.append(e)

    return result


# STATUS: uncalled — needs wiring
# REASON: Creates a Google Calendar event; no router endpoint exposes it yet.
def create_event(
    title: str,
    start_datetime: datetime,
    end_datetime: datetime,
    description: str = "",
) -> dict:
    """Create a Google Calendar event and return the created event dict."""
    service = _build_service()
    body = {
        "summary": title,
        "description": description,
        "start": {"dateTime": start_datetime.isoformat(), "timeZone": "UTC"},
        "end": {"dateTime": end_datetime.isoformat(), "timeZone": "UTC"},
    }
    created = service.events().insert(calendarId=config.calendar_write_id, body=body).execute()
    return _parse_event(created)


# STATUS: uncalled — needs wiring
# REASON: Filters upcoming events by deadline keywords; no router endpoint exposes it yet.
def get_upcoming_deadlines(days_ahead: int = 14) -> list[dict]:
    """Return events in the next N days whose title/description contain deadline keywords."""
    now = datetime.now(timezone.utc)
    time_min = now.isoformat()
    time_max = (now + timedelta(days=days_ahead)).isoformat()
    all_events = _fetch_events(time_min, time_max)
    return [
        e
        for e in all_events
        if any(
            kw in (e["title"] + " " + (e["description"] or "")).lower()
            for kw in DEADLINE_KEYWORDS
        )
    ]
