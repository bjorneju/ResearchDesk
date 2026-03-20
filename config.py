from dataclasses import dataclass, field
from dotenv import load_dotenv
import os

load_dotenv()


@dataclass
class Config:
    ANTHROPIC_API_KEY: str = field(default_factory=lambda: os.getenv("ANTHROPIC_API_KEY", ""))
    GOOGLE_CLIENT_ID: str = field(default_factory=lambda: os.getenv("GOOGLE_CLIENT_ID", ""))
    GOOGLE_CLIENT_SECRET: str = field(default_factory=lambda: os.getenv("GOOGLE_CLIENT_SECRET", ""))
    LOCAL_PROJECTS_DIR: str = field(default_factory=lambda: os.getenv("LOCAL_PROJECTS_DIR", "./projects"))
    LOCAL_MEMORY_DIR: str = field(default_factory=lambda: os.getenv("LOCAL_MEMORY_DIR", "./memory"))
    LOCAL_TASKS_FILE: str = field(default_factory=lambda: os.getenv("LOCAL_TASKS_FILE", "./tasks/master_tasks.md"))
    APP_PORT: int = field(default_factory=lambda: int(os.getenv("APP_PORT", "8000")))
    GOOGLE_CALENDAR_ID: str = field(default_factory=lambda: os.getenv("GOOGLE_CALENDAR_ID", "primary"))
    # Comma-separated list of calendar IDs to read from.
    # Takes priority over GOOGLE_CALENDAR_ID if set.
    GOOGLE_CALENDAR_IDS: str = field(default_factory=lambda: os.getenv("GOOGLE_CALENDAR_IDS", ""))
    GOOGLE_DRIVE_READ_FOLDER_IDS: str = field(default_factory=lambda: os.getenv("GOOGLE_DRIVE_READ_FOLDER_IDS", ""))
    GOOGLE_DRIVE_WRITE_FOLDER_ID: str = field(default_factory=lambda: os.getenv("GOOGLE_DRIVE_WRITE_FOLDER_ID", ""))
    OPENAI_API_KEY: str = field(default_factory=lambda: os.getenv("OPENAI_API_KEY", ""))
    VOICE_LOGS_DIR: str = field(default_factory=lambda: os.getenv("VOICE_LOGS_DIR", "./memory/voice_logs"))
    VOICE_INBOX_FOLDER_NAME: str = "voice_inbox"
    VOICE_UPLOAD_TOKEN_FILE: str = "./memory/voice_upload_token.json"

    @property
    def calendar_ids(self) -> list[str]:
        """
        Returns the list of calendar IDs to read from.
        Uses GOOGLE_CALENDAR_IDS (plural) if set, falls back to GOOGLE_CALENDAR_ID (singular).
        Always returns at least ["primary"] so the app works unconfigured.
        """
        if self.GOOGLE_CALENDAR_IDS:
            return [cid.strip() for cid in self.GOOGLE_CALENDAR_IDS.split(",") if cid.strip()]
        if self.GOOGLE_CALENDAR_ID:
            return [self.GOOGLE_CALENDAR_ID]
        return ["primary"]

    @property
    def calendar_write_id(self) -> str:
        """
        Returns the calendar ID to write new events to.
        Always uses GOOGLE_CALENDAR_ID (singular) for writes — one target only.
        Falls back to "primary" if not set.
        """
        return self.GOOGLE_CALENDAR_ID or "primary"

    @property
    def drive_read_folder_ids(self) -> list[str]:
        """Returns list of Drive folder IDs to read from. Empty list if not configured."""
        if not self.GOOGLE_DRIVE_READ_FOLDER_IDS:
            return []
        return [fid.strip() for fid in self.GOOGLE_DRIVE_READ_FOLDER_IDS.split(",") if fid.strip()]


config = Config()
