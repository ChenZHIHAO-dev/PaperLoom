"""Explicit credential rotation: python -m app.auth.reset_password.

Reads credentials from environment/.env.local. Never prints the password.
"""

from ..db import connect, initialize
from ..security import hash_password
from ..settings import Settings, get_settings


def reset_administrator(settings: Settings) -> None:
    initialize(settings)
    with connect(settings.database_path) as db:
        user = db.execute("SELECT id FROM users WHERE username=?", (settings.admin_username,)).fetchone()
        db.execute("UPDATE users SET password_hash=? WHERE id=?", (hash_password(settings.admin_password), user["id"]))
        db.execute("DELETE FROM sessions WHERE user_id=?", (user["id"],))


if __name__ == "__main__":
    reset_administrator(get_settings())
    print("Administrator credentials updated. Existing sessions revoked.")
