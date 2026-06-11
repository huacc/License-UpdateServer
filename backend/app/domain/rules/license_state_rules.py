"""License 状态机规则。

本模块落实 P6.1：状态计算是纯函数，不依赖数据库、框架或系统全局状态。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from app.domain.value_objects.degradation_policy import DegradationPolicy
from app.domain.value_objects.license_state import LicenseState


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class LicenseStateInput:
    """License 状态计算输入。"""

    issued_at: datetime
    expires_at: datetime
    state: str = LicenseState.ISSUED.value
    revoked_at: datetime | None = None
    degradation_policy: DegradationPolicy | None = None


def normalize_datetime(value: datetime) -> datetime:
    """把时间统一为 UTC aware datetime。"""

    logger.info("规范化 License 状态计算时间，意图=兼容 SQLite naive datetime")
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def compute_license_state(value: LicenseStateInput, now: datetime) -> LicenseState:
    """计算 OPS 服务端权威 License 状态。

    优先级：revoked > issued(未来签发) > expired > expiring_soon > valid。
    """

    logger.info("计算 License 状态，意图=提供服务端权威状态机纯函数", extra={"stored_state": value.state})
    current_time = normalize_datetime(now)
    issued_at = normalize_datetime(value.issued_at)
    expires_at = normalize_datetime(value.expires_at)
    if value.revoked_at is not None or value.state == LicenseState.REVOKED.value:
        return LicenseState.REVOKED
    if issued_at > current_time:
        return LicenseState.ISSUED
    if expires_at <= current_time:
        return LicenseState.EXPIRED

    policy = value.degradation_policy or DegradationPolicy.online_default()
    if expires_at - current_time <= timedelta(days=policy.expiring_soon_days):
        return LicenseState.EXPIRING_SOON
    return LicenseState.VALID


def main() -> None:
    """演示状态机纯函数。"""

    logging.basicConfig(level=logging.INFO)
    now = datetime.now(UTC)
    print(compute_license_state(LicenseStateInput(issued_at=now, expires_at=now + timedelta(days=30)), now))


if __name__ == "__main__":
    main()
