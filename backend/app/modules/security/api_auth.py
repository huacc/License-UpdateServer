"""对客凭据安全工具。

本模块落实 P4.2 的凭据处理基础能力：
- activation_code / instance_token / download_token 均只计算 SHA-256 哈希。
- Bearer 凭据只从 `Authorization` 头提取，不解析 token 内容。
"""

from __future__ import annotations

import logging
import secrets

from app.core.exceptions import InstanceTokenInvalidError
from app.modules.security.hashing import hash_credential


logger = logging.getLogger(__name__)


def generate_opaque_token(byte_length: int = 32) -> str:
    """生成 Base64URL 风格的不透明随机凭据。"""

    logger.info("生成不透明随机凭据，意图=为实例令牌或下载令牌提供 CSPRNG 明文")
    return secrets.token_urlsafe(byte_length)


def credential_hash(plaintext_credential: str) -> str:
    """计算对客凭据哈希。"""

    logger.info("计算对客凭据哈希，意图=授权码和令牌入库前只保存摘要")
    return hash_credential(plaintext_credential)


def extract_bearer_token(authorization: str | None) -> str:
    """从 Authorization 头提取 Bearer token。"""

    logger.info("提取 Bearer 凭据，意图=为对客接口统一实例身份校验")
    if not authorization:
        raise InstanceTokenInvalidError(message="缺少实例 Bearer 凭据")
    scheme, separator, token = authorization.partition(" ")
    if separator != " " or scheme.lower() != "bearer" or not token.strip():
        raise InstanceTokenInvalidError(message="实例 Bearer 凭据格式错误")
    return token.strip()


def main() -> None:
    """演示对客凭据哈希。"""

    logging.basicConfig(level=logging.INFO)
    token = generate_opaque_token()
    print(credential_hash(token))


if __name__ == "__main__":
    main()
