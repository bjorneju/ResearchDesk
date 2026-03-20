import json
import logging
from datetime import datetime, timedelta
from pathlib import Path

from config import config

logger = logging.getLogger(__name__)

APP_DIR = Path(__file__).parent.parent.resolve()
PROJECTS_DIR = (APP_DIR / config.LOCAL_PROJECTS_DIR).resolve()
MEMORY_DIR = (APP_DIR / config.LOCAL_MEMORY_DIR).resolve()
TASKS_FILE = (APP_DIR / config.LOCAL_TASKS_FILE).resolve()

BRIEFINGS_DIR = (MEMORY_DIR / "briefings").resolve()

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
    """Return .md, .txt, .pdf, .docx, .xlsx, .doc files directly inside the projects/ directory."""
    if not PROJECTS_DIR.exists():
        return []
    results = []
    for f in PROJECTS_DIR.iterdir():
        if f.is_file() and f.suffix.lower() in {".md", ".txt", ".pdf", ".docx", ".xlsx", ".doc"}:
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


# STATUS: uncalled — needs wiring
# REASON: Reads any allowed file by path; no router endpoint exposes it yet.
def read_file(filepath: str) -> str:
    """Read and return text file contents (max 50,000 chars). Path must be within allowed dirs."""
    path = _safe_resolve(Path(filepath))
    return path.read_text(encoding="utf-8", errors="replace")[:50_000]


def read_project_files_summary() -> str:
    """Return combined content of _brief.md files from project subfolders, each truncated to 2000 chars."""
    if not PROJECTS_DIR.exists():
        return "No projects directory found."

    parts = []
    total = 0
    max_total = 10_000
    per_file = 2_000

    for project_dir in sorted(PROJECTS_DIR.iterdir()):
        if not project_dir.is_dir():
            continue
        brief = project_dir / "_brief.md"
        if not brief.exists():
            continue
        if total >= max_total:
            break
        content = brief.read_text(encoding="utf-8", errors="replace")[:per_file]
        chunk = f"### {project_dir.name}\n{content}"
        remaining = max_total - total
        parts.append(chunk[:remaining])
        total += len(chunk)

    return "\n\n".join(parts) if parts else "No project briefs found. Generate briefs from the Settings panel."


def list_project_subdirs() -> list[dict]:
    """Return metadata for each subfolder of projects/."""
    if not PROJECTS_DIR.exists():
        return []
    results = []
    for project_dir in sorted(PROJECTS_DIR.iterdir()):
        if not project_dir.is_dir():
            continue
        brief = project_dir / "_brief.md"
        source_files = [
            f.name for f in project_dir.iterdir()
            if f.is_file() and f.suffix.lower() in {".md", ".txt", ".pdf", ".docx", ".xlsx", ".doc"}
            and f.name != "_brief.md"
        ]
        has_brief = brief.exists()
        brief_date = None
        brief_outdated = False
        if has_brief:
            brief_mtime = brief.stat().st_mtime
            brief_date = datetime.fromtimestamp(brief_mtime).strftime("%Y-%m-%d")
            source_mtimes = [
                (project_dir / n).stat().st_mtime
                for n in source_files
                if (project_dir / n).exists()
            ]
            if source_mtimes and max(source_mtimes) > brief_mtime:
                brief_outdated = True
        results.append({
            "name": project_dir.name,
            "has_brief": has_brief,
            "brief_date": brief_date,
            "brief_outdated": brief_outdated,
            "source_files": source_files,
        })
    return results


