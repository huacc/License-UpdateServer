"""机器码服务。"""

from __future__ import annotations

import logging
from typing import Any

from app.modules.machinecode.parser import MachineCode, parse_machine_code


logger = logging.getLogger(__name__)


class MachineCodeService:
    """机器码应用服务。"""

    def parse(self, raw: bytes | str | dict[str, Any]) -> MachineCode:
        """解析机器码文件内容。"""

        logger.info("调用机器码解析服务，意图=为离线签发提供结构化机器码")
        return parse_machine_code(raw)


def main() -> None:
    """演示机器码服务类型。"""

    logging.basicConfig(level=logging.INFO)
    print(MachineCodeService.__name__)


if __name__ == "__main__":
    main()
