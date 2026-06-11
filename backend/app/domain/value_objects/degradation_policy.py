"""降级策略值对象。

本模块落实 P6.1，并对齐契约 §3.4 的 `degradation_policy` 字段。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from app.core.exceptions import ContractPayloadInvalidError


logger = logging.getLogger(__name__)


class DegradationMode(StrEnum):
    """降级策略模式。"""

    ONLINE = "online"
    OFFLINE = "offline"


class DegradationLevel(StrEnum):
    """客户侧可见的四档降级档位。"""

    VALID = "valid"
    EXPIRING_SOON = "expiring_soon"
    LEASE_GRACE = "lease_grace"
    RESTRICTED = "restricted"


@dataclass(frozen=True)
class DegradationPolicy:
    """契约 §3.4 的渐进降级策略。"""

    mode: DegradationMode
    expiring_soon_days: int = 15
    grace_max_concurrency: int = 1
    grace_daily_translation_limit: int = 5
    restricted_on_grace_end: bool = True

    def __post_init__(self) -> None:
        """校验降级策略字段。"""

        logger.info("校验降级策略，意图=阻止非法模式或阈值进入签名 License")
        if self.expiring_soon_days < 0:
            raise ContractPayloadInvalidError(message="expiring_soon_days 不能小于 0")
        if self.grace_max_concurrency <= 0:
            raise ContractPayloadInvalidError(message="grace_max_concurrency 必须大于 0")
        if self.grace_daily_translation_limit < 0:
            raise ContractPayloadInvalidError(message="grace_daily_translation_limit 不能小于 0")
        if self.restricted_on_grace_end is not True:
            raise ContractPayloadInvalidError(message="restricted_on_grace_end 当前必须为 true")

    @classmethod
    def online_default(cls) -> "DegradationPolicy":
        """生成在线 License 默认降级策略。"""

        logger.info("生成在线默认降级策略，意图=对齐契约 online 模式")
        return cls(mode=DegradationMode.ONLINE)

    @classmethod
    def offline_default(cls) -> "DegradationPolicy":
        """生成离线 License 默认降级策略。"""

        logger.info("生成离线默认降级策略，意图=对齐契约 offline 模式")
        return cls(mode=DegradationMode.OFFLINE)

    @classmethod
    def from_dict(cls, value: dict[str, Any] | None, *, fallback_mode: DegradationMode = DegradationMode.ONLINE) -> "DegradationPolicy":
        """从字典构造降级策略。"""

        logger.info("从字典构造降级策略，意图=统一解析管理面输入或机器码签发默认值")
        raw = dict(value or {})
        raw_mode = raw.get("mode", fallback_mode.value)
        try:
            mode = DegradationMode(str(raw_mode))
        except ValueError as exc:
            raise ContractPayloadInvalidError(message="degradation_policy.mode 必须是 online 或 offline") from exc
        return cls(
            mode=mode,
            expiring_soon_days=int(raw.get("expiring_soon_days", 15)),
            grace_max_concurrency=int(raw.get("grace_max_concurrency", 1)),
            grace_daily_translation_limit=int(raw.get("grace_daily_translation_limit", 5)),
            restricted_on_grace_end=bool(raw.get("restricted_on_grace_end", True)),
        )

    def to_dict(self) -> dict[str, Any]:
        """转换为契约 License 中的 JSON 字段。"""

        logger.info("降级策略转字典，意图=写入 signed_payload 与数据库 JSON 字段")
        return {
            "mode": self.mode.value,
            "expiring_soon_days": self.expiring_soon_days,
            "grace_max_concurrency": self.grace_max_concurrency,
            "grace_daily_translation_limit": self.grace_daily_translation_limit,
            "restricted_on_grace_end": self.restricted_on_grace_end,
        }


def degradation_policy_fields() -> set[str]:
    """返回契约登记的降级策略字段集合。"""

    logger.info("读取降级策略字段集合，意图=供 P6 验收追溯")
    return set(DegradationPolicy.online_default().to_dict())


def main() -> None:
    """演示降级策略字段。"""

    logging.basicConfig(level=logging.INFO)
    print(DegradationPolicy.online_default().to_dict())


if __name__ == "__main__":
    main()
