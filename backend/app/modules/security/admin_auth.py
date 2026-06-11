"""管理员认证安全工具。

本模块落实 P4.1 的口令与会话基础能力：
- 管理员口令只使用 argon2 哈希。
- 管理员会话明文只返回给调用方一次，服务端只保存 SHA-256 哈希。
"""

from __future__ import annotations

import logging
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, VerificationError

from app.modules.security.hashing import hash_credential


logger = logging.getLogger(__name__)
password_hasher = PasswordHasher()


def hash_admin_password(password: str) -> str:
    """使用 argon2 生成管理员口令哈希。"""

    logger.info("生成管理员口令哈希，意图=确保 admins 表不保存明文口令")
    return password_hasher.hash(password)


def verify_admin_password(password_hash: str, password: str) -> bool:
    """校验管理员口令。"""

    logger.info("校验管理员口令，意图=只比较 argon2 哈希而不保存明文")
    try:
        return password_hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError):
        return False


def admin_password_needs_rehash(password_hash: str) -> bool:
    """判断管理员口令哈希是否需要升级参数。"""

    logger.info("检查管理员口令哈希参数，意图=为后续透明升级哈希参数预留入口")
    return password_hasher.check_needs_rehash(password_hash)


def generate_admin_session_token() -> str:
    """生成管理员会话明文令牌。"""

    logger.info("生成管理员会话令牌，意图=签发浏览器会话且仅返回明文一次")
    return secrets.token_urlsafe(32)


def hash_admin_session_token(session_token: str) -> str:
    """生成管理员会话令牌哈希。"""

    logger.info("计算管理员会话哈希，意图=服务端仅保存会话摘要")
    return hash_credential(session_token)


def main() -> None:
    """演示管理员会话哈希。"""

    logging.basicConfig(level=logging.INFO)
    token = generate_admin_session_token()
    print(hash_admin_session_token(token))


if __name__ == "__main__":
    main()
