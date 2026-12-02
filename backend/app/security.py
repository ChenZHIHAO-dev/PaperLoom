"""密码和会话 token 的哈希原语，供鉴权模块复用。"""

import hashlib
import hmac
import secrets


def hash_password(password: str) -> str:
    """用随机 salt 和 PBKDF2-SHA256 生成含算法、轮数的存储字符串。"""
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 310_000)
    return f"pbkdf2_sha256$310000${salt}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    """按存储参数重算哈希并比较摘要；无效格式直接返回 False。"""
    try:
        algorithm, rounds, salt, expected = stored.split("$")
        if algorithm != "pbkdf2_sha256":
            return False
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(rounds))
        return hmac.compare_digest(actual.hex(), expected)
    except (ValueError, TypeError):
        return False


def session_hash(token: str) -> str:
    """生成会话查询键，数据库保存该摘要而非 cookie 中的原 token。"""
    return hashlib.sha256(token.encode()).hexdigest()
