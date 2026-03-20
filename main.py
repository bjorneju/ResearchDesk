import logging
import os
import subprocess
import sys
from pathlib import Path

from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from config import config
from routers import auth, briefing, chat, voice

logger = logging.getLogger(__name__)

app = FastAPI(title="ResearchDesk", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:8000", "http://127.0.0.1:8000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/static", StaticFiles(directory="frontend"), name="static")

app.include_router(auth.router)
app.include_router(briefing.router)
app.include_router(chat.router)
app.include_router(voice.router)


# ---------------------------------------------------------------------------
# Startup checks
# ---------------------------------------------------------------------------

@app.on_event("startup")
async def startup_checks() -> None:
    """Log warnings for missing config at startup — does not block."""
    issues = []

    env_path = Path(".env")
    if not env_path.exists():
        issues.append(".env file not found — copy .env.example to .env and fill in your keys")

    if not config.ANTHROPIC_API_KEY:
        issues.append("ANTHROPIC_API_KEY is not set — briefing and chat will not work")

    token_path = Path("token.json")
    if not token_path.exists():
        issues.append(
            "token.json not found — Google auth not completed yet "
            "(visit /auth/google/start to connect)"
        )

    if issues:
        logger.warning("ResearchDesk startup warnings:")
        for issue in issues:
            logger.warning("  • %s", issue)
    else:
        logger.info("ResearchDesk startup: all checks passed")


# ---------------------------------------------------------------------------
# Health / status
# ---------------------------------------------------------------------------

@app.get("/api/health")
async def health_check():
    return {"status": "ok", "version": "0.1.0"}


@app.get("/api/status")
async def system_status():
    """Full system health check used by the settings panel."""
    anthropic_ok  = bool(config.ANTHROPIC_API_KEY)
    google_auth   = Path("token.json").exists()
    memory_files  = (
        Path(config.LOCAL_MEMORY_DIR).exists()
        and (Path(config.LOCAL_MEMORY_DIR) / "long_term.md").exists()
    )
    projects_dir  = Path(config.LOCAL_PROJECTS_DIR).exists()

    return {
        "anthropic":    anthropic_ok,
        "google_auth":  google_auth,
        "memory_files": memory_files,
        "projects_dir": projects_dir,
    }


# ---------------------------------------------------------------------------
# Folder opener (Windows Explorer)
# ---------------------------------------------------------------------------

_ALLOWED_FOLDERS = {"memory", "projects", "tasks"}

@app.get("/api/open-folder")
async def open_folder(path: str = Query(..., description="Folder key: memory | projects | tasks")):
    """Open a local folder in Windows Explorer. 'path' must be one of the allowed keys."""
    if path not in _ALLOWED_FOLDERS:
        return JSONResponse(
            status_code=400,
            content={"error": f"Unknown folder '{path}'. Allowed: {', '.join(_ALLOWED_FOLDERS)}"},
        )

    folder_map = {
        "memory":   config.LOCAL_MEMORY_DIR,
        "projects": config.LOCAL_PROJECTS_DIR,
        "tasks":    str(Path(config.LOCAL_TASKS_FILE).parent),
    }

    abs_path = Path(folder_map[path]).resolve()

    if not abs_path.exists():
        return JSONResponse(status_code=404, content={"error": f"Folder does not exist: {abs_path}"})

    try:
        if sys.platform == "win32":
            subprocess.Popen(["explorer", str(abs_path)])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(abs_path)])
        else:
            subprocess.Popen(["xdg-open", str(abs_path)])
        return {"opened": str(abs_path)}
    except Exception as exc:
        logger.error("open_folder failed: %s", exc)
        return JSONResponse(status_code=500, content={"error": str(exc)})


# ---------------------------------------------------------------------------
# Frontend
# ---------------------------------------------------------------------------

@app.get("/")
async def serve_frontend():
    return FileResponse("frontend/index.html")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=config.APP_PORT, reload=True)
