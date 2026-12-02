"""Runtime configuration. Credentials are supplied by the operator."""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env.local", override=False)


@dataclass(frozen=True)
class Settings:
    database_path: Path
    admin_username: str
    admin_password: str
    cookie_secure: bool = False
    session_days: int = 7
    allowed_origins: tuple[str, ...] = ()


def get_settings() -> Settings:
    password = os.getenv("ADMIN_PASSWORD", "")
    if not password:
        raise RuntimeError("ADMIN_PASSWORD is required. Configure the project .env.local or environment.")
    database = Path(os.getenv("DB_PATH", os.getenv("DATABASE_PATH", "data/paperloom.sqlite3")))
    if not database.is_absolute():
        database = PROJECT_ROOT / database
    return Settings(
        database_path=database,
        admin_username=os.getenv("ADMIN_USERNAME", "admin"),
        admin_password=password,
        cookie_secure=os.getenv("COOKIE_SECURE", "false").lower() == "true",
        allowed_origins=tuple(value.strip().rstrip("/") for value in os.getenv("ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8091,http://127.0.0.1:8091").split(",") if value.strip()),
    )
