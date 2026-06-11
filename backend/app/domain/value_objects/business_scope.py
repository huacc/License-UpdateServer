"""产品、客户角色与归属关系的领域常量。

本模块集中定义产品授权台账使用的稳定枚举和值，避免在 ORM、服务层和 API
中散落字符串。`channel` 在本系统已用于版本发布通道，因此销售渠道使用
`owner_customer` 语义承载，避免和升级通道混淆。
"""

from __future__ import annotations

import logging
from enum import StrEnum


logger = logging.getLogger(__name__)

DEFAULT_PRODUCT_ID = "prod_merqfin"
DEFAULT_PRODUCT_CODE = "merqfin"
DEFAULT_PRODUCT_NAME = "MerqFin"
DEFAULT_OWNER_CUSTOMER_ID = "cust_direct_sales"
DEFAULT_OWNER_CUSTOMER_NAME = "直销"


class CustomerType(StrEnum):
    """客户台账角色枚举。"""

    END_CUSTOMER = "end_customer"
    CHANNEL = "channel"
    SALES = "sales"


def customer_type_values() -> set[str]:
    """返回客户角色的合法取值集合。"""

    logger.info("读取客户角色合法取值，意图=统一校验最终客户、渠道和销售角色")
    return {item.value for item in CustomerType}


def owner_customer_type_values() -> set[str]:
    """返回可作为最终客户归属方的客户角色集合。"""

    logger.info("读取归属方客户角色集合，意图=限制最终客户只能绑定到渠道或销售")
    return {CustomerType.CHANNEL.value, CustomerType.SALES.value}


def main() -> None:
    """打印默认产品与客户角色，用于人工快速确认配置。"""

    logging.basicConfig(level=logging.INFO)
    logger.info("运行业务归属常量示例，意图=展示默认产品和默认直销归属")
    print(DEFAULT_PRODUCT_ID, sorted(customer_type_values()))


if __name__ == "__main__":
    main()
