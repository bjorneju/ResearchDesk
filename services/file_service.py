import hashlib
import json
import logging
import re
from datetime import datetime, timedelta
from pathlib import Path

from config import config

logger = logging.getLogger(__name__)

APP_DIR = Path(__file__).parent.parent.resolve()
PROJECTS_DIR = (APP_DIR / config.LOCAL_PROJECTS_DIR).resolve()
MEMORY_DIR = (APP_DIR / config.LOCAL_MEMORY_DIR).resolve()
TASKS_FILE = (APP_DIR / config.LOCAL_TASKS_FILE).resolve()
TASKS_DIR = TASKS_FILE.parent
TASK_STATE_FILE = (TASKS_DIR / "task_state.json").resolve()
HISTORY_DIR = (TASKS_DIR / "history").resolve()

BRIEFINGS_DIR = (MEMORY_DIR / "briefings").resolve()

_ALLOWED_ROOTS = (PROJECTS_DIR, MEMORY_DIR, TASKS_DIR)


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


# ---------------------------------------------------------------------------
# Structured task model — parser + sidecar + history
# ---------------------------------------------------------------------------

_URGENCY_MAP = {
    "today":      "urgent",
    "this week":  "this_week",
    "this month": "this_month",
    "backlog":    "someday",
    "done":       "done",
}


def _generate_task_id(title: str) -> str:
    """Stable 8-char hex ID derived from task title."""
    return hashlib.md5(title.strip().encode()).hexdigest()[:8]


def parse_master_tasks() -> list[dict]:
    """Parse master_tasks.md into a list of unified task dicts.

    Extracts: id, title, notes, project, urgency, due, estimate, done, status.
    Kanban/schedule fields default to None (filled in by get_tasks_unified).
    Skips annotation lines (⚠️, _(…)_ only, continuation indents).
    """
    content = read_master_tasks()
    if not content:
        return []

    tasks: list[dict] = []
    current_urgency = "someday"

    for line in content.splitlines():
        stripped = line.strip()

        # Section headers
        if stripped.startswith("## "):
            header = stripped[3:].strip()
            # Strip leading emoji/symbols
            header_clean = re.sub(r"^[^\w]+", "", header).strip().lower()
            current_urgency = _URGENCY_MAP.get(header_clean, current_urgency)
            continue
        if stripped.startswith("### "):
            continue  # subsection — inherit parent urgency

        # Skip annotation lines
        if not stripped.startswith("- ["):
            continue

        m = re.match(r"^- \[([x/\s])\]\s+(.+)$", stripped)
        if not m:
            continue

        status_char = m.group(1)
        rest = m.group(2)

        done = status_char == "x"
        if status_char == "/":
            md_status = "in_progress"
        elif done:
            md_status = "done"
        else:
            md_status = "unscheduled"

        # Due date: [due: YYYY-MM-DD]
        due = None
        dm = re.search(r"\[due:\s*(\d{4}-\d{2}-\d{2})\]", rest)
        if dm:
            due = dm.group(1)
            rest = (rest[: dm.start()] + rest[dm.end() :]).strip()

        # Estimate: ~Xmin or ~Xh or ~Xhr
        estimate = None
        em = re.search(r"~\d+(?:\.\d+)?(?:h|min)", rest)
        if em:
            estimate = em.group(0)
            rest = (rest[: em.start()] + rest[em.end() :]).strip()

        # Project: (@Name) or (Name) where Name is capitalised
        project = None
        pm = re.search(r"\(@([^)]+)\)", rest)
        if pm:
            project = pm.group(1).strip()
            rest = (rest[: pm.start()] + rest[pm.end() :]).strip()
        else:
            pm2 = re.search(r"\(([A-Z][^)]+)\)", rest)
            if pm2:
                project = pm2.group(1).strip()
                rest = (rest[: pm2.start()] + rest[pm2.end() :]).strip()

        # Notes: _(text)_ inline annotation
        notes = None
        nm = re.search(r"_\(([^)]+)\)_", rest)
        if nm:
            notes = nm.group(1).strip()
            rest = (rest[: nm.start()] + rest[nm.end() :]).strip()

        # Clean title: strip trailing " — completed …" for done tasks
        title = re.sub(r"\s*—\s*completed.*$", "", rest).strip()
        if not title:
            continue

        tasks.append({
            "id":             _generate_task_id(title),
            "title":          title,
            "notes":          notes,
            "project":        project,
            "urgency":        "done" if done else current_urgency,
            "due":            due,
            "estimate":       estimate,
            "done":           done,
            "type":           "task",
            "source":         "manual",
            "kanban_column":  None,
            "scheduled_start": None,
            "scheduled_end":   None,
            "scheduled_date":  None,
            "status":         md_status,
        })

    return tasks


