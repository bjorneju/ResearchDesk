import logging

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse

from services.google_auth import complete_oauth_flow, get_credentials, start_oauth_flow

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["auth"])


def _callback_uri(request: Request) -> str:
    return str(request.base_url).rstrip("/") + "/auth/google/callback"


@router.get("/google/start")
async def google_start(request: Request):
    """Redirect the browser to Google's OAuth consent screen."""
    url = start_oauth_flow(redirect_uri=_callback_uri(request))
    return RedirectResponse(url)


@router.get("/google/callback")
async def google_callback(request: Request, code: str, state: str):
    """Handle OAuth redirect, save token, then send user to the dashboard."""
    complete_oauth_flow(state=state, code=code)
    return RedirectResponse("/")


@router.get("/status")
async def auth_status():
    """Return whether a valid Google token exists and, if so, the account email."""
    try:
        creds = get_credentials()
        email = None
        if creds.token:
            # Parse email from id_token if present, otherwise leave null
            import google.auth.transport.requests
            import google.oauth2.id_token

            try:
                id_info = google.oauth2.id_token.verify_oauth2_token(
                    creds.id_token,
                    google.auth.transport.requests.Request(),
                )
                email = id_info.get("email")
            except Exception:
                pass  # id_token not always present; that's fine
        return {"authenticated": True, "email": email}
    except RuntimeError:
        return {"authenticated": False, "email": None}
