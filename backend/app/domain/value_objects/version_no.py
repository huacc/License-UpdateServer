"""语义化版本号值对象。

P6 阶段仅提供轻量解析能力，供后续版本发布与升级规则复用。
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

from app.core.exceptions import ContractPayloadInvalidError


logger = logging.getLogger(__name__)
VERSION_PATTERN = re.compile(r"^v?(?P<major>0|[1-9]\d*)\.(?P<minor>0|[1-9]\d*)\.(?P<patch>0|[1-9]\d*)(?:[-+][0-9A-Za-z.-]+)?$")


@dataclass(frozen=True, order=True)
class VersionNo:
    """可排序语义化版本号。"""

    major: int
    minor: int
    patch: int
    raw: str

    @classmethod
    def parse(cls, value: str) -> "VersionNo":
        """解析语义化版本号。"""

        logger.info("解析语义化版本号，意图=为后续升级兼容规则提供稳定值对象")
        match = VERSION_PATTERN.fullmatch(value)
        if match is None:
            raise ContractPayloadInvalidError(message="版本号必须符合 vMAJOR.MINOR.PATCH 格式")
        return cls(
            major=int(match.group("major")),
            minor=int(match.group("minor")),
            patch=int(match.group("patch")),
            raw=value,
        )


def main() -> None:
    """演示版本号解析。"""

    logging.basicConfig(level=logging.INFO)
    print(VersionNo.parse("v1.2.3"))


if __name__ == "__main__":
    main()
