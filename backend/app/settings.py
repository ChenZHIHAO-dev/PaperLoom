"""从运行环境读取后端配置；管理员凭据由部署者提供。"""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
# 显式运行环境优先于本地文件，容器可直接通过 environment/env_file 注入。
load_dotenv(PROJECT_ROOT / ".env.local", override=False)


@dataclass(frozen=True)
class Settings:
    """一次应用实例使用的配置；相对数据库路径会按项目根目录解析。"""
    database_path: Path
    admin_username: str
    admin_password: str
    cookie_secure: bool = False
    session_days: int = 7
    allowed_origins: tuple[str, ...] = ()
    analysis_enabled: bool = False
    analysis_api_base_url: str = ""
    analysis_api_key: str = ""
    analysis_model: str = ""
    analysis_timeout_seconds: int = 900
    analysis_max_output_tokens: int | None = None
    analysis_daily_requests: int = 20
    analysis_max_chars: int | None = None
    analysis_stream: bool = False
    analysis_owner_id: int | None = None
    analysis_thinking: bool | None = None
    analysis_json_mode: str | None = None
    analysis_output_token_parameter: str = 'max_completion_tokens'
    analysis_proxy_url: str = ''
    # Direct/legacy Settings are text-only; personal UI profiles choose this
    # explicitly and snapshot it with each new material task.
    analysis_read_paper_figures: bool = False
    registration_open: bool = True
    analysis_public_network_only: bool = False


def get_settings() -> Settings:
    """读取必需的管理员配置和可选运行参数，缺少密码时拒绝启动。"""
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
        registration_open=os.getenv("REGISTRATION_OPEN", "true").strip().lower() in {"true", "1", "yes", "on"},
        allowed_origins=tuple(value.strip().rstrip("/") for value in os.getenv("ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8091,http://127.0.0.1:8091").split(",") if value.strip()),
    )
