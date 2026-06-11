"""契约 JSON 规范化模块。

本模块落实 P3.1 与契约 §2.3：
- 待签名对象删除顶层 `signature` 字段。
- 保留 `signature_algorithm` 与 `key_id` 参与签名。
- 对所有对象递归按 key 升序输出。
- JSON 分隔符不带空格，并使用 UTF-8 字节作为签名输入。
"""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping
from copy import deepcopy
from typing import Any


logger = logging.getLogger(__name__)


def strip_top_level_signature(value: Mapping[str, Any]) -> dict[str, Any]:
    """删除顶层 signature 字段。

    设计意图：契约 §2.3 只要求待签名 JSON 对象删除 `signature` 字段；嵌套对象中的同名业务字段
    不做额外删除，避免误删未来业务数据。
    """

    logger.info("删除顶层签名字段，意图=生成契约签名输入对象")
    result = dict(value)
    result.pop("signature", None)
    return result


def normalize_for_json(value: Any) -> Any:
    """递归转换为可稳定 JSON 序列化的数据结构。"""

    if isinstance(value, Mapping):
        return {str(key): normalize_for_json(value[key]) for key in sorted(value.keys(), key=str)}
    if isinstance(value, list | tuple):
        return [normalize_for_json(item) for item in value]
    if isinstance(value, set | frozenset):
        return [normalize_for_json(item) for item in sorted(value, key=str)]
    return value


def canonical_json_text(value: Mapping[str, Any]) -> str:
    """生成契约规范化 JSON 字符串。"""

    logger.info("生成规范化 JSON 字符串，意图=确保签名输入跨语言稳定")
    unsigned = strip_top_level_signature(deepcopy(value))
    normalized = normalize_for_json(unsigned)
    return json.dumps(normalized, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def canonicalize(value: Mapping[str, Any]) -> bytes:
    """生成契约规范化 UTF-8 字节。"""

    logger.info("生成规范化 JSON 字节，意图=作为 Ed25519 签名和验签的唯一输入")
    return canonical_json_text(value).encode("utf-8")


def main() -> None:  # pragma: no cover
    """演示规范化 JSON 输出。"""

    logging.basicConfig(level=logging.INFO)
    demo = {"b": 1, "a": {"d": 4, "c": 3}, "signature": "ignored", "key_id": "demo"}
    print(canonicalize(demo))


if __name__ == "__main__":  # pragma: no cover
    main()
