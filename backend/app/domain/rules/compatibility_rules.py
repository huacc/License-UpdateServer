"""版本兼容与防降级领域规则。

本模块落实 P8.1：
- 版本号比较统一复用 `VersionNo`，不使用字符串排序。
- 兼容范围、授权功能和 release_sequence 防降级均保持纯函数，便于独立单测。
- OPS 负责保证发布序号单调并签入 manifest；客户端水位判定由 LCS 执行，本模块提供同契约一致的判定函数。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from app.core.exceptions import DowngradeRejectedError, VersionIncompatibleError
from app.domain.value_objects.version_no import VersionNo


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class VersionCandidate:
    """版本兼容判定候选对象。"""

    version: str
    state: str
    channel: str
    platform: str
    min_upgradable_version: str
    max_upgradable_version: str
    release_sequence: int
    requires_feature: str | None = None
    rollback_allowed: bool = False


@dataclass(frozen=True)
class UpgradeDecision:
    """检查更新领域判定结果。"""

    update_available: bool
    candidate: Any | None = None
    reason: str = "up_to_date"


def version_in_range(current_version: str, min_upgradable_version: str, max_upgradable_version: str) -> bool:
    """判断当前版本是否落在候选包声明的可升级范围内。"""

    logger.info("判断版本兼容范围，意图=落实契约 min/max_upgradable_version")
    current = VersionNo.parse(current_version)
    minimum = VersionNo.parse(min_upgradable_version)
    maximum = VersionNo.parse(max_upgradable_version)
    return minimum <= current <= maximum


def ensure_version_compatible(current_version: str, min_upgradable_version: str, max_upgradable_version: str) -> None:
    """确保当前版本在兼容范围内，否则抛出 UPG-2002。"""

    logger.info("校验版本兼容，意图=不兼容时统一映射 UPG-2002")
    if not version_in_range(current_version, min_upgradable_version, max_upgradable_version):
        raise VersionIncompatibleError()


def release_sequence_allowed(release_sequence: int, applied_watermark: int, *, rollback_allowed: bool) -> bool:
    """判断发布序号是否允许安装。"""

    logger.info("判断 release_sequence 防降级，意图=按契约 §7.3 拒绝旧包重放")
    if release_sequence <= applied_watermark and not rollback_allowed:
        return False
    return True


def ensure_release_sequence_allowed(release_sequence: int, applied_watermark: int, *, rollback_allowed: bool) -> None:
    """确保发布序号未触发防降级，否则抛出 UPG-2007。"""

    logger.info("校验 release_sequence 防降级，意图=低于水位且非回滚包时映射 UPG-2007")
    if not release_sequence_allowed(release_sequence, applied_watermark, rollback_allowed=rollback_allowed):
        raise DowngradeRejectedError()


def feature_authorized(requires_feature: str | None, license_features: list[str]) -> bool:
    """判断候选包所需功能是否被 License 授权。"""

    logger.info("判断功能授权，意图=requires_feature 为空或存在于 License features 时放行")
    return requires_feature is None or requires_feature in set(license_features)


def _candidate_value(candidate: Any, field_name: str) -> Any:
    """读取候选对象字段，兼容 ORM 对象和测试用 dataclass。"""

    logger.info("读取候选版本字段，意图=让领域规则可复用 ORM 与纯对象")
    return getattr(candidate, field_name)


def find_upgrade(
    *,
    current_version: str,
    candidates: list[Any],
    license_features: list[str],
    channel: str,
    platform: str,
) -> UpgradeDecision:
    """从候选版本中选择最新可升级版本。

    核心逻辑：
    1. 只看 `published` 且 channel/platform 匹配的版本。
    2. 候选版本必须高于当前版本，避免当前版本被当成更新返回。
    3. 当前版本必须落在候选包 min/max 兼容范围内。
    4. 若最新兼容候选需要未授权 feature，则返回 `UPG-2003`，避免静默降级到旧包。
    """

    logger.info("选择可升级版本，意图=落实 P8 检查更新领域规则")
    current = VersionNo.parse(current_version)
    scoped_candidates = [
        candidate
        for candidate in candidates
        if _candidate_value(candidate, "state") == "published"
        and _candidate_value(candidate, "channel") == channel
        and _candidate_value(candidate, "platform") == platform
        and VersionNo.parse(_candidate_value(candidate, "version")) > current
    ]
    ordered_candidates = sorted(scoped_candidates, key=lambda item: VersionNo.parse(_candidate_value(item, "version")), reverse=True)
    saw_candidate = bool(ordered_candidates)
    saw_incompatible = False
    for candidate in ordered_candidates:
        if not version_in_range(
            current_version,
            _candidate_value(candidate, "min_upgradable_version"),
            _candidate_value(candidate, "max_upgradable_version"),
        ):
            saw_incompatible = True
            continue
        required_feature = _candidate_value(candidate, "requires_feature")
        if not feature_authorized(required_feature, license_features):
            return UpgradeDecision(update_available=False, reason="UPG-2003")
        return UpgradeDecision(update_available=True, candidate=candidate, reason="upgrade_available")
    if saw_candidate and saw_incompatible:
        return UpgradeDecision(update_available=False, reason="UPG-2002")
    return UpgradeDecision(update_available=False, reason="up_to_date")


def main() -> None:
    """演示版本兼容纯函数。"""

    logging.basicConfig(level=logging.INFO)
    ensure_version_compatible("v2.0.1", "v2.0.0", "v2.0.9")
    print(release_sequence_allowed(11, 10, rollback_allowed=False))


if __name__ == "__main__":
    main()
