"""凭据哈希与机器指纹比对工具。

本模块落实 P3.4：
- activation_code / instance_token / download_token 入库前统一 SHA-256 小写十六进制。
- 使用常量时间比较减少时序侧信道。
- 提供机器指纹合成摘要与 factor_hashes 比对辅助。
"""

from __future__ import annotations

import hashlib
import hmac
import logging
from collections.abc import Mapping, Sequence


logger = logging.getLogger(__name__)

FINGERPRINT_FACTOR_ORDER = ("cpu", "mac", "board", "os")
"""契约 §2.6 固定的指纹因子顺序。"""


def to_bytes(value: str | bytes) -> bytes:
    """把字符串或字节转换为 UTF-8 字节。"""

    logger.info("转换待哈希值为字节，意图=统一 SHA-256 输入编码")
    if isinstance(value, bytes):
        return value
    return value.encode("utf-8")


def sha256_hex(value: str | bytes) -> str:
    """计算 SHA-256 小写十六进制摘要。"""

    logger.info("计算 SHA-256 摘要，意图=生成凭据或指纹存储值")
    return hashlib.sha256(to_bytes(value)).hexdigest()


def hash_credential(plaintext: str | bytes) -> str:
    """计算凭据入库哈希。"""

    logger.info("计算凭据哈希，意图=避免授权码或令牌明文落库")
    return sha256_hex(plaintext)


def constant_time_equal(left: str | bytes, right: str | bytes) -> bool:
    """常量时间比较两个值。"""

    logger.info("执行常量时间比较，意图=降低凭据比对的时序侧信道")
    return hmac.compare_digest(to_bytes(left), to_bytes(right))


def verify_credential(plaintext: str | bytes, expected_hash: str) -> bool:
    """校验凭据明文是否匹配已存哈希。"""

    logger.info("校验凭据哈希，意图=只比对摘要而不保存明文")
    return constant_time_equal(hash_credential(plaintext), expected_hash.lower())


def compare_machine_fingerprint(bound_hash: str, candidate_hash: str) -> bool:
    """常量时间比对机器指纹合成摘要。"""

    logger.info("比对机器指纹合成摘要，意图=判断实例绑定机器是否一致")
    return constant_time_equal(bound_hash.lower(), candidate_hash.lower())


def compute_machine_fingerprint_hash(
    schema_version: str,
    normalized_factor_values: Mapping[str, str],
    *,
    factor_order: Sequence[str] = FINGERPRINT_FACTOR_ORDER,
) -> str:
    """按契约 §2.6 计算机器指纹合成摘要。

    缺失因子使用空串占位，但仍保留其在固定顺序中的换行位置。
    """

    logger.info("计算机器指纹合成摘要，意图=按契约固定顺序生成 64 位小写 SHA-256")
    factor_text = "\n".join(normalized_factor_values.get(factor, "") for factor in factor_order)
    return sha256_hex(f"{schema_version}\n{factor_text}")


def compute_factor_hashes(
    normalized_factor_values: Mapping[str, str],
    *,
    factor_order: Sequence[str] = FINGERPRINT_FACTOR_ORDER,
) -> dict[str, str]:
    """计算各因子前 16 位摘要。"""

    logger.info("计算分因子摘要，意图=为客户侧容忍策略提供摘要比对基础")
    return {
        factor: sha256_hex(normalized_factor_values[factor])[:16]
        for factor in factor_order
        if factor in normalized_factor_values
    }


def compare_factor_hashes(expected: Mapping[str, str], actual: Mapping[str, str]) -> dict[str, bool]:
    """逐因子常量时间比对 factor_hashes。"""

    logger.info("逐因子比对摘要，意图=辅助判断机器指纹因子差异")
    compared: dict[str, bool] = {}
    for factor in sorted(set(expected) | set(actual)):
        compared[factor] = factor in expected and factor in actual and constant_time_equal(
            expected[factor].lower(),
            actual[factor].lower(),
        )
    return compared


def factor_hashes_all_match(expected: Mapping[str, str], actual: Mapping[str, str]) -> bool:
    """判断所有 factor_hashes 是否完全匹配。"""

    logger.info("判断分因子摘要是否全部匹配，意图=提供机器指纹辅助校验结果")
    compared = compare_factor_hashes(expected, actual)
    return bool(compared) and all(compared.values()) and set(expected) == set(actual)


def main() -> None:  # pragma: no cover
    """演示凭据哈希。"""

    logging.basicConfig(level=logging.INFO)
    logger.info("运行哈希模块示例，意图=展示 SHA-256 小写十六进制输出")
    print(sha256_hex("demo"))


if __name__ == "__main__":  # pragma: no cover
    main()
