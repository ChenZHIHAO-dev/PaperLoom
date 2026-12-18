"""显式轮换管理员凭据：python -m app.auth.reset_password。

读取运行环境配置，更新密码哈希并撤销该账户的会话；输出不包含密码。
"""

from ..db import connect, initialize
from ..security import hash_password
from ..settings import Settings, get_settings


def reset_administrator(settings: Settings) -> None:
    """显式更新指定管理员的密码哈希，并撤销其全部已有会话。"""
    initialize(settings)
    with connect(settings.database_path) as db:
        user = db.execute("SELECT id FROM users WHERE username=? AND role='admin'", (settings.admin_username,)).fetchone()
        if user is None:
            raise RuntimeError("The configured account is not an administrator.")
        db.execute("UPDATE users SET password_hash=? WHERE id=?", (hash_password(settings.admin_password), user["id"]))
        # 密码轮换同时使旧 cookie 失效，账户无需等待会话自然过期。
        db.execute("DELETE FROM sessions WHERE user_id=?", (user["id"],))


if __name__ == "__main__":
    reset_administrator(get_settings())
    print("Administrator credentials updated. Existing sessions revoked.")
