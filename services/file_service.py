import logging
from datetime import datetime, timedelta
from pathlib import Path

from config import config

logger = logging.getLogger(__name__)

APP_DIR = Path(__file__).parent.parent.resolve()
PROJECTS_DIR = (APP_DIR / config.LOCAL_PROJECTS_DIR).resolve()
MEMORY_DIR = (APP_DIR / config.LOCAL_MEMORY_DIR).resolve()
TASKS_FILE = (APP_DIR / config.LOCAL_TASKS_FILE).resolve()

_ALLOWED_ROOTS = (PROJECTS_DIR, MEMORY_DIR, TASKS_FILE.parent)


def _safe_resolve(path: Path) -> Path:
    """Resolve path and raise ValueError if it escapes all allowed directories."""
    resolved = path.resolve()
    if not any(
        str(resolved).startswith(str(root)) for root in _ALLOWED_ROOTS
    ):
        raise ValueError(
            f"Access denied: '{path}' resolves outside allowed directories."
        )
    return resolved


# ---------------------------------------------------------------------------
# Project files
# ---------------------------------------------------------------------------

def list_project_files() -> list[dict]:
    """Return .md, .txt, .pdf files directly inside the projects/ directory."""
    if not PROJECTS_DIR.exists():
        return []
    results = []
    for f in PROJECTS_DIR.iterdir():
        if f.is_file() and f.suffix.lower() in {".md", ".txt", ".pdf"}:
            stat = f.stat()
            results.append(
                {
                    "filename": f.name,
                    "path": str(f),
                    "size_kb": round(stat.st_size / 1024, 2),
                    "modified_date": datetime.fromtimestamp(stat.st_mtime).isoformat(),
                }
            )
    return results


def read_file(filepath: str) -> str:
    """Read and return text file contents (max 50,000 chars). Path must be within allowed dirs."""
    path = _safe_resolve(Path(filepath))
    return path.read_text(encoding="utf-8", errors="replace")[:50_000]


def read_project_files_summary() -> str:
    """Return a combined summary of all .md files in projects/, each truncated to 2000 chars."""
    if not PROJECTS_DIR.exists():
        return "No projects directory found."

    parts = []
    total = 0
    max_total = 10_000
    per_file = 2_000

    for f in sorted(PROJECTS_DIR.glob("*.md")):
        if total >= max_total:
            break
        content = f.read_text(encoding="utf-8", errors="replace")[:per_file]
        chunk = f"### {f.name}\n{content}"
        remaining = max_total - total
        parts.append(chunk[:remaining])
        total += len(chunk)

    return "\n\n".join(parts) if parts else "No .md files found in projects/."


# ---------------------------------------------------------------------------
# Memory files
# ---------------------------------------------------------------------------

def read_memory_file(filename: str) -> str:
    """Read a file from the memory/ directory."""
    path = _safe_resolve(MEMORY_DIR / filename)
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8", errors="replace")


def write_memory_file(filename: str, content: str) -> None:
    """Write content to a file in the memory/ directory."""
    path = _safe_resolve(MEMORY_DIR / filename)
    MEMORY_DIR.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


# ---------------------------------------------------------------------------
# Daily logs
# ---------------------------------------------------------------------------

def append_to_daily_log(content: str) -> None:
    """Append timestamped content to memory/daily_logs/YYYY-MM-DD.md."""
    logs_dir = _safe_resolve(MEMORY_DIR / "daily_logs")
    logs_dir.mkdir(parents=True, exist_ok=True)
    today = datetime.now().strftime("%Y-%m-%d")
    log_file = logs_dir / f"{today}.md"
    timestamp = datetime.now().strftime("%H:%M:%S")
    entry = f"\n## {timestamp}\n{content}\n"
    with open(log_file, "a", encoding="utf-8") as fh:
        fh.write(entry)


def read_recent_daily_logs(days: int = 3) -> str:
    """Return combined content of the last N daily log files."""
    logs_dir = MEMORY_DIR / "daily_logs"
    if not logs_dir.exists():
        return "No daily logs found."

    parts = []
    today = datetime.now().date()
    for i in range(days):
        date_str = (today - timedelta(days=i)).strftime("%Y-%m-%d")
        log_file = logs_dir / f"{date_str}.md"
        if log_file.exists():
            text = log_file.read_text(encoding="utf-8", errors="replace")
            parts.append(f"# {date_str}\n{text}")

    return "\n\n---\n\n".join(parts) if parts else "No recent daily logs found."


# ---------------------------------------------------------------------------
# Master tasks
# ---------------------------------------------------------------------------

def read_master_tasks() -> str:
    """Read and return the contents of tasks/master_tasks.md."""
    if not TASKS_FILE.exists():
        return ""
    return TASKS_FILE.read_text(encoding="utf-8", errors="replace")


def write_master_tasks(content: str) -> None:
    """Overwrite tasks/master_tasks.md with new content."""
    _safe_resolve(TASKS_FILE)  # security check
    TASKS_FILE.parent.mkdir(parents=True, exist_ok=True)
    TASKS_FILE.write_text(content, encoding="utf-8")
