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
    analysis_timeout_seconds: int = 45
    analysis_max_output_tokens: int | None = None
    analysis_daily_requests: int = 20
    analysis_max_chars: int | None = None
    analysis_bilingual: bool = True
    analysis_auto_review: bool = False
    analysis_stream: bool = False
    analysis_workflow: str = 'narrative'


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
        allowed_origins=tuple(value.strip().rstrip("/") for value in os.getenv("ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8091,http://127.0.0.1:8091").split(",") if value.strip()),
        analysis_enabled=os.getenv('ANALYSIS_ENABLED', 'false').lower() == 'true',
        analysis_api_base_url=os.getenv('ANALYSIS_API_BASE_URL', '').strip(),
        analysis_api_key=os.getenv('ANALYSIS_API_KEY', '').strip(),
        analysis_model=os.getenv('ANALYSIS_MODEL', '').strip(),
        analysis_timeout_seconds=max(5, min(3600, int(os.getenv('ANALYSIS_TIMEOUT_SECONDS', '45')))),
        analysis_max_output_tokens=_optional_limit('ANALYSIS_MAX_OUTPUT_TOKENS', 8000),
        analysis_daily_requests=max(1, min(1000, int(os.getenv('ANALYSIS_DAILY_REQUESTS', '20')))),
        analysis_max_chars=_optional_limit('ANALYSIS_MAX_CHARS', 50000),
        analysis_bilingual=os.getenv('ANALYSIS_BILINGUAL', 'true').lower() == 'true',
        analysis_auto_review=os.getenv('ANALYSIS_AUTO_REVIEW', 'false').lower() == 'true',
        analysis_stream=os.getenv('ANALYSIS_STREAM', 'false').lower() == 'true',
        analysis_workflow=_analysis_workflow(),
    )


def _analysis_workflow():
    value = os.getenv('ANALYSIS_WORKFLOW', 'narrative').strip()
    if value not in {'narrative', 'legacy_review'}:
        raise ValueError('ANALYSIS_WORKFLOW must be narrative or legacy_review.')
    return value


def _optional_limit(name, maximum):
    raw = os.getenv(name, '').strip()
    if not raw or raw == '0':
        return None
    value = int(raw)
    if value < 0:
        raise ValueError(name + ' must be non-negative or empty.')
    return min(maximum, max(1, value))
