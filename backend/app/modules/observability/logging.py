"""结构化日志与脱敏配置。

本模块落实 P2.1：
- 使用 structlog 输出 JSON 日志。
- 通过 contextvars 贯穿 `request_id`。
- 对授权码、实例令牌、下载令牌、口令等敏感字段统一脱敏。
"""

from __future__ import annotations

import logging
import re
import sys
from collections.abc import Mapping, MutableMapping
from typing import Any, TextIO

import structlog
from structlog.contextvars import bind_contextvars, clear_contextvars, get_contextvars, merge_contextvars

from app.settings import settings


logger = logging.getLogger(__name__)

SENSITIVE_KEYWORDS = (
    "activation_code",
    "activationCode",
    "instance_token",
    "instanceToken",
    "download_token",
    "downloadToken",
    "password",
    "password_hash",
    "passwordHash",
    "authorization",
    "token",
    "secret",
    "private_key",
    "privateKey",
)
"""需要脱敏的字段名关键字。"""

BEARER_PATTERN = re.compile(r"Bearer\s+([A-Za-z0-9._~+/=-]{8,})", re.IGNORECASE)


def should_mask_key(key: str) -> bool:
    """判断字段名是否属于敏感字段。"""

    lowered = key.lower()
    return any(keyword.lower() in lowered for keyword in SENSITIVE_KEYWORDS)


def mask_secret(value: Any) -> str:
    """脱敏单个敏感值。

    核心逻辑：
    - 空值直接全掩码，避免把 None 当作可用凭据。
    - 长凭据只保留最后 4 位用于排障关联。
    - 短凭据全掩码，避免信息量过高。
    """

    text = "" if value is None else str(value)
    if len(text) <= 4:
        return "****"
    return f"****{text[-4:]}"


def mask_text(value: str) -> str:
    """脱敏字符串中的 Bearer 片段。"""

    def replace_bearer(match: re.Match[str]) -> str:
        return f"Bearer {mask_secret(match.group(1))}"

    masked = BEARER_PATTERN.sub(replace_bearer, value)
    return masked


def sanitize_for_log(value: Any, *, key: str | None = None) -> Any:
    """递归清理日志字段。

    `key` 命中敏感规则时直接按敏感值处理；否则继续深入 dict/list，普通字符串也会过滤
    Bearer 与长令牌片段。
    """

    if key and should_mask_key(key):
        return mask_secret(value)
    if isinstance(value, Mapping):
        return {str(child_key): sanitize_for_log(child_value, key=str(child_key)) for child_key, child_value in value.items()}
    if isinstance(value, list | tuple | set):
        return [sanitize_for_log(item) for item in value]
    if isinstance(value, str):
        return mask_text(value)
    return value


def sanitize_event_dict(
    _: logging.Logger,
    __: str,
    event_dict: MutableMapping[str, Any],
) -> MutableMapping[str, Any]:
    """structlog 处理器：清理事件字典中的敏感信息。"""

    # 处理器本身不能写日志，否则会递归触发日志处理链。
    for key in list(event_dict.keys()):
        event_dict[key] = sanitize_for_log(event_dict[key], key=key)
    return event_dict


def configure_logging(log_level: str | None = None, stream: TextIO | None = None) -> None:
    """配置全局结构化日志。

    `stream` 主要用于测试中捕获真实 JSON 输出；生产运行默认写入 stdout。
    """

    level_name = (log_level or settings.log_level).upper()
    level = getattr(logging, level_name, logging.INFO)
    output_stream = stream or sys.stdout
    timestamper = structlog.processors.TimeStamper(fmt="iso", utc=True)
    shared_processors = [
        merge_contextvars,
        structlog.processors.add_log_level,
        timestamper,
        sanitize_event_dict,
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
    ]

    formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=shared_processors,
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            structlog.processors.JSONRenderer(ensure_ascii=False, sort_keys=True),
        ],
    )
    handler = logging.StreamHandler(output_stream)
    handler.setFormatter(formatter)

    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.addHandler(handler)
    root_logger.setLevel(level)

    structlog.configure(
        processors=[
            *shared_processors,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=False,
    )
    logger.info("配置结构化日志，意图=启用 JSON 输出、request_id 上下文和敏感字段脱敏")


def bind_request_id(request_id: str) -> None:
    """把 request_id 绑定到当前上下文。"""

    logger.info("绑定请求上下文，意图=让后续日志自动携带 request_id", extra={"request_id": request_id})
    bind_contextvars(request_id=request_id)


def clear_request_context() -> None:
    """清理当前请求上下文。"""

    logger.info("清理请求上下文，意图=避免 request_id 串到下一次请求")
    clear_contextvars()


def current_request_id() -> str | None:
    """读取当前上下文中的 request_id。"""

    logger.info("读取当前 request_id，意图=供响应包络与错误处理复用")
    value = get_contextvars().get("request_id")
    return str(value) if value is not None else None


def get_logger(name: str | None = None) -> structlog.stdlib.BoundLogger:
    """获取 structlog 日志器。"""

    logger.info("获取结构化日志器，意图=为调用方输出 JSON 日志")
    return structlog.get_logger(name)


def main() -> None:
    """演示结构化日志输出与脱敏。"""

    configure_logging()
    bind_request_id("req_demo")
    log = get_logger(__name__)
    log.info(
        "演示结构化日志",
        activation_code="mc_live_demo_123456",
        instance_token="tok_demo_abcdef123456",
    )
    clear_request_context()


if __name__ == "__main__":
    main()