def read_task_state() -> dict:
    """Read task sidecar JSON. Returns {"tasks": {}} if missing or corrupt."""
    if not TASK_STATE_FILE.exists():
        return {"tasks": {}}
    try:
        return json.loads(TASK_STATE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"tasks": {}}


def write_task_state(state: dict) -> None:
    """Persist task sidecar JSON."""
    TASK_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    TASK_STATE_FILE.write_text(
        json.dumps(state, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def delete_briefing_cache(date: str) -> bool:
    """Delete the cached briefing file for the given date. Returns True if deleted."""
    cache_file = BRIEFINGS_DIR / f"{date}.json"
    if cache_file.exists():
        cache_file.unlink()
        return True
    return False


def read_daily_log(date_str: str) -> str:
    """Read and return the content of memory/daily_logs/{date_str}.md, or '' if missing."""
    logs_dir = MEMORY_DIR / "daily_logs"
    log_file = logs_dir / f"{date_str}.md"
    if not log_file.exists():
        return ""
    return log_file.read_text(encoding="utf-8", errors="replace")


def list_daily_log_dates() -> list[str]:
    """Return sorted list of YYYY-MM-DD strings for all existing daily log files."""
    logs_dir = MEMORY_DIR / "daily_logs"
    if not logs_dir.exists():
        return []
    dates = []
    for f in logs_dir.iterdir():
        if f.suffix == ".md" and re.match(r"^\d{4}-\d{2}-\d{2}$", f.stem):
            dates.append(f.stem)
    return sorted(dates)


def patch_task_state(task_id: str, fields: dict) -> None:
    """Partially update one task's sidecar entry. Clears fields set to None."""
    _ALLOWED = {
        "kanban_column", "scheduled_start", "scheduled_end", "scheduled_date", "status",
        "times_scheduled", "time_spent_hours", "in_progress_since", "work_sessions",
    }
    state = read_task_state()
    entry = state.setdefault("tasks", {}).setdefault(task_id, {})
    for k, v in fields.items():
        if k in _ALLOWED:
            if v is None:
                entry.pop(k, None)
            else:
                entry[k] = v
    write_task_state(state)


def get_tasks_unified() -> list[dict]:
    """Parse master_tasks.md and merge with sidecar state.

    Also reconciles: removes sidecar entries for tasks that no longer exist.
    """
    tasks = parse_master_tasks()
    state = read_task_state()
    task_states: dict = state.get("tasks", {})

    # Orphan cleanup
    current_ids = {t["id"] for t in tasks}
    stale = [tid for tid in task_states if tid not in current_ids]
    if stale:
        for tid in stale:
            del task_states[tid]
        write_task_state(state)

    # Merge sidecar fields into task objects
    for task in tasks:
        s = task_states.get(task["id"], {})
        if s.get("kanban_column"):
            task["kanban_column"] = s["kanban_column"]
        if s.get("scheduled_start"):
            task["scheduled_start"] = s["scheduled_start"]
        if s.get("scheduled_end"):
            task["scheduled_end"] = s["scheduled_end"]
        if s.get("scheduled_date"):
            task["scheduled_date"] = s["scheduled_date"]
        if s.get("status"):
            task["status"] = s["status"]
        # Metrics fields — default to 0 / None / [] if absent
        task["times_scheduled"] = s.get("times_scheduled", 0)
        task["time_spent_hours"] = s.get("time_spent_hours", 0.0)
        task["in_progress_since"] = s.get("in_progress_since")
        task["work_sessions"] = s.get("work_sessions", [])

    return tasks


def get_tasks_with_due_dates() -> list[dict]:
    """Scan master_tasks.md for tasks with explicit due dates.

    Looks for patterns:  [due: YYYY-MM-DD]  or  due: YYYY-MM-DD  or  by YYYY-MM-DD.
    Returns list of {"task": title, "due_date": "YYYY-MM-DD"} dicts, sorted by due_date.
    Only returns incomplete tasks (skips done tasks).
    """
    content = read_master_tasks()
    if not content:
        return []

    results = []
    current_done_section = False

    for line in content.splitlines():
        stripped = line.strip()

        # Track done section to skip completed tasks
        if stripped.startswith("## "):
            header = stripped[3:].strip().lower()
            current_done_section = "done" in header
            continue

        if current_done_section:
            continue

        # Only look at task lines
        if not stripped.startswith("- ["):
            continue

        m = re.match(r"^- \[([x\s/])\]\s+(.+)$", stripped)
        if not m:
            continue

        status_char = m.group(1)
        if status_char == "x":
            continue  # skip completed tasks

        rest = m.group(2)

        # Find due date in various formats
        dm = re.search(r"\[due:\s*(\d{4}-\d{2}-\d{2})\]", rest)
        if not dm:
            dm = re.search(r"\bdue:\s*(\d{4}-\d{2}-\d{2})\b", rest)
        if not dm:
            dm = re.search(r"\bby\s+(\d{4}-\d{2}-\d{2})\b", rest)
        if not dm:
            dm = re.search(r"\bdeadline:\s*(\d{4}-\d{2}-\d{2})\b", rest)

        if not dm:
            continue

        due_date = dm.group(1)

        # Clean up task title: remove metadata tags
        title = rest
        title = re.sub(r"\[due:\s*\d{4}-\d{2}-\d{2}\]", "", title)
        title = re.sub(r"~\d+(?:\.\d+)?(?:h|min)", "", title)
        title = re.sub(r"\(@[^)]+\)", "", title)
        title = re.sub(r"\([A-Z][^)]+\)", "", title)
        title = re.sub(r"\s+", " ", title).strip()

        results.append({"task": title, "due_date": due_date})

    results.sort(key=lambda x: x["due_date"])
    return results


def log_scheduled_tasks(date_str: str) -> None:
    """Snapshot today's scheduled tasks to tasks/history/YYYY-MM-DD.json at EOD.

    Logged status rules:
    - kanban_column "done"        → "done"       (completed as planned)
    - kanban_column "inprogress"  → "in_progress" (started, not finished)
    - kanban_column "todo" / None → "skipped"     (scheduled but not touched)

    Only tasks with a scheduled_start on date_str are included.
    Unscheduled tasks (no scheduled_start) are omitted entirely.
    """
    tasks = get_tasks_unified()
    snapshot = []
    for t in tasks:
        if t.get("scheduled_date") != date_str or not t.get("scheduled_start"):
            continue
        col = t.get("kanban_column")
        if col == "done":
            eod_status = "done"
        elif col == "inprogress":
            eod_status = "in_progress"
        else:
            eod_status = "skipped"
        snapshot.append({
            "task_id":         t["id"],
            "title":           t["title"],
            "project":         t["project"],
            "urgency":         t["urgency"],
            "estimate":        t["estimate"],
            "scheduled_start": t["scheduled_start"],
            "scheduled_end":   t["scheduled_end"],
            "eod_status":      eod_status,
            "date":            date_str,
        })
    HISTORY_DIR.mkdir(parents=True, exist_ok=True)
    history_file = HISTORY_DIR / f"{date_str}.json"
    history_file.write_text(
        json.dumps(snapshot, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
