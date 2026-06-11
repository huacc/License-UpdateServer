"""机器码解析模块。

本模块落实 P6.2：
- 解析契约 §4 机器码 JSON。
- 校验 SHA-256 指纹摘要与分因子摘要。
- 检测疑似原始硬件明文并拒绝。
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from app.core.exceptions import ContractPayloadInvalidError


logger = logging.getLogger(__name__)
MACHINE_FINGERPRINT_PATTERN = re.compile(r"^[0-9a-f]{64}$")
FACTOR_HASH_PATTERN = re.compile(r"^[0-9a-f]{16}$")
MAC_ADDRESS_PATTERN = re.compile(r"^(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}$")
SERIAL_LIKE_PATTERN = re.compile(r"^(?=.*[A-Z])(?=.*\d)[A-Z0-9_-]{8,}$")
ALLOWED_PLATFORMS = {"windows", "linux"}


@dataclass(frozen=True)
class MachineCode:
    """契约 §4 机器码结构化结果。"""

    contract_version: str
    fingerprint_schema_version: str
    instance_id: str
    machine_fingerprint_hash: str
    fingerprint_factors: tuple[str, ...]
    factor_hashes: dict[str, str]
    platform: str
    generated_at: datetime
    app_version: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """转换为可写入 License 的字典。"""

        logger.info("机器码转字典，意图=保留解析结果用于离线签发")
        data: dict[str, Any] = {
            "contract_version": self.contract_version,
            "fingerprint_schema_version": self.fingerprint_schema_version,
            "instance_id": self.instance_id,
            "machine_fingerprint_hash": self.machine_fingerprint_hash,
            "fingerprint_factors": list(self.fingerprint_factors),
            "factor_hashes": dict(self.factor_hashes),
            "platform": self.platform,
            "generated_at": self.generated_at.isoformat().replace("+00:00", "Z"),
        }
        if self.app_version is not None:
            data["app_version"] = self.app_version
        return data


def parse_rfc3339(value: Any) -> datetime:
    """解析 RFC3339 UTC 时间。"""

    logger.info("解析机器码生成时间，意图=校验 generated_at 字段格式")
    if not isinstance(value, str):
        raise ContractPayloadInvalidError(message="generated_at 必须是 RFC3339 字符串")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ContractPayloadInvalidError(message="generated_at 格式错误") from exc
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def looks_like_plain_hardware_value(value: str) -> bool:
    """判断 factor_hashes 值是否疑似原始硬件明文。"""

    logger.info("检查机器码隐私约束，意图=拒绝 MAC、序列号等硬件明文")
    if MAC_ADDRESS_PATTERN.fullmatch(value):
        return True
    if SERIAL_LIKE_PATTERN.fullmatch(value) and not FACTOR_HASH_PATTERN.fullmatch(value.lower()):
        return True
    return False


def _require_string(data: dict[str, Any], field_name: str) -> str:
    """读取必填字符串字段。"""

    logger.info("读取机器码字符串字段，意图=统一必填字段错误映射为 LIC-1007", extra={"field_name": field_name})
    value = data.get(field_name)
    if not isinstance(value, str) or not value:
        raise ContractPayloadInvalidError(message=f"{field_name} 必须是非空字符串")
    return value


def _parse_fingerprint_factors(value: Any) -> tuple[str, ...]:
    """解析参与计算的因子类型列表。"""

    logger.info("解析机器码因子类型，意图=确认只携带因子类型名")
    if not isinstance(value, list) or not value:
        raise ContractPayloadInvalidError(message="fingerprint_factors 必须是非空字符串数组")
    if not all(isinstance(item, str) and item for item in value):
        raise ContractPayloadInvalidError(message="fingerprint_factors 只能包含非空字符串")
    return tuple(value)


def _parse_factor_hashes(value: Any, fingerprint_factors: tuple[str, ...]) -> dict[str, str]:
    """解析并校验分因子摘要。"""

    logger.info("解析分因子摘要，意图=确保 factor_hashes 不含硬件明文")
    if not isinstance(value, dict) or not value:
        raise ContractPayloadInvalidError(message="factor_hashes 必须是非空对象")
    result: dict[str, str] = {}
    for factor_name in fingerprint_factors:
        raw_value = value.get(factor_name)
        if not isinstance(raw_value, str):
            raise ContractPayloadInvalidError(message=f"factor_hashes.{factor_name} 必须是字符串")
        if looks_like_plain_hardware_value(raw_value):
            logger.warning("机器码疑似包含硬件明文，意图=拒绝隐私违规输入", extra={"factor_name": factor_name})
            raise ContractPayloadInvalidError(message="机器码包含疑似原始硬件明文")
        if not FACTOR_HASH_PATTERN.fullmatch(raw_value):
            raise ContractPayloadInvalidError(message=f"factor_hashes.{factor_name} 必须是 16 位小写十六进制摘要")
        result[factor_name] = raw_value
    return result


def parse_machine_code(raw: bytes | str | dict[str, Any]) -> MachineCode:
    """解析契约 §4 机器码。"""

    logger.info("解析机器码，意图=把 LCS 上传内容转换为离线签发输入")
    if isinstance(raw, bytes):
        text = raw.decode("utf-8")
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ContractPayloadInvalidError(message="机器码 JSON 格式错误") from exc
    elif isinstance(raw, str):
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ContractPayloadInvalidError(message="机器码 JSON 格式错误") from exc
    elif isinstance(raw, dict):
        data = dict(raw)
    else:
        raise ContractPayloadInvalidError(message="机器码必须是 JSON 对象")

    if not isinstance(data, dict):
        raise ContractPayloadInvalidError(message="机器码必须是 JSON 对象")

    contract_version = _require_string(data, "contract_version")
    if contract_version != "v1":
        raise ContractPayloadInvalidError(message="contract_version 必须是 v1")
    fingerprint_schema_version = _require_string(data, "fingerprint_schema_version")
    instance_id = _require_string(data, "instance_id")
    machine_fingerprint_hash = _require_string(data, "machine_fingerprint_hash")
    if not MACHINE_FINGERPRINT_PATTERN.fullmatch(machine_fingerprint_hash):
        raise ContractPayloadInvalidError(message="machine_fingerprint_hash 必须是 64 位小写十六进制 SHA-256")
    fingerprint_factors = _parse_fingerprint_factors(data.get("fingerprint_factors"))
    factor_hashes = _parse_factor_hashes(data.get("factor_hashes"), fingerprint_factors)
    platform = _require_string(data, "platform")
    if platform not in ALLOWED_PLATFORMS:
        raise ContractPayloadInvalidError(message="platform 必须是 windows 或 linux")
    generated_at = parse_rfc3339(data.get("generated_at"))
    app_version = data.get("app_version")
    if app_version is not None and not isinstance(app_version, str):
        raise ContractPayloadInvalidError(message="app_version 必须是字符串")

    return MachineCode(
        contract_version=contract_version,
        fingerprint_schema_version=fingerprint_schema_version,
        instance_id=instance_id,
        machine_fingerprint_hash=machine_fingerprint_hash,
        fingerprint_factors=fingerprint_factors,
        factor_hashes=factor_hashes,
        platform=platform,
        generated_at=generated_at,
        app_version=app_version,
    )


def main() -> None:
    """演示机器码解析器名称。"""

    logging.basicConfig(level=logging.INFO)
    print(parse_machine_code)


if __name__ == "__main__":
    main()
