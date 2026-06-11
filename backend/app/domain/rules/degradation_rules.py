"""降级规则纯函数。

本模块落实 P6.1 的四档降级判定，供后续 LCS/OPS 共享语义。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from app.domain.value_objects.degradation_policy import DegradationLevel, DegradationMode, DegradationPolicy


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class DegradationInput:
    """降级判定输入。"""

    policy: DegradationPolicy
    now: datetime
    expires_at: datetime
    lease_deadline: datetime | None = None
    lease_failed: bool = False
    revoked: bool = False
    time_rollback: bool = False
    grace_period_hours: int = 336


def normalize_datetime(value: datetime) -> datetime:
    """把时间统一为 UTC aware datetime。"""

    logger.info("规范化降级判定时间，意图=避免 naive/aware 时间比较错误")
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def evaluate_degradation(value: DegradationInput) -> DegradationLevel:
    """按契约 §3.4.2 判定四档降级状态。

    该函数不返回也不接受 `locked`，产品恒不做整机硬锁。
    """

    logger.info("执行四档降级判定，意图=按 online/offline 模式返回客户侧档位", extra={"mode": value.policy.mode.value})
    now = normalize_datetime(value.now)
    expires_at = normalize_datetime(value.expires_at)
    if value.revoked or value.time_rollback:
        return DegradationLevel.RESTRICTED

    grace_delta = timedelta(hours=value.grace_period_hours)
    soon_delta = timedelta(days=value.policy.expiring_soon_days)
    if value.policy.mode == DegradationMode.ONLINE:
        deadline = normalize_datetime(value.lease_deadline or expires_at)
        if value.lease_failed and now > deadline:
            return DegradationLevel.LEASE_GRACE if now <= deadline + grace_delta else DegradationLevel.RESTRICTED
        if deadline - now <= soon_delta:
            return DegradationLevel.EXPIRING_SOON
        return DegradationLevel.VALID

    if now > expires_at:
        return DegradationLevel.LEASE_GRACE if now <= expires_at + grace_delta else DegradationLevel.RESTRICTED
    if expires_at - now <= soon_delta:
        return DegradationLevel.EXPIRING_SOON
    return DegradationLevel.VALID


def main() -> None:
    """演示降级判定。"""

    logging.basicConfig(level=logging.INFO)
    now = datetime.now(UTC)
    print(evaluate_degradation(DegradationInput(policy=DegradationPolicy.offline_default(), now=now, expires_at=now + timedelta(days=30))))


if __name__ == "__main__":
    main()
