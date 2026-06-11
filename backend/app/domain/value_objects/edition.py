"""授权版本值对象。"""

from __future__ import annotations

import logging
from enum import StrEnum

from app.core.exceptions import ContractPayloadInvalidError


logger = logging.getLogger(__name__)


class Edition(StrEnum):
    """契约 §3.2 登记的授权版本。"""

    TRIAL = "trial"
    STANDARD = "standard"
    ENTERPRISE = "enterprise"


def parse_edition(value: str) -> Edition:
    """解析并校验授权版本。"""

    logger.info("解析授权版本，意图=确保签发 License 的 edition 在契约登记范围内")
    try:
        return Edition(value)
    except ValueError as exc:
        raise ContractPayloadInvalidError(message="edition 必须是 trial、standard 或 enterprise") from exc


def main() -> None:
    """演示授权版本集合。"""

    logging.basicConfig(level=logging.INFO)
    print([edition.value for edition in Edition])


if __name__ == "__main__":
    main()
