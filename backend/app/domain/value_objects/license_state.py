"""License 状态值对象。

本模块落实 P6.1：
- 定义 OPS 服务端权威状态集合。
- 明确不包含 `locked` 整机硬锁状态。
"""

from __future__ import annotations

import logging
from enum import StrEnum


logger = logging.getLogger(__name__)


class LicenseState(StrEnum):
    """License 服务端权威状态。"""

    ISSUED = "issued"
    VALID = "valid"
    EXPIRING_SOON = "expiring_soon"
    EXPIRED = "expired"
    REVOKED = "revoked"


def license_state_values() -> set[str]:
    """返回 License 状态取值集合。"""

    logger.info("读取 License 状态集合，意图=供状态机和测试校验 P6 状态覆盖")
    return {state.value for state in LicenseState}


def main() -> None:
    """演示 License 状态集合。"""

    logging.basicConfig(level=logging.INFO)
    print(sorted(license_state_values()))


if __name__ == "__main__":
    main()
