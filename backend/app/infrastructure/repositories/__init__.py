"""仓储层包。

本包只暴露基础数据访问能力，业务规则由 services 层实现。
"""

from app.infrastructure.repositories.activation_code_repository import ActivationCodeRepository
from app.infrastructure.repositories.admin_repository import AdminRepository, AdminSessionRepository
from app.infrastructure.repositories.audit_repository import AuditRepository
from app.infrastructure.repositories.base import AppendOnlyRepository, BaseRepository
from app.infrastructure.repositories.customer_repository import CustomerRepository
from app.infrastructure.repositories.download_token_repository import DownloadTokenRepository
from app.infrastructure.repositories.instance_repository import InstanceRepository
from app.infrastructure.repositories.instance_token_repository import InstanceTokenRepository
from app.infrastructure.repositories.lease_repository import LeaseRepository
from app.infrastructure.repositories.license_repository import LicenseRepository
from app.infrastructure.repositories.product_repository import CustomerProductBindingRepository, ProductRepository
from app.infrastructure.repositories.request_nonce_repository import RequestNonceRepository
from app.infrastructure.repositories.version_repository import VersionRepository

__all__ = [
    "ActivationCodeRepository",
    "AdminRepository",
    "AdminSessionRepository",
    "AppendOnlyRepository",
    "AuditRepository",
    "BaseRepository",
    "CustomerRepository",
    "DownloadTokenRepository",
    "InstanceRepository",
    "InstanceTokenRepository",
    "LeaseRepository",
    "LicenseRepository",
    "ProductRepository",
    "CustomerProductBindingRepository",
    "RequestNonceRepository",
    "VersionRepository",
]
