"""P3 安全模块签名验签闭环测试。"""

from __future__ import annotations

import hashlib
from pathlib import Path
from uuid import uuid4

import pytest
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.core.exceptions import SystemInternalError
from app.modules.security.canonical import canonical_json_text, canonicalize
from app.modules.security.hashing import (
    compare_factor_hashes,
    compare_machine_fingerprint,
    compute_factor_hashes,
    compute_machine_fingerprint_hash,
    factor_hashes_all_match,
    hash_credential,
    sha256_hex,
    verify_credential,
)
from app.modules.security.keystore import KeyStore
from app.modules.security.signing import (
    SIGNATURE_ALGORITHM,
    SigningService,
    base64url_decode_without_padding,
    base64url_encode_without_padding,
    create_signing_service,
    validate_dev_hmac_policy,
)
from app.settings import Settings


TEST_ROOT = Path(__file__).resolve().parent.parent
RUNTIME_DIR = TEST_ROOT / ".runtime"


def write_private_key_file(private_key: object, file_name: str) -> Path:
    """把测试私钥写入运行时目录。"""

    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    key_path = RUNTIME_DIR / file_name
    key_bytes = private_key.private_bytes(  # type: ignore[attr-defined]
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    key_path.write_bytes(key_bytes)
    return key_path


@pytest.fixture()
def ed25519_key_path() -> Path:
    """生成测试用 Ed25519 私钥文件。"""

    key_path = write_private_key_file(Ed25519PrivateKey.generate(), f"test_ed25519_{uuid4().hex}.pem")
    try:
        yield key_path
    finally:
        key_path.unlink(missing_ok=True)


@pytest.fixture()
def second_ed25519_key_path() -> Path:
    """生成第二把测试用 Ed25519 私钥文件。"""

    key_path = write_private_key_file(Ed25519PrivateKey.generate(), f"test_ed25519_extra_{uuid4().hex}.pem")
    try:
        yield key_path
    finally:
        key_path.unlink(missing_ok=True)


def backend_relative_path(path: Path) -> str:
    """把测试运行时路径转换为后端根目录相对路径。"""

    backend_root = TEST_ROOT.parent
    return path.relative_to(backend_root).as_posix()


def load_public_key(public_key_pem: str):
    """加载 PEM 公钥用于独立验签。"""

    return serialization.load_pem_public_key(public_key_pem.encode("utf-8"))


def verify_signed_payload(signed_payload: dict[str, object], public_key_pem: str) -> None:
    """按契约 canonical 规则独立验签。"""

    public_key = load_public_key(public_key_pem)
    signature = base64url_decode_without_padding(str(signed_payload["signature"]))
    public_key.verify(signature, canonicalize(signed_payload))


def sample_license_payload() -> dict[str, object]:
    """构造测试 License 对象。"""

    return {
        "contract_version": "v1",
        "license_id": "lic_p3_roundtrip",
        "edition": "trial",
        "issued_at": "2026-06-11T00:00:00Z",
        "expires_at": "2026-07-11T00:00:00Z",
        "max_users": 10,
        "features": ["audit", "update"],
        "machine_fingerprint_hash": "9f86d081884c7d6564a1c0c3f9e7b2a5d8c4f6e1b0a3978c2d5e8f1b4a7c0d3e6",
        "fingerprint_schema_version": "1",
        "factor_hashes": {"cpu": "a" * 16, "mac": "b" * 16},
    }


def sample_manifest_payload() -> dict[str, object]:
    """构造测试 manifest 对象。"""

    return {
        "contract_version": "v1",
        "manifest_version": "1",
        "version": "v2.1.0",
        "platform": "linux",
        "release_sequence": 42,
        "rollback_allowed": False,
        "checksum_sha256": "c" * 64,
        "files": [{"path": "app.tar.gz", "size": 128}],
    }


def test_canonical_is_order_independent_and_keeps_algorithm_fields() -> None:
    """验证 canonical 顺序无关、删除 signature 且保留算法字段。"""

    left = {"b": 1, "a": 2, "signature": "old", "signature_algorithm": "Ed25519", "key_id": "test-key"}
    right = {"key_id": "test-key", "signature_algorithm": "Ed25519", "a": 2, "b": 1}

    assert canonicalize(left) == canonicalize(right)
    assert canonicalize(left) == b'{"a":2,"b":1,"key_id":"test-key","signature_algorithm":"Ed25519"}'
    assert "signature_algorithm" in canonical_json_text(left)
    assert '"signature":"old"' not in canonical_json_text(left)


def test_canonical_handles_nested_objects_and_arrays() -> None:
    """验证嵌套对象递归排序且数组顺序保持不变。"""

    first = {"z": [{"b": 2, "a": 1}], "a": {"d": 4, "c": 3}, "tags": {"beta", "alpha"}, "signature": "ignore"}
    second = {"a": {"c": 3, "d": 4}, "tags": ["alpha", "beta"], "z": [{"a": 1, "b": 2}]}

    assert canonicalize(first) == canonicalize(second)
    assert canonical_json_text(first) == '{"a":{"c":3,"d":4},"tags":["alpha","beta"],"z":[{"a":1,"b":2}]}'


def test_keystore_loads_ed25519_key_and_exports_public_key(
    ed25519_key_path: Path,
    second_ed25519_key_path: Path,
) -> None:
    """验证 KeyStore 加载、key_id 和公钥导出。"""

    settings_obj = Settings(ops_private_key_path=backend_relative_path(ed25519_key_path), ops_key_id="test-key")
    keystore = KeyStore.from_settings(settings_obj)
    rotated_keystore = KeyStore(
        private_key_path=ed25519_key_path,
        key_id="test-key",
        additional_private_key_paths={"next-key": second_ed25519_key_path},
        settings_obj=settings_obj,
    )

    public_key_pem = keystore.public_key_pem()

    assert keystore.key_id == "test-key"
    assert keystore.list_key_ids() == ["test-key"]
    assert rotated_keystore.list_key_ids() == ["next-key", "test-key"]
    assert "BEGIN PUBLIC KEY" in public_key_pem
    assert "PRIVATE KEY" not in public_key_pem


def test_keystore_reports_missing_or_wrong_private_key(ed25519_key_path: Path) -> None:
    """验证私钥缺失和算法错误时返回明确错误。"""

    missing_path = RUNTIME_DIR / f"missing_{uuid4().hex}.pem"
    rsa_path = write_private_key_file(rsa.generate_private_key(public_exponent=65537, key_size=2048), f"rsa_{uuid4().hex}.pem")
    invalid_pem_path = RUNTIME_DIR / f"invalid_{uuid4().hex}.pem"
    invalid_pem_path.write_text("not-a-private-key", encoding="utf-8")
    try:
        with pytest.raises(SystemInternalError, match="OPS_KEY_ID 不能为空"):
            KeyStore(private_key_path=ed25519_key_path, key_id="")
        with pytest.raises(SystemInternalError, match="OPS 私钥文件不存在"):
            KeyStore(private_key_path=missing_path, key_id="missing-key")
        with pytest.raises(SystemInternalError, match="OPS 私钥 PEM 格式无效"):
            KeyStore(private_key_path=invalid_pem_path, key_id="invalid-key")
        with pytest.raises(SystemInternalError, match="OPS 私钥不是 Ed25519"):
            KeyStore(private_key_path=rsa_path, key_id="rsa-key")
        with pytest.raises(SystemInternalError, match="轮换 key_id 不能为空"):
            KeyStore(
                private_key_path=ed25519_key_path,
                key_id="test-key",
                additional_private_key_paths={"": ed25519_key_path},
            )
    finally:
        rsa_path.unlink(missing_ok=True)
        invalid_pem_path.unlink(missing_ok=True)

    assert ed25519_key_path.exists()


def test_keystore_unknown_key_id_is_rejected(ed25519_key_path: Path) -> None:
    """验证未知 key_id 不能签名或导出公钥。"""

    keystore = KeyStore(private_key_path=ed25519_key_path, key_id="test-key")

    with pytest.raises(SystemInternalError, match="OPS key_id 未加载"):
        keystore.sign(b"payload", key_id="unknown-key")
    with pytest.raises(SystemInternalError, match="OPS key_id 未加载"):
        keystore.public_key_pem(key_id="unknown-key")


def test_sign_license_roundtrip_and_tamper_failure(ed25519_key_path: Path) -> None:
    """验证 License 签名、独立验签、篡改失败。"""

    settings_obj = Settings(ops_private_key_path=backend_relative_path(ed25519_key_path), ops_key_id="test-key")
    service = create_signing_service(settings_obj)
    public_key_pem = KeyStore.from_settings(settings_obj).public_key_pem()
    signed_license = service.sign_license(sample_license_payload())

    verify_signed_payload(signed_license, public_key_pem)

    tampered_license = dict(signed_license)
    tampered_license["max_users"] = 999
    with pytest.raises(InvalidSignature):
        verify_signed_payload(tampered_license, public_key_pem)

    assert signed_license["signature_algorithm"] == SIGNATURE_ALGORITHM
    assert signed_license["key_id"] == "test-key"
    assert isinstance(signed_license["signature"], str)


def test_sign_manifest_roundtrip_and_reordered_payload_verifies(ed25519_key_path: Path) -> None:
    """验证 manifest 签名与字段乱序后的验签稳定性。"""

    settings_obj = Settings(ops_private_key_path=backend_relative_path(ed25519_key_path), ops_key_id="manifest-key")
    keystore = KeyStore.from_settings(settings_obj)
    service = SigningService(keystore, settings_obj=settings_obj)
    signed_manifest = service.sign_manifest(sample_manifest_payload())
    reordered_manifest = {key: signed_manifest[key] for key in reversed(list(signed_manifest.keys()))}

    verify_signed_payload(signed_manifest, keystore.public_key_pem())
    verify_signed_payload(reordered_manifest, keystore.public_key_pem())

    assert signed_manifest["signature_algorithm"] == SIGNATURE_ALGORITHM
    assert signed_manifest["key_id"] == "manifest-key"


def test_base64url_helpers_roundtrip_without_padding() -> None:
    """验证 Base64URL 无填充编解码。"""

    raw = b"\x00\x01signed-bytes"
    encoded = base64url_encode_without_padding(raw)

    assert "=" not in encoded
    assert base64url_decode_without_padding(encoded) == raw


def test_dev_hmac_guard_rejects_production_switch(ed25519_key_path: Path) -> None:
    """验证 DEV_ALLOW_HMAC 不能在生产环境启用。"""

    production_settings = Settings(
        ops_private_key_path=backend_relative_path(ed25519_key_path),
        ops_key_id="test-key",
        environment="production",
        dev_allow_hmac=True,
    )
    local_settings = Settings(
        ops_private_key_path=backend_relative_path(ed25519_key_path),
        ops_key_id="test-key",
        environment="local",
        dev_allow_hmac=True,
    )

    with pytest.raises(SystemInternalError, match="DEV_ALLOW_HMAC 只能在开发或测试环境启用"):
        validate_dev_hmac_policy(production_settings)
    validate_dev_hmac_policy(local_settings)


def test_hashing_credentials_and_machine_fingerprint() -> None:
    """验证凭据哈希、常量时间比对入口和机器指纹辅助。"""

    expected_abc_hash = hashlib.sha256(b"abc").hexdigest()
    credential_hash = hash_credential("activation-code-demo")
    factors = {"cpu": "cpu-id", "mac": "aa:bb:cc:dd:ee:ff", "board": "board-id", "os": "linux"}
    expected_machine_hash = hashlib.sha256(b"1\ncpu-id\naa:bb:cc:dd:ee:ff\nboard-id\nlinux").hexdigest()
    expected_factor_hashes = {key: hashlib.sha256(value.encode("utf-8")).hexdigest()[:16] for key, value in factors.items()}

    assert sha256_hex("abc") == expected_abc_hash
    assert sha256_hex(b"abc") == expected_abc_hash
    assert credential_hash == sha256_hex("activation-code-demo")
    assert verify_credential("activation-code-demo", credential_hash)
    assert not verify_credential("other-code", credential_hash)
    assert compute_machine_fingerprint_hash("1", factors) == expected_machine_hash
    assert compare_machine_fingerprint(expected_machine_hash.upper(), expected_machine_hash)
    assert compute_factor_hashes(factors) == expected_factor_hashes
    assert factor_hashes_all_match(expected_factor_hashes, dict(expected_factor_hashes))
    assert compare_factor_hashes(expected_factor_hashes, {"cpu": expected_factor_hashes["cpu"], "mac": "0" * 16}) == {
        "board": False,
        "cpu": True,
        "mac": False,
        "os": False,
    }


def main() -> None:
    """演示 P3 测试文件路径。"""

    print(__file__)


if __name__ == "__main__":
    main()
