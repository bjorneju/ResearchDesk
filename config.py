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


config = Config()
