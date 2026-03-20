import logging
import os
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow

from config import config

logger = logging.getLogger(__name__)

SCOPES = [
    "https://www.googleapis.com/auth/calendar",
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.compose",
    "https://www.googleapis.com/auth/drive.file",
    "https://www.googleapis.com/auth/drive.readonly",
]

TOKEN_PATH = Path(__file__).parent.parent / "token.json"

CLIENT_CONFIG = {
    "web": {
        "client_id": config.GOOGLE_CLIENT_ID,
        "client_secret": config.GOOGLE_CLIENT_SECRET,
        "auth_uri": "https://accounts.google.com/o/oauth2/auth",
        "token_uri": "https://oauth2.googleapis.com/token",
        "redirect_uris": [],
    }
}


def get_credentials() -> Credentials:
    """Load credentials from token.json, refreshing if expired. Raises if no valid token."""
    if not TOKEN_PATH.exists():
        raise RuntimeError("Not authenticated. Visit /auth/google/start to connect your Google account.")

    creds = Credentials.from_authorized_user_file(str(TOKEN_PATH), SCOPES)

    if creds.expired and creds.refresh_token:
        logger.info("Refreshing expired Google credentials")
        creds.refresh(Request())
        TOKEN_PATH.write_text(creds.to_json())

    if not creds.valid:
        raise RuntimeError("Google credentials are invalid. Re-authenticate via /auth/google/start.")

    return creds


# NOTE: OAuth state is stored in memory. If the server restarts between
# /auth/google/start and /auth/google/callback, the flow will fail with a
# "state mismatch" error. To fix: re-authenticate by visiting /auth/google/start.
# For a single-user localhost app this is acceptable.
# Holds in-progress flows keyed by OAuth state so the code_verifier survives
# the redirect. A plain dict is fine for a single-user localhost app.
_pending_flows: dict[str, Flow] = {}


def start_oauth_flow(redirect_uri: str) -> str:
    """Return the Google OAuth consent screen URL."""
    flow = Flow.from_client_config(CLIENT_CONFIG, scopes=SCOPES)
    flow.redirect_uri = redirect_uri
    auth_url, state = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true",
        prompt="consent",
    )
    _pending_flows[state] = flow
    return auth_url


def complete_oauth_flow(state: str, code: str) -> None:
    """Exchange auth code for credentials and save to token.json."""
    flow = _pending_flows.pop(state, None)
    if flow is None:
        raise RuntimeError("OAuth state not found — try starting the flow again.")
    flow.fetch_token(code=code)
    TOKEN_PATH.write_text(flow.credentials.to_json())
    logger.info("Google credentials saved to %s", TOKEN_PATH)