def read_pdf(filepath: str) -> str:
    """
    Extract text from a PDF file using pymupdf.

    Handles:
    - Standard text PDFs (protocols, manuscripts, grant applications)
    - Multi-page documents (all pages concatenated)
    - PDFs with complex layouts (columns, headers, footnotes)

    Does NOT handle:
    - Scanned/image-only PDFs (returns a clear warning message)
    - Password-protected PDFs (returns a clear warning message)
    - Embedded images within PDFs (images are silently skipped, text is extracted)
    """
    try:
        import fitz  # pymupdf
        doc = fitz.open(filepath)

        if doc.is_encrypted:
            return f"[PDF: {Path(filepath).name} — password protected, cannot extract text]"

        pages_text = []
        for page in doc:
            text = page.get_text()
            if text.strip():
                pages_text.append(text)

        full_text = "\n".join(pages_text)

        if len(full_text.strip()) < 50:
            return (
                f"[PDF: {Path(filepath).name} — appears to be a scanned image or "
                f"contains no extractable text. Convert to text-based PDF or copy "
                f"content into a .md or .txt file for ResearchDesk to read it.]"
            )

        return full_text

    except Exception as e:
        return f"[PDF: {Path(filepath).name} — could not be read: {str(e)}]"


def read_docx(filepath: str) -> str:
    """Extract text from a .docx file using python-docx."""
    try:
        from docx import Document
        doc = Document(filepath)
        return "\n".join(p.text for p in doc.paragraphs if p.text.strip())
    except Exception as e:
        return f"[DOCX: {Path(filepath).name} — could not be read: {str(e)}]"


def read_xlsx(filepath: str) -> str:
    """Extract cell values from a .xlsx file using openpyxl, sheet by sheet."""
    try:
        import openpyxl
        wb = openpyxl.load_workbook(filepath, read_only=True, data_only=True)
        parts = []
        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            rows = []
            for row in ws.iter_rows(values_only=True):
                row_text = "\t".join(str(c) if c is not None else "" for c in row)
                if row_text.strip():
                    rows.append(row_text)
            if rows:
                parts.append(f"### Sheet: {sheet_name}\n" + "\n".join(rows))
        return "\n\n".join(parts) if parts else f"[XLSX: {Path(filepath).name} — empty]"
    except Exception as e:
        return f"[XLSX: {Path(filepath).name} — could not be read: {str(e)}]"


def read_doc_legacy(filepath: str) -> str:
    """
    Handler for legacy .doc files (pre-2007 Word format).

    Full .doc parsing requires LibreOffice on Windows, which is a heavy
    dependency. Instead, we return a clear message instructing the user
    to convert the file. This is preferable to silent skipping.

    To convert: open the file in Word and Save As → .docx
    """
    filename = Path(filepath).name
    return (
        f"[DOC: {filename} — legacy Word format (.doc) cannot be parsed directly. "
        f"To include this file in ResearchDesk context: open it in Microsoft Word "
        f"and save as .docx (File → Save As → Word Document (.docx)), then replace "
        f"this file with the .docx version.]"
    )


def read_project_source_files(project_name: str) -> tuple[str, list[str], list[str]]:
    """Read source files from projects/{project_name}/, excluding _brief.md.

    Supported extensions:
    - .md, .txt  → plain text
    - .docx      → read_docx()
    - .xlsx      → read_xlsx()
    - .pdf       → read_pdf()
    - .doc       → read_doc_legacy() (conversion message)
    - everything else → skipped silently

    Returns (combined_text, sources_read, sources_skipped).
    Caps: 8000 chars/file, 24000 total.
    """
    if "/" in project_name or "\\" in project_name or ".." in project_name:
        raise ValueError(f"Invalid project name: '{project_name}'")
    project_dir = _safe_resolve(PROJECTS_DIR / project_name)
    if not project_dir.is_dir():
        raise ValueError(f"Project directory not found: '{project_name}'")

    _SUPPORTED = {".md", ".txt", ".docx", ".xlsx", ".pdf", ".doc"}

    parts = []
    sources_read: list[str] = []
    sources_skipped: list[str] = []
    total = 0
    max_total = 24_000
    per_file = 8_000

    for f in sorted(project_dir.iterdir()):
        if not f.is_file() or f.name == "_brief.md":
            continue
        ext = f.suffix.lower()
        if ext not in _SUPPORTED:
            continue
        if total >= max_total:
            break

        if ext in {".md", ".txt"}:
            content = f.read_text(encoding="utf-8", errors="replace")[:per_file]
        elif ext == ".pdf":
            content = read_pdf(str(f))[:per_file]
        elif ext == ".docx":
            content = read_docx(str(f))[:per_file]
        elif ext == ".xlsx":
            content = read_xlsx(str(f))[:per_file]
        elif ext == ".doc":
            content = read_doc_legacy(str(f))

        chunk = f"=== {f.name} ===\n{content}"
        remaining = max_total - total
        parts.append(chunk[:remaining])
        total += len(chunk)
        sources_read.append(f.name)

    combined = "\n\n".join(parts)
    return combined, sources_read, sources_skipped


def write_project_brief(project_name: str, content: str) -> None:
    """Write content to projects/{project_name}/_brief.md."""
    if "/" in project_name or "\\" in project_name or ".." in project_name:
        raise ValueError(f"Invalid project name: '{project_name}'")
    project_dir = _safe_resolve(PROJECTS_DIR / project_name)
    if not project_dir.is_dir():
        raise ValueError(f"Project directory not found: '{project_name}'")
    brief_path = _safe_resolve(project_dir / "_brief.md")
    brief_path.write_text(content, encoding="utf-8")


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
# Briefing cache
# ---------------------------------------------------------------------------

def load_cached_briefing(date: str) -> dict | None:
    """Load a cached briefing from memory/briefings/YYYY-MM-DD.json.
    Returns parsed dict or None if not found or malformed."""
    cache_file = BRIEFINGS_DIR / f"{date}.json"
    if not cache_file.exists():
        return None
    try:
        return json.loads(cache_file.read_text(encoding="utf-8"))
    except Exception:
        return None


def save_briefing_cache(date: str, briefing_data: dict) -> None:
    """Write briefing data to memory/briefings/YYYY-MM-DD.json, overwriting if it exists."""
    BRIEFINGS_DIR.mkdir(parents=True, exist_ok=True)
    cache_file = BRIEFINGS_DIR / f"{date}.json"
    cache_file.write_text(
        json.dumps(briefing_data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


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


def read_daily_log_list(days: int = 7) -> list[str]:
    """Return a list of daily log contents (one entry per day) for the last N days."""
    logs_dir = MEMORY_DIR / "daily_logs"
    if not logs_dir.exists():
        return []
    today = datetime.now().date()
    entries = []
    for i in range(days):
        date_str = (today - timedelta(days=i)).strftime("%Y-%m-%d")
        log_file = logs_dir / f"{date_str}.md"
        if log_file.exists():
            text = log_file.read_text(encoding="utf-8", errors="replace")
            entries.append(f"# {date_str}\n{text}")
    return entries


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


def append_voice_tasks_to_master(tasks: list[dict]) -> int:
    """
    Appends extracted voice tasks to master_tasks.md.
    Only adds tasks that don't already exist (checks by title similarity).
    Returns count of tasks actually added.
    """
    if not tasks:
        return 0

    current = read_master_tasks()
    added = 0

    for task in tasks:
        title = task.get("title", "").strip()
        if not title:
            continue
        # Simple duplicate check — skip if title already appears in task list
        if title.lower() in current.lower():
            continue

        estimate = task.get("estimate", "~60min")
        project = task.get("project", "")
        priority = task.get("priority", "this_week")
        source = task.get("source", "")

        # Format task line
        tag = f" ({project})" if project else ""
        source_note = f"  _(from voice log: {source[:80]})_" if source else ""
        line = f"- [ ] {title} {estimate}{tag}"

        # Determine which section to add to
        section_map = {
            "urgent": "## 🔴 URGENT",
            "this_week": "## 🟡 THIS WEEK",
            "this_month": "## 🟢 THIS MONTH",
            "someday": "## ⚪ SOMEDAY",
        }
        section = section_map.get(priority, "## 🟡 THIS WEEK")

        # Insert after the section header
        if section in current:
            current = current.replace(
                section + "\n",
                section + "\n" + line + "\n" + (source_note + "\n" if source_note else ""),
                1
            )
            added += 1
        else:
            # Section not found — append to end
            current += f"\n{line}\n"
            added += 1

    if added > 0:
        write_master_tasks(current)

    return added
