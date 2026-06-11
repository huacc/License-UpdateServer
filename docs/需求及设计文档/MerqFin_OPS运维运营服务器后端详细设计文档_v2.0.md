# MerqFin 运维运营服务器（MC-OPS）后端详细设计文档 v2.0

> 文档状态：后端详细设计（Backend Detailed Design）
> 适用范围：MC-OPS 首版落地，兼顾契约演进与规模化扩展
> 项目根目录（建议）：独立 GitHub 仓库 `merqfin-ops-server`
> 输出目录：`docs/需求文档/license&升级`
> 设计方法：MBSE 需求追溯 + DDD 领域分层 + 模块化单体优先，保留服务化演进边界

---

## 文档说明

### 1. 设计输入

本设计基于以下文档进行后端架构细化，需求编号、字段、接口、错误码均以源文档为准，不另起炉灶：

| 输入文档 | 用途 |
|---|---|
| 《MerqFin_OPS运维运营服务器需求文档_v1.0》 | 约束 MC-OPS 的 9 个核心需求（REQ-MC-OPS-01~09）、4 个厂商侧用例（UC-01~04）、非功能指标与验收边界 |
| 《MerqFin_License与升级接口契约_v1.0》（`contract/v1`） | 对客字段、API、文件格式、错误码、Ed25519 签名规范的**唯一基准**，本设计对客面严格遵守 |
| 《MerqFin_OPS运维运营服务器UI交互需求设计文档_v1.0》 | 反推管理后台 API（admin §9）、页面数据结构、管理面字段形态 |
| 《MerqFin_License与升级工程控制需求文档_v1.0》（母文档） | 追溯三方架构（MC-OPS / MC-LCS / MC-APP）、非目标、仓库边界原则 |
| 《MerqFin_本地运维服务与主应用License模块需求文档_v1.0》 | 客户侧对端（被本服务器调用方），用于校准对客 API 的输入输出 |
| 本仓库《MerqFin_OPS运维运营服务器后端架构设计文档_v1.0》 | 本文档的基础逻辑底稿，v2.0 在其架构判断上做详细设计扩展 |

### 2. 设计目标

本设计解决以下问题：

1. 把 OPS 的 9 个需求细化为可落地的后端服务、模块、数据表、接口、任务和部署方案，每个需求都能追溯到具体落地对象。
2. 明确"两个 API 面、一套领域"的边界：对客面 `contract_v1` 严格守契约，管理面 `admin_v1` 服务厂商管理员，共享领域服务但认证与字段约束分离。
3. 把"私钥单一出口"落到代码结构：签发能力收敛到一个安全包，业务层拿不到私钥本体。
4. 把契约 §3.4 的"续租≠续期、四档渐进降级、在线/离线分流"落到数据模型与状态机，从结构上杜绝写错。
5. 明确审计的 append-only 落地方式、脱敏边界与自动落库机制。
6. 给出全量数据表 DDL、全量 API 契约、核心模块接口，做到可以照着开新仓库就能起步。
7. 控制复杂度：模块化单体、本地文件系统存包、单管理员，不过度设计；但分层边界为未来拆分预留。

### 3. 设计边界

OPS 是**低并发的厂商内部系统**：单管理员、几十到几百个客户实例、续租按天/周计、版本发布按月计。设计的第一目标是**清晰、可审计、私钥安全**，而非吞吐或弹性扩展。因此采用"模块化单体 + 轻量后台任务 + 契约先行"的路线。

| 范围 | 首版做法 | 后续演进 |
|---|---|---|
| 服务部署 | FastAPI 模块化单体单进程 | 真实规模触发后再拆 License / Upgrade 子服务 |
| 签名 | Ed25519 私钥单一出口，私钥文件挂载 | 接入 HSM / KMS，私钥不落盘 |
| 升级包存储 | 本地文件系统 + 限时令牌下载 | 对象存储（MinIO/S3）+ CDN |
| 异步处理 | FastAPI BackgroundTasks（计算 checksum、签 manifest） | 真有长任务再引入 Celery + 队列 |
| 管理员 | 单账号 + 会话 | 仅在需要时引入多角色 RBAC |
| 对客认证 | 授权码 / Bearer / 下载令牌，只存哈希 | mTLS / 客户端证书 |
| 数据库 | PostgreSQL 单实例 | 主从 + 定期备份 |

> 设计取舍记录（与契约一致，必须保持）：本产品**不提供整机硬锁**。即使进入 `restricted`，客户查看历史、导出数据、导入新 License、导出机器码始终保留。OPS 侧据此**不签发任何 `locked` 语义**，吊销只让对客状态转 `revoked`，由客户侧降级到 `restricted`。

---

## 1. 需求追溯与能力映射

### 1.1 OPS 需求追溯矩阵

每个 OPS 需求都映射到后端服务、核心模块、API 面。这是本设计的主干，后续各章是它的展开。

| OPS 需求 | 后端服务 | 核心模块 | 对客 API（contract_v1） | 管理 API（admin_v1） |
|---|---|---|---|---|
| REQ-MC-OPS-01 客户与实例管理 | `CustomerService`、`InstanceService` | — | — | `/admin/api/v1/customers/*`、`/instances/*` |
| REQ-MC-OPS-02 API 认证与管理入口保护 | `ApiAuthService`、`AdminAuthService` | `security/api_auth`、`security/admin_auth` | 全部（鉴权前置） | `/admin/api/v1/auth/*` |
| REQ-MC-OPS-03 审计日志 | `AuditService` | `audit/recorder` | 失败审计 | `/admin/api/v1/audits` |
| REQ-MC-OPS-04 服务健康与基础监控 | `HealthService` | — | `/health` | `/admin/api/v1/health` |
| REQ-MC-OPS-05 License 签发 | `LicenseService` | `security/signing`、`security/canonical` | — | `/admin/api/v1/licenses/issue` |
| REQ-MC-OPS-06 在线激活与续租 | `LicenseService`、`LeaseService` | `security/api_auth`、`security/signing` | `/licenses/activations`、`/licenses/leases` | `/admin/api/v1/licenses/{id}/revoke` |
| REQ-MC-OPS-07 离线 License 生成 | `LicenseService`、`MachineCodeService` | `security/signing`、`machinecode/parser` | — | `/admin/api/v1/licenses/machine-code/parse`、`/offline-issue`、`/{id}/download` |
| REQ-MC-OPS-08 版本发布与升级包管理 | `VersionService` | `security/signing`、`package/checksum` | — | `/admin/api/v1/versions/*` |
| REQ-MC-OPS-09 检查更新与下载授权 | `UpdateService`、`DownloadService` | `version/compatibility`、`security/api_auth` | `/updates/check`、`/updates/download-grant`、包下载端点 | — |

### 1.2 用例追溯

| 用例 | 来源 | 涉及需求 | 后端编排落地 |
|---|---|---|---|
| UC-01 维护客户与实例 | OPS §3.1 | REQ-01 | 管理面 CustomerService + InstanceService CRUD |
| UC-02 签发或续期 License | OPS §3.1 | REQ-05, REQ-07 | 管理面 LicenseService.issue / offline_issue |
| UC-03 发布升级版本 | OPS §3.1 | REQ-08 | 管理面 VersionService 全生命周期 |
| UC-04 查看审计日志 | OPS §3.1 | REQ-03 | 管理面 AuditService.search |
| UC-05 在线激活（OPS 段） | 契约 §5.3 | REQ-06 | 对客 LicenseService.activate |
| UC-06 离线激活（OPS 段） | 契约 §4 | REQ-07 | 管理面机器码解析 + 离线签发 |
| UC-09 检查并升级（OPS 段） | 契约 §5.5/5.6 | REQ-09 | 对客 UpdateService.check + DownloadService.grant |
| UC-10 离线导入升级包（OPS 段） | 契约 §7 | REQ-08 | 管理面 VersionService 发布 + manifest 签名（线下交付） |

### 1.3 契约对接追溯

OPS 作为契约里 3 个文件格式的生产/消费方、1 套 API 的服务方。下表把契约逐条钉到本服务器的落地点：

| 契约对象 | 契约章节 | OPS 角色 | 落地点 |
|---|---|---|---|
| License 文件（契约 A） | §3 | 生产方 | `LicenseService.build_license_object` + `SigningService.sign_license` |
| 机器码文件（契约 B） | §4 | 消费方 | `MachineCodeService.parse` |
| 升级包 manifest（契约 C） | §7 | 生产方 | `VersionService.build_manifest` + `SigningService.sign_manifest` |
| OPS API（接口①） | §5 | 服务方 | `api/contract_v1/*` |
| 签名与密钥 | §2 | 私钥持有方 | `security/keystore` + `security/signing` + `security/canonical` |
| 错误码 | §8 | 触发方（OPS 侧错误码） | `core/errors` + 统一异常处理器 |
| 渐进降级策略 | §3.4 | 签发时写入 | `degradation_policy` 字段，签入 License |

### 1.4 管理后台 UI 追溯（admin_v1 来源）

管理面 API 以 UI 文档 §9 为实现依据。UI 用 camelCase（`customerId`/`expiresAt`），对客面用 snake_case（契约规定）。**命名边界**：数据层与对客面统一 snake_case；管理面 schema 层做 camelCase 出入参转换，由 Pydantic `alias_generator` 统一处理，领域层不感知。

| UI 页面 | 后端 admin API | 服务 |
|---|---|---|
| 客户管理 | `/admin/api/v1/customers` | CustomerService |
| 实例管理 | `/admin/api/v1/instances` | InstanceService |
| License 管理（签发/离线/吊销/下载） | `/admin/api/v1/licenses/*` | LicenseService |
| 版本发布 | `/admin/api/v1/versions/*` | VersionService |
| 审计日志 | `/admin/api/v1/audits` | AuditService |
| 健康监控 | `/admin/api/v1/health` | HealthService |
| 管理员登录/改密 | `/admin/api/v1/auth/*` | AdminAuthService |

---

## 2. 总体架构

### 2.1 后端总体架构图

```mermaid
graph TB
    LCS[客户侧 MC-LCS<br/>机器自动调用]
    Admin[厂商管理员浏览器<br/>人工操作]

    subgraph API[API 层]
        CAPI[contract_v1<br/>对客面 · 契约§5]
        AAPI[admin_v1<br/>管理面 · UI§9]
    end

    subgraph DOMAIN[领域 / 服务层]
        Cust[CustomerService]
        Inst[InstanceService]
        Lic[LicenseService]
        Lease[LeaseService]
        Ver[VersionService]
        Upd[UpdateService]
        Dl[DownloadService]
        Mc[MachineCodeService]
        Audit[AuditService]
        Health[HealthService]
    end

    subgraph SEC[安全模块 security/ ★私钥单一出口]
        Canon[canonical 规范化JSON]
        Sign[signing Ed25519签名]
        Keys[keystore 私钥/公钥]
        AAuth[admin_auth]
        PAuth[api_auth]
    end

    subgraph INFRA[持久层 / 基础设施]
        Repo[Repository · SQLAlchemy 2.0]
        FS[本地文件系统<br/>升级包/License文件]
    end

    PG[(PostgreSQL)]

    LCS -->|HTTPS 授权码/Bearer/令牌| CAPI
    Admin -->|会话 Cookie/JWT| AAPI

    CAPI --> DOMAIN
    AAPI --> DOMAIN

    Lic --> Sign
    Ver --> Sign
    Mc --> Canon
    Sign --> Canon
    Sign --> Keys
    CAPI -.鉴权.-> PAuth
    AAPI -.鉴权.-> AAuth

    DOMAIN --> Repo
    Ver --> FS
    Dl --> FS
    Repo --> PG
```

**关键模块**：SigningService（私钥唯一出口）、Canonical（契约 §2.3 规范化）、KeyStore（密钥与轮换）、ApiAuth（对客凭据校验）、AuditRecorder（append-only 审计）。

### 2.2 架构原则

| 原则 | 后端落地 |
|---|---|
| 两面一域 | 对客面 `contract_v1` 与管理面 `admin_v1` 是两个 APIRouter，共享同一批领域服务；禁止管理面绕过领域服务直接写库，禁止对客面返回契约未登记字段 |
| 私钥单一出口 | 所有签名能力收敛到 `security/signing`，`signing.py` 之外的模块不得 import keystore 或读私钥路径 |
| 契约先行 | 对客字段/接口/错误码改动，必须先升契约版本再实现；对客 DTO 与管理 DTO 在 schema 层物理分离 |
| 服务与模块分离 | 服务持有业务生命周期、状态、持久化、审计；模块（security/machinecode/package）无业务主状态，可被多服务复用 |
| 续租≠续期 | `leases` 独立表，续租只刷租约心跳与可信时间，结构上无法触碰 `licenses.expires_at` |
| 服务端权威状态 | License 状态由服务端计算下发，不信任客户端本地时间 |
| 审计不可变 | `audit_logs` append-only，无 update/delete 入口，敏感参数只存摘要 |
| 不过度设计 | 模块化单体、本地存储、单管理员；分层边界为拆分预留 |

### 2.3 分层架构

```mermaid
graph TD
    I["Interface / API 层<br/>contract_v1 + admin_v1 + schemas + deps + middleware"]
    A["Service 层<br/>业务生命周期 / 事务边界 / 审计 / 签名编排"]
    D["Domain 层<br/>实体 / 状态机 / 领域规则（不依赖框架）"]
    M["Module 层<br/>security / machinecode / package / version规则"]
    Infra["Infrastructure 层<br/>Repository / DB / 文件系统"]

    I --> A
    A --> D
    A --> M
    A --> Infra
    M --> D
    Infra --> D
```

层间约束：

1. `api` 只处理 HTTP、鉴权依赖、DTO 转换，不直接写库。
2. `service` 负责事务、状态计算、权限、审计、签名编排，是**唯一写库入口**。
3. `domain`（状态机、降级规则、版本兼容规则）不依赖 FastAPI / SQLAlchemy。
4. `module`（security/machinecode/package）提供可复用能力，依赖抽象。
5. `infrastructure`（repository）只做无业务逻辑的数据访问，不反向调用 api。

### 2.4 服务与模块边界定义

| 类型 | 判定标准 | 示例 |
|---|---|---|
| 服务 Service | 拥有业务状态、数据库表、生命周期、审计、签名编排 | `LicenseService`、`VersionService`、`LeaseService` |
| 模块 Module | 实现可复用能力，无业务主状态，可被多服务调用 | `SigningService`、`Canonical`、`MachineCodeParser`、`CompatibilityChecker` |
| 后台任务 Task | 承接计算型操作（checksum/签名），回写状态 | `compute_checksum_and_sign_manifest` |
| Repository | 无业务逻辑的数据访问 | `LicenseRepository`、`AuditRepository`（仅 append） |

判定说明：OPS 几乎没有"秒级耗时的在线业务流程"——签发/续租都是毫秒级。唯一的耗时点是**上传升级包后计算 SHA-256 + 签 manifest**（几百 MB 文件），这一步用 FastAPI BackgroundTasks 异步化，回写 `versions.state`。因此 OPS **不需要 Celery + RabbitMQ 这套重型异步栈**，这是与 DataFabric 的关键差异。

### 2.5 后端运行时视图

#### 在线激活运行时（对客面）

```mermaid
sequenceDiagram
    participant LCS as 客户侧 LCS
    participant API as contract_v1/licenses
    participant Auth as ApiAuthService
    participant Svc as LicenseService
    participant Lease as LeaseService
    participant Sign as SigningService(私钥)
    participant DB as PostgreSQL

    LCS->>API: POST /licenses/activations (授权码+指纹摘要)
    API->>Auth: 校验授权码哈希 + 实例状态
    Auth-->>API: 通过 / LIC-1001·1002·1003
    API->>Svc: activate(权益参数)
    Svc->>Svc: 组装 License dict (契约§3)
    Svc->>Sign: sign_license(dict)
    Sign-->>Svc: 带 signature 的 License
    Svc->>Lease: 创建首个 lease(version=1, server_time=now)
    Svc->>DB: 落库 license + lease + 审计(license.activate)
    Svc-->>API: { status:"activated", license, lease }
    API-->>LCS: 200 + 签名 License
```

#### 版本发布运行时（管理面 + 后台任务）

```mermaid
sequenceDiagram
    participant Admin as 管理员
    participant API as admin_v1/versions
    participant Svc as VersionService
    participant BG as BackgroundTask
    participant Sign as SigningService(私钥)
    participant FS as 文件系统
    participant DB as PostgreSQL

    Admin->>API: POST /versions (创建版本 draft)
    API->>Svc: create_version()
    Svc->>DB: insert version(state=draft)
    Admin->>API: POST /versions/{id}/package (上传升级包)
    API->>FS: 流式落盘 storage/packages/
    API->>Svc: attach_package()
    Svc->>BG: 异步: 计算SHA-256 + 组装manifest + 签名
    Svc-->>Admin: 202 state=processing
    BG->>Sign: sign_manifest(dict)
    BG->>DB: 回写 checksum + signed_manifest + state=ready
    Admin->>API: POST /versions/{id}/publish
    API->>Svc: publish() → state=published + 审计(version.publish)
```

---

## 3. 技术选型与决策

### 3.1 核心技术栈

| 类别 | 选型 | 选择理由 | 替代与演进 |
|---|---|---|---|
| Web 框架 | FastAPI + Uvicorn（生产 gunicorn+uvicorn worker） | Pydantic 契约强、异步原生、对客/管理双 router 清晰 | 拆服务仍用 FastAPI |
| ORM | SQLAlchemy 2.0（declarative + Mapped）+ asyncpg + Alembic | 类型友好、异步、迁移成熟 | 复杂查询用 Core |
| 数据库 | PostgreSQL 16+ | 事务、JSONB（存 features/降级策略/签名成品）、可靠 | 主从 + 备份 |
| 签名 | `cryptography` 库的 Ed25519 | 契约 §2.2 固定算法，标准库级实现 | HSM/KMS |
| 密码哈希 | argon2-cffi（或 passlib[bcrypt]） | 管理员口令安全存储 | — |
| 文件存储 | 本地文件系统 + FastAPI FileResponse / X-Accel-Redirect | 单机私有化交付足够，大文件不进内存 | MinIO/S3 |
| 异步 | FastAPI BackgroundTasks | 仅 checksum+签 manifest 一处耗时 | Celery（规模触发后） |
| 配置 | pydantic-settings + 环境变量 | 私钥路径/令牌有效期/存储路径全外置 | — |
| 日志 | structlog（结构化）+ request_id 串联 | 契约非功能"结构化日志可串联" | OpenTelemetry |
| 测试 | pytest + pytest-asyncio + httpx + testcontainers(pg) | 覆盖服务/库/契约/E2E | CI 分层 |

### 3.2 签名算法决策（关键）

#### 3.2.1 为什么必须从 HMAC 切到 Ed25519

现有 `backend/system/system_service.py` 用 HMAC-SHA256 + 对称密钥 `TRANSLATE_SIGNING_KEY`。对称密钥意味着**验签方必须持有同一把密钥**——客户侧一旦拿到就能伪造 License。这违背母文档与 OPS 需求 §4.1 的硬约束"私钥不进入客户环境"。

契约 §2.2 因此规定 `contract/v1` 起一律 Ed25519 非对称签名：私钥只在 OPS，公钥内置客户侧 LCS 验签。对称实现仅作 dev 降级开关，不得交付。

```python
# 选型对比
HMAC-SHA256（旧）：  验签需同密钥 → 客户侧可伪造 → 不合规
Ed25519（契约）：    私钥签 / 公钥验 → 客户侧只验不签 → 合规 ✅
```

#### 3.2.2 规范化 JSON 是双仓硬契约

签名前必须把对象规范化（契约 §2.3），OPS 签名方与 LCS 验签方才能得到同一段字节。规范化算法本身要进契约文档并版本化，任何一侧改动都是破坏性变更。

```python
def canonicalize(obj: dict) -> bytes:
    """契约 §2.3：删 signature → 递归 key 升序 → 无多余空白 → UTF-8。
    保留 signature_algorithm 与 key_id。"""
    payload = {k: v for k, v in obj.items() if k != "signature"}
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return text.encode("utf-8")
```

> UI 文档 §4.3 实例详情处出现过 "RSA-2048/SHA-256" 字样，与契约 §2.2 的 Ed25519 冲突。**以契约为准**，统一 Ed25519；UI 那处按笔误处理，需在 UI 文档勘误。

### 3.3 存储与异步决策

| 决策点 | 方案 | 理由 |
|---|---|---|
| 升级包存储 | 本地文件系统 `storage/packages/`，DB 只存路径+checksum | 单机私有化交付，几百 MB~GB 包不进库、不进内存 |
| License 文件 | DB 存 `signed_payload`（JSONB 成品），按需生成 `.mflic` 下载 | 成品即公开可分发，重下载不重签 |
| checksum+签名 | 上传后用 BackgroundTask 异步算，回写 state | 唯一耗时点，不阻塞 HTTP，但不值得引入 Celery |
| 下载授权 | 限时 download_token（只存哈希），FileResponse 流式 | 契约 §5.6，防盗链；大文件 sendfile |

### 3.4 与现有兼容实现的迁移（契约 §9）

OPS 是新仓库，不复用旧代码，但字段命名对齐 `contract/v1` 以便双仓互操作。下表为迁移映射（仅作字段命名参照，OPS 直接按右列实现）：

| 现有实现 | contract/v1（OPS 采用） | 处理 |
|---|---|---|
| HMAC-SHA256 | Ed25519 非对称 | 直接用新算法 |
| `license_version` | `contract_version` + `edition` | 重构 |
| `valid_until` | `expires_at` | 重命名 |
| `bound_device` | `machine_fingerprint_hash` | 重命名 |
| `feature_flags[{name,enabled,desc}]` | `features: string[]` | 扁平化，仅存启用项 |
| `_get_device_fingerprint`（仅 Linux） | 契约 §4 机器码 + 跨平台因子 | OPS 只解析，不采集 |
| `LIC-0001/0002/0003`、`SYS-0001/0002` | `LIC-1007/1002/1005`、`UPG-2001/2005` | 错误码映射 |


---

## 4. 后端工程目录设计

从空项目开始，独立仓库根目录建议 `merqfin-ops-server`。目录按"两面一域 + 安全单出口"组织。

```text
merqfin-ops-server/
├── app/
│   ├── main.py                      # FastAPI 实例、生命周期、双 router 挂载、异常处理器
│   ├── settings.py                  # pydantic-settings：私钥路径/存储路径/令牌有效期/DB
│   ├── dependencies.py              # get_db / current_admin / verify_api_credential
│   ├── api/
│   │   ├── contract_v1/             # 对客面（契约 §5，snake_case，严格守契约）
│   │   │   ├── router.py            # 汇总路由，前缀 /api/contract/v1
│   │   │   ├── licenses.py          # activations / leases
│   │   │   ├── updates.py           # check / download-grant
│   │   │   ├── downloads.py         # 带令牌的升级包下载端点
│   │   │   ├── health.py            # /health
│   │   │   └── schemas.py           # 对客 DTO（字段名 = 契约原文，禁止多余字段）
│   │   ├── admin_v1/                # 管理面（UI §9，camelCase 出入参）
│   │   │   ├── router.py            # 汇总路由，前缀 /admin/api/v1
│   │   │   ├── customers.py
│   │   │   ├── instances.py
│   │   │   ├── licenses.py          # issue / offline-issue / machine-code/parse / revoke / download
│   │   │   ├── versions.py          # 创建/上传/manifest/发布/下架
│   │   │   ├── audits.py
│   │   │   ├── health.py
│   │   │   ├── auth.py              # 管理员登录/登出/改密
│   │   │   └── schemas.py           # 管理 DTO（Pydantic alias_generator=to_camel）
│   │   └── middleware/
│   │       ├── request_context.py   # 注入 request_id，贯穿日志与审计
│   │       ├── error_handler.py     # OpsError → 契约 §8 错误响应体
│   │       └── access_log.py        # 结构化访问日志（脱敏）
│   ├── services/                    # 应用服务层：唯一写库入口 + 审计 + 签名编排
│   │   ├── customer_service.py
│   │   ├── instance_service.py
│   │   ├── license_service.py       # 签发 / 在线激活 / 离线签发 / 吊销 / 状态计算
│   │   ├── lease_service.py         # 在线续租（独立于 expires_at）
│   │   ├── version_service.py       # 版本生命周期 + manifest
│   │   ├── update_service.py        # 检查更新 + 兼容/授权判定
│   │   ├── download_service.py      # 下载令牌签发与校验
│   │   ├── machine_code_service.py  # 机器码解析
│   │   ├── audit_service.py         # append-only 审计写入与检索
│   │   ├── api_auth_service.py      # 对客凭据校验
│   │   ├── admin_auth_service.py    # 管理员认证、会话、限流
│   │   └── health_service.py
│   ├── domain/                      # 领域层：不依赖框架
│   │   ├── entities/
│   │   │   ├── customer.py
│   │   │   ├── instance.py
│   │   │   ├── license.py
│   │   │   ├── lease.py
│   │   │   ├── version.py
│   │   │   └── audit.py
│   │   ├── value_objects/
│   │   │   ├── edition.py            # trial/standard/enterprise
│   │   │   ├── license_state.py      # issued/valid/expiring_soon/expired/revoked
│   │   │   ├── degradation_policy.py # 契约 §3.4 值对象
│   │   │   └── version_no.py         # 语义化版本比较
│   │   └── rules/
│   │       ├── license_state_rules.py    # 服务端权威状态计算
│   │       ├── degradation_rules.py      # 四档降级判定
│   │       └── compatibility_rules.py    # min/max 兼容 + requires_feature
│   ├── modules/                     # 可复用能力模块（无业务主状态）
│   │   ├── security/                # ★ 私钥相关全部收敛于此
│   │   │   ├── canonical.py         # 契约 §2.3 规范化 JSON
│   │   │   ├── signing.py           # ★私钥唯一出口：sign_license / sign_manifest
│   │   │   ├── keystore.py          # 私钥/公钥加载、key_id、轮换
│   │   │   ├── hashing.py           # 授权码/令牌哈希、机器指纹比对
│   │   │   ├── admin_auth.py        # 口令 argon2、会话签发/校验
│   │   │   └── api_auth.py          # 授权码/Bearer/下载令牌校验
│   │   ├── machinecode/
│   │   │   └── parser.py            # 契约 §4 机器码文件解析与校验
│   │   ├── package/
│   │   │   ├── checksum.py          # 流式 SHA-256
│   │   │   └── storage.py           # 本地文件系统读写、限时下载
│   │   └── observability/
│   │       └── logging.py           # structlog 配置
│   ├── infrastructure/
│   │   ├── database/
│   │   │   ├── session.py           # async engine / session
│   │   │   ├── base.py              # DeclarativeBase
│   │   │   ├── models.py            # SQLAlchemy ORM（12 张表，含 instance_tokens / request_nonces）
│   │   │   └── migrations/          # Alembic
│   │   └── repositories/
│   │       ├── customer_repository.py
│   │       ├── instance_repository.py
│   │       ├── license_repository.py
│   │       ├── lease_repository.py
│   │       ├── version_repository.py
│   │       ├── activation_code_repository.py
│   │       ├── download_token_repository.py
│   │       ├── instance_token_repository.py  # instance_token 哈希存取、轮换/吊销（契约 §2.4）
│   │       ├── request_nonce_repository.py   # (instance_id,nonce) 防重放去重（契约 §2.5）
│   │       ├── audit_repository.py   # 仅 append，无 update/delete
│   │       └── admin_repository.py
│   ├── tasks/
│   │   └── package_tasks.py         # 计算 checksum + 组装/签名 manifest（BackgroundTask）
│   └── bootstrap/
│       ├── seed_admin.py            # 初始化单管理员
│       └── health_checks.py
├── keys/                            # 私钥目录（部署挂载，受限权限，不入库不入仓库）
├── storage/
│   ├── packages/                    # 升级包
│   └── licenses/                    # 生成的 .mflic（可选缓存）
├── tests/
│   ├── unit/                        # 状态机/降级/兼容/签名规范化
│   ├── integration/                 # 服务 + 库（testcontainers pg）
│   ├── contract/                    # 对客 API 契约一致性（字段/错误码）
│   └── e2e/                         # 端到端业务流
├── alembic.ini
├── pyproject.toml
├── .env.example
└── README.md
```

> **领域包内分层约定**：`services/*` 是唯一写库入口并负责调用审计与签名；`infrastructure/repositories/*` 只做无业务逻辑的数据访问；`api/*/schemas.py` 把"对客 DTO"和"管理 DTO"物理分开，避免契约字段泄漏到管理面或反之。`modules/security/` 是私钥单一出口，评审时重点盯防外部 import。


---

## 5. 服务详细设计

### 5.1 服务总览

OPS 的"服务"判定标准与 DataFabric 不同：DataFabric 的服务靠"是否秒级耗时"区分，OPS 的在线流程几乎都是毫秒级。OPS 的服务边界按**业务生命周期 + 是否编排签名/审计**来切：凡是要组装契约对象、调用私钥签名、写审计、做状态计算的，就是服务；纯 CRUD 的客户/实例也单列服务，因为它们承载停用护栏这一业务规则。

| 服务 | 所属面 | 主要职责 | 是否编排签名 | 持久化对象 | 关联需求 |
|---|---|---|---|---|---|
| `CustomerService` | 管理面 | 客户 CRUD、停用护栏 | 否 | customers | REQ-01 |
| `InstanceService` | 管理面 | 实例 CRUD、指纹绑定、心跳/版本回写 | 否 | instances | REQ-01 |
| `LicenseService` | 双面 | 组装/签发 License、状态机、吊销、激活、离线签发 | **是** | licenses | REQ-05/06/07 |
| `LeaseService` | 对客 | 在线续租、吊销感知、可信时间下发（续租≠续期） | 否 | leases | REQ-06 |
| `MachineCodeService` | 管理面 | 解析机器码文件、格式校验、实例比对 | 否 | （读 instances） | REQ-07 |
| `VersionService` | 管理面 | 版本生命周期、升级包元数据、manifest 签名、发布下架 | **是** | versions | REQ-08 |
| `UpdateService` | 对客 | 检查更新、版本兼容判定、授权过滤 | 否 | （读 versions） | REQ-09 |
| `DownloadService` | 对客 | 下载授权令牌签发、限时校验、流式下载 | 否 | download_tokens | REQ-09 |
| `AuditService` | 双面 | append-only 审计落库、检索、脱敏 | 否 | audit_logs | REQ-03 |
| `ApiAuthService` | 对客 | 授权码/Bearer/令牌校验，失败审计 | 否 | activation_codes | REQ-02 |
| `AdminAuthService` | 管理面 | 单管理员登录、口令哈希、会话、限流 | 否 | admins | REQ-02 |
| `HealthService` | 双面 | DB/存储/最近失败数自检 | 否 | — | REQ-04 |

**非服务对象**（模块/Repository）：

| 对象 | 类型 | 说明 |
|---|---|---|
| 签名能力 | Module `security/signing` | 私钥单一出口，被 License/Version 服务调用 |
| 规范化 | Module `security/canonical` | 契约 §2.3，签名前置 |
| 密钥管理 | Module `security/keystore` | 私钥加载、key_id、轮换 |
| 机器码解析 | Module `machinecode/parser` | 无状态解析，被 MachineCodeService 包装 |
| 版本兼容判定 | Module `version/compatibility` | min/max 范围 + feature 判定纯函数 |
| checksum 计算 | Module `package/checksum` | SHA-256 流式计算 |
| 各表数据访问 | Repository | 无业务逻辑 CRUD |

### 5.2 服务依赖矩阵

#### 5.2.1 依赖关系图

```mermaid
graph LR
    Lic[LicenseService]
    Lease[LeaseService]
    Inst[InstanceService]
    Cust[CustomerService]
    Mc[MachineCodeService]
    Ver[VersionService]
    Upd[UpdateService]
    Dl[DownloadService]
    Audit[AuditService]
    PAuth[ApiAuthService]
    Sign[SigningService 模块]

    Lic -->|签名| Sign
    Ver -->|签名| Sign
    Lic -->|读实例/客户状态| Inst
    Lease -->|读 license/实例| Lic
    Mc -->|比对实例| Inst
    Upd -->|读版本| Ver
    Dl -->|读版本+令牌| Ver
    PAuth -->|读授权码/实例| Inst
    Lic -->|写审计| Audit
    Ver -->|写审计| Audit
    Lease -->|写审计| Audit
    Dl -->|写审计| Audit
```

#### 5.2.2 依赖矩阵

`R` = 只读依赖，`W` = 写/状态变更，`S` = 调用签名模块，`A` = 写审计。

| 服务 | Customer | Instance | License | Lease | Version | Audit | Signing |
|---|---|---|---|---|---|---|---|
| CustomerService | - | | | | | A | |
| InstanceService | R | - | | | | A | |
| LicenseService | R | R/W | - | | | A | S |
| LeaseService | | R/W | R | - | | A | |
| MachineCodeService | | R | | | | A | |
| VersionService | | | | | - | A | S |
| UpdateService | | R | R | | R | | |
| DownloadService | | R | R | | R | A | |

**边界约束**：

1. **服务不直接操作数据库**：所有数据访问经 Repository。
2. **只有 LicenseService 和 VersionService 能调用 SigningService**；其它服务拿不到私钥，也无签名需求。
3. **LeaseService 绝不写 `licenses.expires_at`**：续租只 insert/update lease 行。这是契约 §3.4.4「续租≠续期」的代码级护栏。
4. **对客服务（Lease/Update/Download）不得返回契约未登记字段**；管理面服务可返回运营字段。
5. **AuditService 只 append**：无 update/delete 方法，从接口层面杜绝篡改。
6. **停用护栏集中在 InstanceService.assert_active**，被激活、续租统一调用，避免每处各判一次。
7. **对客凭据与防重放收敛在 ApiAuthService**：`instance_token` 签发/校验/轮换/吊销/重置（写 `instance_tokens`，只存哈希）与 `(instance_id, nonce)` 防重放记忆（写 `request_nonces`）统一由 ApiAuthService 管，Lease/Update/Download 服务进入时身份与新鲜度已确认（契约 §2.4 / §2.5）。


### 5.3 LicenseService（核心）

#### 5.3.1 职责

追溯：

| 来源 | 内容 |
|---|---|
| REQ-MC-OPS-05 | License 签发：客户/实例/权益→签名 License |
| REQ-MC-OPS-06 | 在线激活：授权码→签发 License + 首个 lease |
| REQ-MC-OPS-07 | 离线签发：机器码解析结果→离线 License |
| 契约 §3 | License 文件格式（生产方） |

**核心职责**：

1. **组装 License 对象**：按契约 §3 字段拼装，写入 `degradation_policy`（契约 §3.4），以及 `fingerprint_schema_version` 与 `factor_hashes`（契约 §2.6，离线签发时原样签入）。
2. **编排签名**：调用 `SigningService.sign_license`，业务层不碰私钥。
3. **状态机计算**：`compute_state(license, now)` 服务端权威计算，对客与管理面复用。
4. **在线激活**：校验通过后**原子 CAS 消费激活码**（契约 §2.5.2）+ 签发 + 创建首个 lease + **生成 `instance_token`（CSPRNG，只存哈希，明文随响应一次性下发，契约 §2.4）**。
5. **离线签发**：基于机器码解析结果签发 `mode=offline` License。
6. **吊销**：置 `state=revoked`，使下次续租感知，并**吊销该实例所有 `instance_token`**（契约 §2.4.3）。

**非职责**：

1. ❌ 续租 → `LeaseService`（且续租绝不改 expires_at）。
2. ❌ 授权码校验 → `ApiAuthService`。
3. ❌ 机器码解析 → `MachineCodeService`。
4. ❌ 私钥操作 → `security/signing`（只调用，不实现）。

#### 5.3.2 关键接口

```python
class LicenseService:
    """License 签发与状态机（编排签名 + 审计）"""

    async def issue(self, cmd: "IssueLicenseCommand", actor: "Admin") -> "LicenseRecord":
        """管理面在线签发。流程：校验客户/实例 active → 组装 License dict
        → SigningService.sign_license → 落库 + 审计(license.issue)。"""

    async def activate(self, cmd: "ActivateCommand") -> "ActivationResult":
        """对客在线激活（被 contract API 调用）。前置 ApiAuthService 已校验授权码。
        流程：nonce/request_time 新鲜度校验（契约 §2.5.1）→ 激活码原子 CAS 消费（契约 §2.5.2）
        → 组装 License（含 fingerprint_schema_version/factor_hashes，契约 §2.6）→ 签名
        → 落库 license + LeaseService.open_first_lease
        → 生成 instance_token（CSPRNG，只存哈希，明文随响应一次性下发，契约 §2.4）→ 审计。
        返回结构含 `instance_token`（契约 §5.3）。"""

    async def offline_issue(self, cmd: "OfflineIssueCommand", actor: "Admin") -> "LicenseRecord":
        """离线签发。machine-code 已由 MachineCodeService 解析。
        degradation_policy.mode=offline, lease_required=false。"""

    async def revoke(self, license_id: str, reason: str, actor: "Admin") -> None:
        """吊销。置 state=revoked + revoked_at + reason；不删记录。
        下一次续租 LeaseService 据此返回 revoked。"""

    def compute_state(self, lic: "License", now: datetime) -> str:
        """服务端权威状态计算。优先级 revoked > expired > expiring_soon > valid。
        纯函数，不查库，对客/管理面复用。"""

    def build_license_object(self, cmd) -> dict:
        """组装契约 §3 License dict（未签名）。集中此处保证字段与契约一致。"""

    async def get_download_payload(self, license_id: str) -> dict:
        """取已签名成品 signed_payload 供 .mflic 下载（重下载不重签）。"""
```

#### 5.3.3 数据内容

| 数据 | 存储 | 说明 | 访问 |
|---|---|---|---|
| License 记录 | `licenses` | 契约 §3 全字段 + 服务端 state | LicenseRepository |
| 签名成品 | `licenses.signed_payload` (JSONB) | 含 signature 的完整对象，公开可分发 | LicenseRepository |
| 降级策略 | `licenses.degradation_policy` (JSONB) | 契约 §3.4 整体存入 | LicenseRepository |
| 首个租约 | `leases` | 激活时由 LeaseService 创建 | LeaseService |

#### 5.3.4 类图

```mermaid
classDiagram
    class LicenseService {
        +issue(cmd, actor) LicenseRecord
        +activate(cmd) ActivationResult
        +offline_issue(cmd, actor) LicenseRecord
        +revoke(id, reason, actor) void
        +compute_state(lic, now) str
        +build_license_object(cmd) dict
    }
    class SigningService {
        +sign_license(dict) dict
        +sign_manifest(dict) dict
    }
    class LicenseRepository {
        +insert(license) str
        +get(id) License
        +set_state(id, state, reason) void
    }
    class LeaseService {
        +open_first_lease(license_id, instance_id) Lease
    }
    class InstanceService {
        +assert_active(instance_id) void
    }
    class AuditService {
        +record(action, ctx, refs) void
    }

    LicenseService --> SigningService : 编排签名(私钥不外泄)
    LicenseService --> LicenseRepository : 落库/读取
    LicenseService --> LeaseService : 激活时建首租约
    LicenseService --> InstanceService : 停用护栏
    LicenseService --> AuditService : 审计
    note for LicenseService "唯一能调用 sign_license 的服务之一\n绝不直接写 leases"
    note for SigningService "私钥单一出口\n业务层只传 dict 拿回带签名 dict"
```

#### 5.3.5 在线激活时序

```mermaid
sequenceDiagram
    participant API as contract_v1/licenses
    participant Auth as ApiAuthService
    participant Svc as LicenseService
    participant Inst as InstanceService
    participant Sign as SigningService(私钥)
    participant Lease as LeaseService
    participant DB as PostgreSQL

    API->>Auth: 校验授权码哈希 + nonce/request_time 新鲜度(§2.5)
    Auth->>Inst: assert_active(instance)
    Inst-->>Auth: ok / LIC-1003 / SVC-3003·3004
    Auth-->>API: 授权码权益
    API->>Svc: activate(cmd)
    Svc->>Auth: CAS 消费激活码(0 行→LIC-1001)
    Svc->>Svc: build_license_object (契约§3, 含指纹算法版本/factor_hashes)
    Svc->>Sign: sign_license(dict)
    Sign->>Sign: canonicalize → Ed25519 → Base64URL
    Sign-->>Svc: 带 signature 的 License
    Svc->>Lease: open_first_lease(version=1, server_time=now)
    Svc->>Auth: issue_instance_token(CSPRNG, 只存哈希)
    Auth-->>Svc: instance_token 明文(仅此一次)
    Svc->>DB: insert license + lease + instance_token 哈希 + 审计(license.activate)
    Svc-->>API: { status:"activated", license, instance_token, lease }
```

#### 5.3.6 激活伪代码

```python
async def activate(self, cmd: ActivateCommand) -> ActivationResult:
    # 中文注释：授权码已由 ApiAuthService 校验通过，这里拿到的是已解析的权益
    async with self.audit.audited("license.activate", ctx=cmd.ctx,
                                  instance_id=cmd.instance_id) as rec:
        # 中文注释：防重放新鲜度校验（契约 §2.5.1）——request_time 偏差 >±300s 抛 SVC-3003；
        #          (instance_id, nonce) 在新鲜度窗口内重复抛 SVC-3004
        await self.api_auth.assert_fresh(cmd.instance_id, cmd.nonce, cmd.request_time)

        # 中文注释：停用护栏 —— 客户或实例停用则拒绝（REQ-01 验收项）
        await self.instances.assert_active(cmd.instance_id)  # 失败抛 LIC-1003

        # 中文注释：指纹比对（实例已绑定时），不匹配拒绝
        await self.instances.assert_fingerprint(cmd.instance_id,
                                                cmd.machine_fingerprint_hash)  # LIC-1002

        # 中文注释：激活码原子 CAS 消费（契约 §2.5.2）——
        #          UPDATE activation_codes SET status='used' WHERE code_hash=? AND status='unused'
        #          受影响 0 行视为已用 → LIC-1001；杜绝并发激活同一码
        await self.api_auth.consume_activation_code(cmd.code_hash)  # 0 行抛 LIC-1001

        # 中文注释：按契约 §3 组装 License dict，写入降级策略（在线 mode=online）、
        #          指纹算法版本与分因子摘要（契约 §2.6）
        license_obj = self.build_license_object(cmd, mode="online")

        # 中文注释：私钥单一出口 —— 业务层只传 dict，拿回带 signature 的成品
        signed = self.signing.sign_license(license_obj)

        # 中文注释：落库 license 成品 + 首个租约（version=1，下发可信时间）
        license_id = await self.repo.insert(signed, state="valid")
        lease = await self.leases.open_first_lease(
            license_id=license_id, instance_id=cmd.instance_id, server_time=utcnow())

        # 中文注释：生成 instance_token（CSPRNG，≥32B Base64URL），只存哈希，明文随响应一次性下发（契约 §2.4）
        instance_token = await self.api_auth.issue_instance_token(
            instance_id=cmd.instance_id, license_id=license_id)

        rec.license_id = license_id
        return ActivationResult(status="activated", license=signed,
                                instance_token=instance_token, lease=lease)
```

#### 5.3.7 状态机（服务端权威）

```mermaid
stateDiagram-v2
    [*] --> valid: 签发/激活
    valid --> expiring_soon: 距到期 ≤ expiring_soon_days
    expiring_soon --> expired: 越过 expires_at
    expired --> valid: OPS 重新签发新 License
    valid --> revoked: 厂商吊销(最高优先级)
    expiring_soon --> revoked: 厂商吊销
    expired --> revoked: 厂商吊销
    revoked --> [*]: 终态(只能重新签发新 license_id)
```

> 关键：状态由 `compute_state` 服务端计算，对客 `/licenses/leases` 和管理面 `/licenses/{id}` 复用同一函数。**OPS 不下发 `lease_grace`/`restricted`**——那是客户侧 LCS 根据 `degradation_policy` + 续租结果自行降级的档位（契约 §6.2）。OPS 只负责 `valid/expiring_soon/expired/revoked` 四个权威态。

### 5.4 LeaseService（续租≠续期 ★）

#### 5.4.1 职责

追溯：REQ-MC-OPS-06、契约 §5.4、§3.4.4。

这是整个设计**最容易写错**的服务，单独成服务、`leases` 单独成表，就是为了从结构上隔离"续租"和"续期"。

**核心职责**：

1. **创建首个租约**：激活时由 LicenseService 调用，`lease_version=1`。
2. **周期续租**：`lease_version+1`、刷新 `lease_expires_at` 与 `server_time`、感知吊销。
3. **吊销/过期感知**：续租时若 license 已吊销返回 `revoked`，已过 `expires_at` 返回 `expired`。
4. **下发可信服务器时间**：`server_time` 供 LCS 防时间篡改（契约 §3.4.4），且必须**单调不回退**——同一实例后发续租响应的 `server_time` ≥ 前一次（契约 §2.5.2）。
5. **token 轮换（可选）**：续租响应可选下发 `next_instance_token`（调 `ApiAuthService.rotate_instance_token`），旧 token 转 `grace` 态，一个续租周期宽限后失效，写审计 `license.token_rotate`（契约 §2.4.3）。

**绝对非职责**：

- ❌ **绝不修改 `licenses.expires_at`**。续租只动 `leases` 表。这是代码评审红线。
- ❌ Bearer `instance_token` 的**校验**由前置 `ApiAuthService.verify_instance_token` 完成（失败抛 `LIC-1008`），续租进入本服务时身份已确认。

#### 5.4.2 关键接口

```python
class LeaseService:
    """在线租约（续租≠续期）。只读 license、只写 leases。"""

    async def open_first_lease(self, license_id: str, instance_id: str,
                               server_time: datetime) -> "Lease":
        """激活时创建首个租约 lease_version=1。"""

    async def renew(self, cmd: "RenewCommand") -> "LeaseResult":
        """周期续租。前置 ApiAuthService.verify_instance_token(Bearer) 校验身份。
        返回 status ∈ {active, revoked, expired}，可选 next_instance_token（轮换，契约 §2.4.3）。
        ★实现层面物理隔离：本方法不接收也不持有 expires_at 的写能力。
        ★server_time 单调不回退（契约 §2.5.2）；(license_id, lease_version) 唯一约束保证递增唯一。"""

    async def get_current(self, license_id: str) -> "Lease | None":
        """取当前租约（最大 lease_version）。"""
```

#### 5.4.3 续租伪代码（核心护栏）

```python
async def renew(self, cmd: RenewCommand) -> LeaseResult:
    async with self.audit.audited("license.lease", ctx=cmd.ctx,
                                  instance_id=cmd.instance_id,
                                  license_id=cmd.license_id) as rec:
        # 中文注释：前置已由 ApiAuthService.verify_instance_token(Bearer) 校验身份（失败 LIC-1008）
        # 中文注释：防重放新鲜度校验（契约 §2.5.1）——SVC-3003 时间偏移 / SVC-3004 nonce 重放
        await self.api_auth.assert_fresh(cmd.instance_id, cmd.nonce, cmd.request_time)

        lic = await self.license_repo.get(cmd.license_id)  # 只读 license

        # 中文注释：吊销优先级最高 —— LCS 据此进入受限模式（契约 §5.4）
        if lic.state == "revoked":
            return LeaseResult(status="revoked", server_time=utcnow())

        # 中文注释：expires_at 已过 → 返回 expired，绝不自动续期
        #          续期必须由 OPS 重新签发新 License（契约 §3.4.4）
        if utcnow() > lic.expires_at:
            return LeaseResult(status="expired", server_time=utcnow())

        # 中文注释：指纹比对
        await self.instances.assert_fingerprint(cmd.instance_id,
                                                cmd.machine_fingerprint_hash)

        # 中文注释：正常续租 —— 只动 leases 表，刷新心跳与可信时间
        #          注意：这里没有、也不可能修改 lic.expires_at（本服务无该写能力）
        #          server_time 单调不回退：取 max(now, 上一次 server_time)（契约 §2.5.2）
        current = await self.lease_repo.get_current(cmd.license_id)
        server_time = max(utcnow(), current.server_time)
        new_lease = await self.lease_repo.insert(Lease(
            license_id=cmd.license_id,
            instance_id=cmd.instance_id,
            lease_version=current.lease_version + 1,  # (license_id, lease_version) 唯一约束保证递增唯一（契约 §2.5.2）
            lease_expires_at=server_time + timedelta(hours=lic.lease_interval_hours),
            server_time=server_time,
            status="active",
        ))

        # 中文注释：顺带回写实例心跳与上报版本（不属于租约本身）
        await self.instances.touch_heartbeat(cmd.instance_id, cmd.app_version)

        # 中文注释：可选 token 轮换（契约 §2.4.3）——下发 next_instance_token，
        #          旧 token 转 grace 态（宽限后失效），写审计 license.token_rotate
        next_token = await self.api_auth.maybe_rotate_instance_token(
            instance_id=cmd.instance_id, license_id=cmd.license_id,
            current_token_hash=cmd.token_hash)  # 不轮换时返回 None

        rec.lease_version = new_lease.lease_version
        return LeaseResult(status="active", lease=new_lease,
                           server_time=server_time, next_instance_token=next_token)
```

#### 5.4.4 续租 vs 续期对照（设计意图固化）

| 维度 | 续租（本服务 renew） | 续期（LicenseService.issue 重签） |
|---|---|---|
| 触发 | LCS 周期调用 `/licenses/leases` | 管理员在到期后重新签发 |
| 改什么 | `leases`：lease_version+1、lease_expires_at、server_time | `licenses`：新 license_id、新 expires_at |
| 改 expires_at？ | **绝不** | 是（新 License） |
| 目的 | 吊销感知 + 防快照回滚 + 可信时间 | 真正延长授权期 |
| 数据表 | leases | licenses |

#### 5.4.5 续租时序（含吊销分支）

```mermaid
sequenceDiagram
    participant LCS as 客户侧 LCS
    participant API as contract_v1/leases
    participant Svc as LeaseService
    participant LR as LicenseRepository(只读)
    participant DB as leases 表

    LCS->>API: POST /licenses/leases (instance+license+lease_id)
    API->>Svc: renew(cmd)
    Svc->>LR: get(license_id)
    alt license 已吊销
        LR-->>Svc: state=revoked
        Svc-->>LCS: { status:"revoked", server_time }
    else expires_at 已过
        Svc-->>LCS: { status:"expired", server_time }
    else 正常
        Svc->>DB: insert lease(version+1, server_time=now)
        Note over Svc,DB: 绝不触碰 licenses.expires_at
        Svc-->>LCS: { status:"active", lease, server_time }
    end
```


### 5.5 VersionService

#### 5.5.1 职责

追溯：REQ-MC-OPS-08、契约 §7（manifest 生产方）。

**核心职责**：

1. **版本生命周期**：`draft → ready → published → archived`。
2. **升级包接入**：接收上传、流式落盘本地文件系统。
3. **后台计算**：异步算 SHA-256 + 组装 manifest（契约 §7）+ 签名，回写 state。
4. **发布/下架**：published 进入对客检查更新结果；archived 退出。
5. **分配 release_sequence**：发布时为每个版本分配**全局单调递增**的发布序号（契约 §7.2），写入 manifest，供 LCS 防降级/防旧包重放（契约 §7.3、§5.5）；`rollback_allowed`（默认 `false`）按是否回滚包写入 manifest。
6. **迁移脚本随包交付**：升级包内固定置 `migrations/` 目录承载本次 DB 迁移脚本（按 schema 版本前缀命名、覆盖 `from_schema`→`to_schema` 区间，`reversible=true` 时配套 `*.down`），该目录**整体纳入 `checksum_sha256` 计算范围**，脚本与包体一同被签名保护（契约 §7.2.1）。OPS 只负责打包与完整性保护，不负责脚本内容（脚本逻辑属 LCS 仓执行侧）。

**非职责**：

1. ❌ 检查更新匹配 → `UpdateService`。
2. ❌ 下载令牌发放 → `DownloadService`。
3. ❌ 私钥操作 → `security/signing`。

#### 5.5.2 关键接口

```python
class VersionService:
    async def create_version(self, cmd: "CreateVersionCommand", actor) -> "Version":
        """创建版本记录(draft)：版本号/通道/发布说明/兼容范围/requires_feature。"""

    async def attach_package(self, version_id: str, upload: "UploadFile",
                             actor) -> "Version":
        """接收升级包：流式落盘 storage/packages/ → 触发后台 checksum+签名 → state=processing。"""

    async def _finalize_package(self, version_id: str) -> None:
        """后台任务：计算 SHA-256（含包内 migrations/ 目录，契约 §7.2.1）→ build_manifest(契约§7)
        → sign_manifest → 回写 checksum/signed_manifest/state=ready。失败置 state=draft + 审计 failure。"""

    async def publish(self, version_id: str, actor) -> "Version":
        """发布：要求 state=ready（必须已签名）→ 分配全局单调递增 release_sequence（契约 §7.2）
        → state=published + 审计(version.publish)。release_sequence 一旦分配不再变更。"""

    async def unpublish(self, version_id: str, actor) -> "Version":
        """下架(危险操作，二次确认)：state=archived + 审计(version.unpublish)。
        ★不下调任何已分配的 release_sequence（防降级水位只升不降，契约 §7.3）。"""

    def build_manifest(self, version: "Version") -> dict:
        """组装契约 §7 manifest dict（未签名），集中保证字段与契约一致。
        含 release_sequence（单调发布序号）与 rollback_allowed（默认 false，契约 §7.2）。"""
```

#### 5.5.3 数据内容

| 数据 | 存储 | 说明 |
|---|---|---|
| 版本记录 | `versions` | 版本号/通道/兼容范围/state |
| 发布序号 | `versions.release_sequence` | 全局单调递增，发布时分配，防降级水位（契约 §7.2） |
| 包元数据 | `versions.file_path/size/checksum_sha256` | 包体在 FS，库只存路径+摘要 |
| 迁移信息 | `versions.db_migration` (JSONB) | 契约 §7 db_migration（reversible 等） |
| 签名 manifest | `versions.signed_manifest` (JSONB) | 含 signature 成品 |
| 包体 | `storage/packages/{version}/` | 本地文件系统，不入库 |

#### 5.5.4 类图

```mermaid
classDiagram
    class VersionService {
        +create_version(cmd, actor) Version
        +attach_package(id, upload, actor) Version
        +_finalize_package(id) void
        +publish(id, actor) Version
        +unpublish(id, actor) Version
        +build_manifest(version) dict
    }
    class SigningService { +sign_manifest(dict) dict }
    class PackageChecksum { +sha256(path) str }
    class VersionRepository { +insert/get/set_state/attach }
    class FileStorage { +save_stream(upload) path }
    class AuditService { +record(...) void }

    VersionService --> SigningService : 签 manifest
    VersionService --> PackageChecksum : 算 SHA-256
    VersionService --> VersionRepository
    VersionService --> FileStorage : 流式落盘
    VersionService --> AuditService
    note for VersionService "publish 前必须 state=ready\n即必须已有签名 manifest"
```

#### 5.5.5 发布时序（已在 2.5 给出运行时，此处补后台失败分支）

```mermaid
sequenceDiagram
    participant Svc as VersionService
    participant BG as BackgroundTask
    participant CS as PackageChecksum
    participant Sign as SigningService
    participant DB as versions 表

    Svc->>BG: attach_package 后触发
    BG->>CS: sha256(file_path)
    alt 计算/签名成功
        CS-->>BG: checksum
        BG->>Sign: sign_manifest(build_manifest)
        Sign-->>BG: signed_manifest
        BG->>DB: 回写 checksum+signed_manifest, state=ready
    else 失败
        BG->>DB: state=draft, 审计(version.package_failed, failure)
    end
```

#### 5.5.6 版本状态机

```mermaid
stateDiagram-v2
    [*] --> draft: 创建版本
    draft --> processing: 上传包(后台算checksum+签名)
    processing --> ready: 签名完成
    processing --> draft: 计算/签名失败
    ready --> published: 发布
    published --> archived: 下架(二次确认)
    archived --> [*]
    draft --> [*]: 丢弃
```

### 5.6 UpdateService 与 DownloadService

#### 5.6.1 职责

追溯：REQ-MC-OPS-09、契约 §5.5（检查更新）、§5.6（下载授权）。

拆两个服务是因为职责正交：UpdateService 做**版本匹配判断**（无副作用、可缓存），DownloadService 做**令牌发放与包流式下载**（有副作用、涉及审计）。

**UpdateService 职责**：

1. 接收当前版本/实例/license 状态摘要/平台（前置 `ApiAuthService.verify_instance_token` 已校验 Bearer 身份）。
2. 过滤 `published` + 兼容（min/max）+ 授权满足（requires_feature）。
3. 返回最新可升级版本 + checksum + manifest_url + `release_sequence`；无权限带 reason。
4. **防降级序号下发**：响应携带候选版本的 `release_sequence`（契约 §5.5），供 LCS 拒绝序号 ≤ 当前已安装序号的旧包（防降级判定以 `release_sequence` 为准，落地在 LCS 侧 §7.3；OPS 只如实下发序号，不做客户侧水位裁决）。

**DownloadService 职责**：

1. 校验授权 → 生成限时 download_token（只存哈希）。
2. 返回 download_url + 过期时间。
3. 包下载端点：校验令牌未过期未用 → FileResponse 流式返回。
4. 未授权 403 + UPG-2003；发放令牌写审计 `update.download_grant`。

#### 5.6.2 关键接口

```python
class UpdateService:
    async def check(self, cmd: "CheckUpdateCommand") -> "UpdateCheckResult":
        """检查更新。无副作用。返回 update_available + 最新版本 + package 元数据
        或 update_available=false + reason（未授权/已过期/已最新）。"""

class DownloadService:
    async def grant(self, cmd: "DownloadGrantCommand") -> "DownloadGrant":
        """下载授权。校验授权 → 生成限时 token(只存哈希) → 审计。未授权抛 UPG-2003。"""

    async def stream_package(self, token: str) -> "FileResponse":
        """包下载端点。校验 token 未过期未使用 → 标记 used → FileResponse 流式。"""
```

#### 5.6.3 检查更新伪代码

```python
async def check(self, cmd: CheckUpdateCommand) -> UpdateCheckResult:
    # 中文注释：取该平台所有已发布版本，按版本号降序
    candidates = await self.repo.list_published(platform=cmd.platform,
                                                channel=cmd.channel)
    for ver in candidates:
        # 中文注释：版本兼容范围校验（契约 §7：min/max_upgradable_version）
        if not self.compat.in_range(cmd.current_version,
                                    ver.min_upgradable_version,
                                    ver.max_upgradable_version):
            continue
        # 中文注释：授权校验 —— 需要的 feature 必须在该实例 License 的 features 内
        if ver.requires_feature and not await self._license_has_feature(
                cmd.instance_id, ver.requires_feature):
            return UpdateCheckResult(update_available=False,
                                     reason="UPG-2003")  # 未授权
        # 中文注释：命中最新可升级版本，返回包元数据（不含下载令牌，那是 grant 的事）
        #          release_sequence 随响应下发（契约 §5.5），LCS 据此防降级/防旧包重放
        return UpdateCheckResult(
            update_available=True, latest_version=ver.version,
            release_sequence=ver.release_sequence,
            force=ver.force, release_notes=ver.release_notes,
            package=ver.public_package_meta())  # size/checksum/manifest_url/min/max
    # 中文注释：没有兼容的更高版本 → 已是最新
    return UpdateCheckResult(update_available=False, reason="up_to_date")
```

#### 5.6.4 下载授权时序

```mermaid
sequenceDiagram
    participant LCS as 客户侧 LCS
    participant API as contract_v1/updates
    participant Upd as UpdateService
    participant Dl as DownloadService
    participant DB as download_tokens
    participant FS as storage/packages

    LCS->>API: POST /updates/check (current_version, license_digest)
    API->>Upd: check(cmd)
    Upd-->>LCS: update_available + package 元数据
    LCS->>API: POST /updates/download-grant (version)
    API->>Dl: grant(cmd)
    alt 已授权
        Dl->>DB: insert token_hash + expires_at(默认1h)
        Dl->>Dl: 审计(update.download_grant)
        Dl-->>LCS: { download_url?token=..., token_expires_at }
        LCS->>API: GET 包下载端点?token=...
        API->>Dl: stream_package(token)
        Dl->>DB: 校验未过期未用 → 标记 used
        Dl->>FS: FileResponse 流式
        FS-->>LCS: 升级包字节流
    else 未授权
        Dl-->>LCS: 403 UPG-2003
    end
```


### 5.7 其余服务（轻量，合并设计）

以下服务职责单一、无耗时流程，按"职责 + 接口 + 数据"简述，不再单独画类图。

#### 5.7.1 CustomerService（REQ-MC-OPS-01）

**职责**：客户 CRUD、停用。停用客户后其所有实例拒绝激活/续租（护栏在 ApiAuthService 校验时联动）。

```python
class CustomerService:
    async def create(self, cmd, actor) -> Customer: ...
    async def update(self, customer_id, cmd, actor) -> Customer: ...
    async def disable(self, customer_id, actor) -> Customer:
        """停用 → status=disabled + 审计(customer.disable)。级联效果：其实例激活/续租被拒。"""
    async def list(self, filters) -> "Page[Customer]": ...
    async def get(self, customer_id) -> Customer: ...
```

**数据**：`customers` 表（id/name/contact/note/status/created_at）。

#### 5.7.2 InstanceService（REQ-MC-OPS-01）

**职责**：实例 CRUD、停用、绑定机器指纹摘要、展示最近心跳/当前版本/License 状态。

```python
class InstanceService:
    async def create(self, cmd, actor) -> Instance:
        """创建实例：名称/客户/环境(prod·staging·dr)/联系人/备注。"""
    async def bind_fingerprint(self, instance_id, fingerprint_hash, actor) -> Instance:
        """绑定机器指纹摘要（只存摘要，契约 §4.3 合规）。"""
    async def disable(self, instance_id, actor) -> Instance:
        """停用 → 激活/续租被拒(LIC-1003)。"""
    async def get_detail(self, instance_id) -> "InstanceDetail":
        """详情：聚合最近心跳(来自 leases)、current_version、当前 License 状态。"""
```

**数据**：`instances` 表（见 §6 DDL）。`last_heartbeat_at` / `current_version` 由续租上报更新（LeaseService 写）。

> 心跳与版本是**续租副产物**：InstanceService 提供读，写入发生在 LeaseService.renew 内（见 5.4.6 伪代码第 8 步），避免双写入口。

#### 5.7.3 MachineCodeService（REQ-MC-OPS-07，契约 §4 消费方）

**职责**：解析客户上传的机器码文件（`.mfcode`），供离线签发使用。**只解析、只校验，不采集**（采集是客户侧 LCS 的事）。

```python
class MachineCodeService:
    def parse(self, raw: bytes) -> "MachineCode":
        """解析契约 §4 机器码：
        1. JSON 解析 + contract_version 校验 → 失败 LIC-1007
        2. 必填字段(instance_id/machine_fingerprint_hash/fingerprint_factors/
           factor_hashes/fingerprint_schema_version/platform)校验
        3. machine_fingerprint_hash 须为 SHA-256 完整 64 位十六进制小写（契约 §2.6.1）
        4. 隐私校验：确认无原始硬件明文——factor_hashes 各值须为定长摘要；
           若出现完整 MAC/序列号样式（疑似明文）→ 拒绝并告警（契约 §4.3）
        5. fingerprint_schema_version 原样透传，离线签发时由 OPS 签入 License（契约 §2.6.1）
        返回结构化 MachineCode（含 factor_hashes/fingerprint_schema_version），
        交 LicenseService.offline_issue 比对所选实例并原样签入。"""
```

**数据**：无独立表（机器码是一次性输入，解析结果用于签发，不单独持久化；签发结果落 `licenses`）。`factor_hashes` 与 `fingerprint_schema_version` 解析后随离线签发原样写入 `licenses`（§6.3.3）。

#### 5.7.4 AuditService（REQ-MC-OPS-03）

**职责**：append-only 审计落库与检索。详见第 7 章（审计设计）。

```python
class AuditService:
    async def record(self, action: str, *, ctx, result, refs, failure_reason=None) -> str:
        """追加审计记录，返回 audit_id。只 insert，无 update/delete。"""
    async def search(self, filters: "AuditFilter") -> "Page[AuditLog]":
        """按客户/实例/操作类型/时间范围检索（契约非功能：单客户30天<3秒）。"""
```

**数据**：`audit_logs` 表（append-only，见 §6）。

#### 5.7.5 HealthService（REQ-MC-OPS-04）

**职责**：轻量自检——DB 连接 / 存储可写 / 最近失败数。不强绑 Prometheus。

```python
class HealthService:
    async def check(self) -> "HealthReport":
        """返回 service/database/storage/recentFailures（对齐 UI §4.8）。"""
```

**数据**：实时探测，无持久化（失败数从 `audit_logs` 聚合）。

#### 5.7.6 ApiAuthService（REQ-MC-OPS-02，对客面鉴权 + 防重放）

**职责**：对客凭据校验、`instance_token` 生命周期管理、防重放新鲜度校验。所有凭据（`activation_code`/`instance_token`/`download_token`）**只存 SHA-256 哈希、日志脱敏**，失败一律写 `api.auth_failed` 审计。

**鉴权矩阵（对齐契约 §2.4.2）**：

| 操作 | 凭据 | 校验 | 失败错误码 |
|---|---|---|---|
| 激活 | `activation_code`（请求体）+ HTTPS | code_hash 命中且 `unused`（CAS 消费）+ 实例/客户 active + 指纹匹配 | LIC-1001 / LIC-1002 / LIC-1003 |
| 续租 | `Authorization: Bearer <instance_token>` | token 哈希命中且 `active`/`grace` + 绑定 instance_id/license_id 一致 + 实例 active | LIC-1008（凭据无效）/ LIC-1003（吊销） |
| 检查更新 | `Authorization: Bearer <instance_token>` | 同上 | LIC-1008 / LIC-1003 |
| 下载授权 | `Authorization: Bearer <instance_token>` | 同上 + 升级授权校验 | LIC-1008 / UPG-2003 |
| 包下载端点 | `download_token`（query） | 一次性哈希命中、未过期、未使用、instance_id 绑定一致 | UPG-2003 |

> Bearer `instance_token` 是续租/检查更新/下载授权的**统一身份基准**——校验它等价于"这台已激活实例本人在调用"。token 校验失败统一返回 `LIC-1008`（不区分过期/吊销/不存在以免泄露状态）；唯吊销场景在续租路径仍返回 `LIC-1003` 让 LCS 进受限。

**防重放新鲜度（契约 §2.5）**：激活/续租/下载授权请求体携带 `nonce`（≥16B Base64URL）+ `request_time`（RFC3339 UTC）。`assert_fresh` 校验 `request_time` 偏差 ±300s（超出 `SVC-3003`），并在新鲜度窗口内记忆 `(instance_id, nonce)`（重复 `SVC-3004`，落 `request_nonces` 表）。

```python
class ApiAuthService:
    # —— 凭据校验 ——
    async def verify_activation(self, code, instance_id, fingerprint) -> "AuthContext":
        """校验授权码哈希 + 实例/客户状态 + 指纹。失败抛 LIC-1001/1002/1003。"""
    async def consume_activation_code(self, code_hash) -> "ActivationCode":
        """原子 CAS 消费授权码（契约 §2.5.2）：
        UPDATE activation_codes SET status='used' WHERE code_hash=? AND status='unused'。
        受影响 0 行视为已用 → 抛 LIC-1001，杜绝并发激活同一码。"""
    async def verify_instance_token(self, bearer: str, instance_id=None,
                                    license_id=None) -> "AuthContext":
        """校验 Bearer instance_token（续租/检查更新/下载授权前置）：
        token_hash 命中且 status ∈ {active, grace} + 绑定 instance_id/license_id 一致 + 实例 active。
        失败统一抛 LIC-1008（不区分过期/吊销/不存在）。"""
    async def verify_download_token(self, token) -> "AuthContext": ...

    # —— instance_token 生命周期（契约 §2.4.3）——
    async def issue_instance_token(self, instance_id, license_id) -> str:
        """激活时生成 instance_token（CSPRNG，≥32B Base64URL）：明文返回（随响应一次性下发），
        只存 SHA-256 哈希入 instance_tokens(status=active)。"""
    async def rotate_instance_token(self, old_token_hash, instance_id, license_id) -> str:
        """续租可选轮换：签发新 token（rotated_from=旧哈希），旧行转 grace + expires_at=now+宽限，
        写审计 license.token_rotate。返回新明文 token 供 next_instance_token 下发。"""
    async def revoke_instance_tokens(self, instance_id) -> None:
        """吊销实例/License 时调用：该实例所有 instance_token 立即置 revoked。"""
    async def reset_activation_quota(self, instance_id, actor) -> None:
        """丢失/重置（管理面操作）：授权码用尽时重置实例激活配额，写审计 license.token_reset。
        LCS 随后凭 activation_code 重新激活换取新 token。"""

    # —— 防重放（契约 §2.5）——
    async def assert_fresh(self, instance_id, nonce, request_time) -> None:
        """新鲜度校验：|request_time - now| > 300s 抛 SVC-3003；
        (instance_id, nonce) 命中 request_nonces 抛 SVC-3004，否则记忆该 nonce。"""
```

#### 5.7.7 AdminAuthService（REQ-MC-OPS-02，管理面鉴权）

**职责**：单管理员认证。口令 argon2/bcrypt 哈希；登录限流（连续失败锁定 `locked_until`）；会话用 HttpOnly Cookie + 服务端会话或短期 JWT。

```python
class AdminAuthService:
    async def login(self, username, password) -> "Session":
        """校验口令哈希 → 限流检查 → 签发会话。失败累加 failed_attempts。"""
    async def change_password(self, old, new, actor) -> None:
        """改密：校验旧口令 → argon2 哈希新口令 + 审计。"""
    def current_admin_dependency(self): ...
        """FastAPI 依赖：所有 /admin/api/v1/* 套用。"""
```

**数据**：`admins` 表（username/password_hash/failed_attempts/locked_until）。

---

## 6. 数据库设计

### 6.1 数据库设计原则

| 原则 | 说明 |
|---|---|
| 字段命名对齐契约 | 所有跨边界字段用 `contract/v1` 命名（`expires_at`/`machine_fingerprint_hash`/`features`），双仓对接零翻译 |
| 续租与续期分表 | `licenses`（含 `expires_at`）与 `leases`（续租心跳）物理分离，结构上杜绝续租改到期 |
| 敏感数据只存摘要 | 授权码/下载令牌只存哈希；机器指纹只存摘要；管理员口令只存哈希；私钥永不入库 |
| 审计 append-only | `audit_logs` 无 update/delete 入口，敏感参数只存脱敏摘要 |
| 签名成品入库 | License/manifest 的已签名对象整体存 JSONB（`signed_payload`/`signed_manifest`），重下载不重签 |
| 服务端权威状态 | `licenses.state` 由服务端计算并落库，不信任客户端时间 |
| 时间戳标准 | 所有表 `created_at`，业务表按需 `updated_at`，时间统一 `TIMESTAMPTZ`（UTC） |
| 软删除审慎 | 客户/实例用 `status=disabled` 而非物理删除，保留审计追溯 |

### 6.2 ER 总览

```mermaid
erDiagram
    customers ||--o{ instances : owns
    customers ||--o{ licenses : holds
    instances ||--o{ licenses : bound_to
    instances ||--o{ activation_codes : pre_bound
    licenses ||--o{ leases : renews
    versions ||--o{ download_tokens : grants
    instances ||--o{ download_tokens : for
    instances ||--o{ instance_tokens : authenticates
    licenses ||--o{ instance_tokens : scoped_to
    instances ||--o{ request_nonces : dedups

    customers {
        varchar id PK
        varchar name
        varchar status
    }
    instances {
        varchar id PK
        varchar customer_id FK
        varchar machine_fingerprint_hash
        varchar current_version
        timestamptz last_heartbeat_at
        varchar status
    }
    licenses {
        varchar id PK
        varchar customer_id FK
        varchar instance_id FK
        varchar edition
        timestamptz expires_at
        jsonb features
        jsonb degradation_policy
        varchar state
        jsonb signed_payload
        varchar key_id
    }
    leases {
        varchar id PK
        varchar license_id FK
        varchar instance_id FK
        int lease_version
        timestamptz lease_expires_at
        timestamptz server_time
        varchar status
    }
    activation_codes {
        varchar id PK
        varchar code_hash
        varchar customer_id FK
        varchar instance_id FK
        varchar status
    }
    versions {
        varchar id PK
        varchar version
        varchar channel
        varchar state
        varchar checksum_sha256
        jsonb signed_manifest
    }
    download_tokens {
        varchar token_hash PK
        varchar version_id FK
        varchar instance_id FK
        timestamptz expires_at
        boolean used
    }
    instance_tokens {
        varchar token_hash PK
        varchar instance_id FK
        varchar license_id FK
        varchar status
        timestamptz issued_at
        varchar rotated_from
        timestamptz expires_at
    }
    request_nonces {
        varchar instance_id FK
        varchar nonce
        timestamptz seen_at
    }
    audit_logs {
        varchar id PK
        varchar request_id
        varchar operator
        varchar action
        varchar result
        varchar params_digest
    }
    admins {
        varchar username PK
        varchar password_hash
    }
```

### 6.3 核心业务表 DDL

> 说明：DDL 用 PostgreSQL 方言（`TIMESTAMPTZ` / `JSONB`）。索引随表给出。生产由 Alembic 迁移管理，这里是迁移的目标态。

#### 6.3.1 customers — 客户表（REQ-MC-OPS-01）

```sql
CREATE TABLE customers (
    id              VARCHAR(40) PRIMARY KEY,          -- cust_xxxx
    name            VARCHAR(200) NOT NULL,
    contact         VARCHAR(200),
    note            TEXT,
    status          VARCHAR(20) NOT NULL DEFAULT 'active',  -- active / disabled
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_customers_status ON customers(status);
CREATE INDEX idx_customers_name   ON customers(name);
```

设计说明：停用客户 `status=disabled`，不物理删除（保留 License/审计追溯）。停用后其实例激活/续租被 ApiAuthService 拒绝。

#### 6.3.2 instances — 部署实例表（REQ-MC-OPS-01）

```sql
CREATE TABLE instances (
    id                        VARCHAR(40) PRIMARY KEY,   -- inst_xxxx
    customer_id               VARCHAR(40) NOT NULL REFERENCES customers(id),
    name                      VARCHAR(200) NOT NULL,
    environment               VARCHAR(20),               -- prod / staging / dr
    contact                   VARCHAR(200),
    note                      TEXT,
    status                    VARCHAR(20) NOT NULL DEFAULT 'active',  -- active / disabled
    machine_fingerprint_hash  VARCHAR(128),              -- 只存摘要（契约 §4.3）
    current_version           VARCHAR(40),               -- 最近上报版本（续租副产物）
    last_heartbeat_at         TIMESTAMPTZ,               -- 最近续租心跳
    created_at                TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at                TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_instances_customer    ON instances(customer_id);
CREATE INDEX idx_instances_status      ON instances(status);
CREATE INDEX idx_instances_fingerprint ON instances(machine_fingerprint_hash);
```

设计说明：`machine_fingerprint_hash` 只存摘要，绝不存 MAC/序列号等原始硬件信息（合规，契约 §4.3）。`current_version` / `last_heartbeat_at` 由续租上报写入，单一写入口在 LeaseService。

#### 6.3.3 licenses — 已签发授权表（REQ-MC-OPS-05/06/07，契约 §3）

```sql
CREATE TABLE licenses (
    id                        VARCHAR(40) PRIMARY KEY,   -- lic_xxxx (= license_id)
    customer_id               VARCHAR(40) NOT NULL REFERENCES customers(id),
    instance_id               VARCHAR(40) NOT NULL REFERENCES instances(id),
    edition                   VARCHAR(20) NOT NULL,      -- trial / standard / enterprise
    issued_at                 TIMESTAMPTZ NOT NULL,
    expires_at                TIMESTAMPTZ NOT NULL,      -- ★续期边界，续租绝不修改
    max_users                 INTEGER NOT NULL,
    features                  JSONB NOT NULL DEFAULT '[]'::jsonb,   -- string[]（契约 §3.3）
    machine_fingerprint_hash  VARCHAR(128) NOT NULL,                -- SHA-256 完整 64 位十六进制小写（契约 §2.6.1）
    fingerprint_schema_version VARCHAR(8) NOT NULL DEFAULT '1',     -- 指纹算法版本（契约 §2.6.1），独立于 contract_version
    factor_hashes             JSONB,                                -- {cpu/mac/board/os: SHA-256[前16位]}（契约 §2.6、§4.2），离线签发时由 OPS 原样签入
    lease_required            BOOLEAN NOT NULL DEFAULT true,        -- 在线 true / 离线 false
    lease_interval_hours      INTEGER DEFAULT 168,                  -- 续租周期（契约 §3.1）
    grace_period_hours        INTEGER DEFAULT 336,                  -- 宽限期
    degradation_policy        JSONB NOT NULL,                       -- 契约 §3.4 整体存入
    state                     VARCHAR(20) NOT NULL DEFAULT 'issued',-- issued/valid/expiring_soon/expired/revoked
    revoked_at                TIMESTAMPTZ,
    revoke_reason             TEXT,
    signed_payload            JSONB NOT NULL,            -- 已签名完整 License（含 signature）
    key_id                    VARCHAR(60) NOT NULL,      -- 签名所用 key_id
    created_at                TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_licenses_customer ON licenses(customer_id);
CREATE INDEX idx_licenses_instance ON licenses(instance_id);
CREATE INDEX idx_licenses_state    ON licenses(state);
CREATE INDEX idx_licenses_expires  ON licenses(expires_at);
```

设计说明：
- `expires_at` 是续期边界，**任何续租路径都不得 UPDATE 它**（续租走 `leases` 表）。
- `degradation_policy` 整体存 JSONB（契约 §3.4：mode/expiring_soon_days/grace_max_concurrency/grace_daily_translation_limit/restricted_on_grace_end）。
- `signed_payload` 是已签名的完整 License 对象，重下载直接取，不重签。
- `state` 是服务端权威状态，落库值是签发/吊销时刻的状态；对客查询时由 `compute_state(license, now)` 实时重算（防客户端时间篡改），不依赖这个静态字段。
- `fingerprint_schema_version`（契约 §2.6.1）与 `factor_hashes`（契约 §2.6.4，JSONB）来自机器码文件（§4），离线签发时由 OPS 原样签入 License，供 LCS 换机/容忍核验；`fingerprint_schema_version` 独立于 `contract_version` 演进，当前固定 `"1"`。

#### 6.3.4 leases — 在线租约表（REQ-MC-OPS-06，契约 §3.4.4 续租≠续期 ★）

```sql
CREATE TABLE leases (
    id                  VARCHAR(40) PRIMARY KEY,         -- lease_xxxx
    license_id          VARCHAR(40) NOT NULL REFERENCES licenses(id),
    instance_id         VARCHAR(40) NOT NULL REFERENCES instances(id),
    lease_version       INTEGER NOT NULL,                -- 单调递增，每次续租 +1
    issued_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
    lease_expires_at    TIMESTAMPTZ NOT NULL,            -- 租约心跳有效期 = now + lease_interval
    server_time         TIMESTAMPTZ NOT NULL,            -- 下发给 LCS 的可信服务器时间
    status              VARCHAR(20) NOT NULL DEFAULT 'active',  -- active / revoked / expired
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_leases_license  ON leases(license_id);
CREATE INDEX idx_leases_instance ON leases(instance_id);
CREATE UNIQUE INDEX uk_leases_license_version ON leases(license_id, lease_version);
```

设计说明（**这是整个数据模型最关键的设计**）：
- 续租只在本表 insert 新行（`lease_version+1`）、刷新 `lease_expires_at` 与 `server_time`、感知吊销，**绝不触碰 `licenses.expires_at`**。
- 把租约分表，是为了从**表结构层面**杜绝"续租误延到期日"——续租代码路径根本拿不到 `licenses` 的写句柄。
- `server_time` 是下发给 LCS 的可信时间源，LCS 用它对抗本地时间回拨（契约 §3.4.4 在线模式时间基准）。

#### 6.3.5 activation_codes — 授权码表（REQ-MC-OPS-06）

```sql
CREATE TABLE activation_codes (
    id              VARCHAR(40) PRIMARY KEY,
    code_hash       VARCHAR(128) NOT NULL UNIQUE,        -- 授权码只存哈希，不存明文
    customer_id     VARCHAR(40) NOT NULL REFERENCES customers(id),
    instance_id     VARCHAR(40) REFERENCES instances(id),  -- 预绑定实例（可空）
    edition         VARCHAR(20) NOT NULL,
    max_users       INTEGER NOT NULL,
    features        JSONB NOT NULL DEFAULT '[]'::jsonb,
    validity_days   INTEGER NOT NULL,                    -- 激活时据此算 expires_at
    status          VARCHAR(20) NOT NULL DEFAULT 'unused',  -- unused / used / disabled
    used_at         TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_activation_codes_customer ON activation_codes(customer_id);
CREATE INDEX idx_activation_codes_status   ON activation_codes(status);
```

设计说明：授权码**只存哈希**（脱敏要求）。激活时按 `code_hash` 比对，命中后据 edition/max_users/features/validity_days 组装 License。一次性，`status` 置 `used`。

#### 6.3.6 versions — 版本与升级包表（REQ-MC-OPS-08，契约 §7）

```sql
CREATE TABLE versions (
    id                        VARCHAR(40) PRIMARY KEY,   -- version_id (= package_id)
    version                   VARCHAR(40) NOT NULL,      -- v2.1.0
    channel                   VARCHAR(20) NOT NULL DEFAULT 'stable',  -- stable / beta
    platform                  VARCHAR(20) NOT NULL,      -- windows / linux
    release_notes             TEXT,
    min_upgradable_version    VARCHAR(40) NOT NULL,
    max_upgradable_version    VARCHAR(40) NOT NULL,
    requires_feature          VARCHAR(60),               -- 升级所需授权功能，可空
    release_sequence          BIGINT NOT NULL,           -- ★全局单调递增发布序号（契约 §7.2），防降级/防旧包重放基准
    rollback_allowed          BOOLEAN NOT NULL DEFAULT false,  -- 是否允许降级安装（契约 §7.2），默认 false
    state                     VARCHAR(20) NOT NULL DEFAULT 'draft',   -- draft/ready/published/archived
    file_name                 VARCHAR(255),
    file_path                 VARCHAR(500),              -- 本地路径，包体不入库
    size                      BIGINT,
    checksum_sha256           VARCHAR(64),               -- 上传后异步计算
    db_migration              JSONB,                     -- {migrates,from_schema,to_schema,reversible,requires_downtime,notes}
    signed_manifest           JSONB,                     -- 已签名 manifest（含 signature）
    key_id                    VARCHAR(60),
    uploaded_by               VARCHAR(60),
    uploaded_at               TIMESTAMPTZ,
    created_at                TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_versions_state    ON versions(state);
CREATE INDEX idx_versions_channel  ON versions(channel);
CREATE UNIQUE INDEX uk_versions_version_platform ON versions(version, platform);
CREATE UNIQUE INDEX uk_versions_release_sequence ON versions(release_sequence);
```

设计说明：包体存文件系统（`file_path`），DB 只存元数据 + checksum + 签名 manifest。`state` 生命周期 `draft → ready（已算 checksum+签名）→ published → archived`。下架 `archived` 后不再出现在检查更新结果。
- `release_sequence`（契约 §7.2）：OPS 侧每发布一个版本分配一个**全局单调递增**的发布序号，跨版本唯一（`uk_versions_release_sequence` 唯一约束保证）。它写入 manifest 随包下发，LCS 据此防降级/防旧包重放（序号 ≤ 已应用水位即拒，错误 `UPG-2007`）。分配逻辑见 §5.5。
- `rollback_allowed`（契约 §7.2）：默认 `false`；仅当 OPS 显式签发回滚包并置 `true` 时，LCS 才允许在人工确认下降级安装。防降级判定以 `release_sequence` 为准，不靠语义版本字符串比较。

#### 6.3.7 download_tokens — 下载授权令牌表（REQ-MC-OPS-09，契约 §5.6）

```sql
CREATE TABLE download_tokens (
    token_hash      VARCHAR(128) PRIMARY KEY,            -- 令牌只存哈希
    version_id      VARCHAR(40) NOT NULL REFERENCES versions(id),
    instance_id     VARCHAR(40) NOT NULL REFERENCES instances(id),
    expires_at      TIMESTAMPTZ NOT NULL,                -- 限时（默认 1h，配置项）
    used            BOOLEAN NOT NULL DEFAULT false,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_download_tokens_version ON download_tokens(version_id);
CREATE INDEX idx_download_tokens_expires ON download_tokens(expires_at);
```

设计说明：下载令牌**只存哈希**。下载端点按 token 哈希比对，校验未过期未使用。TTL 由 `DOWNLOAD_TOKEN_TTL_SECONDS` 配置（默认 3600）。

#### 6.3.8 audit_logs — 审计表（REQ-MC-OPS-03，append-only ★）

```sql
CREATE TABLE audit_logs (
    id              VARCHAR(40) PRIMARY KEY,
    request_id      VARCHAR(60) NOT NULL,                -- 全链路串联
    occurred_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    operator        VARCHAR(40) NOT NULL,                -- admin / api
    action          VARCHAR(60) NOT NULL,                -- customer.* / license.* (含 license.token_rotate / license.token_reset) / version.* / update.download_grant / api.auth_failed
    customer_id     VARCHAR(40),
    instance_id     VARCHAR(40),
    license_id      VARCHAR(40),
    version_id      VARCHAR(40),
    result          VARCHAR(20) NOT NULL,                -- success / failure
    ip              VARCHAR(64),
    params_digest   VARCHAR(500),                        -- 脱敏摘要，无授权码/令牌/私钥明文
    failure_reason  VARCHAR(60),                         -- 失败时的错误码
    duration_ms     INTEGER
);
CREATE INDEX idx_audit_action     ON audit_logs(action);
CREATE INDEX idx_audit_customer   ON audit_logs(customer_id);
CREATE INDEX idx_audit_instance   ON audit_logs(instance_id);
CREATE INDEX idx_audit_occurred   ON audit_logs(occurred_at DESC);
CREATE INDEX idx_audit_result     ON audit_logs(result);
```

设计说明（硬约束）：
- 应用层**不提供** update/delete 接口，管理面无编辑入口（UI §4.7）。仅 insert + select。
- `params_digest` 脱敏：授权码、下载令牌、密码、私钥一律不入库明文。
- 失败操作（吊销后仍尝试激活等）同样入库，`result=failure` + `failure_reason`（错误码）。
- 数据库层面可选加固：建独立只追加角色，回收 UPDATE/DELETE 权限（部署加固，非应用逻辑）。

#### 6.3.9 admins — 管理员表（REQ-MC-OPS-02，单账号）

```sql
CREATE TABLE admins (
    username        VARCHAR(60) PRIMARY KEY,
    password_hash   VARCHAR(255) NOT NULL,               -- argon2/bcrypt，不可明文
    failed_attempts INTEGER NOT NULL DEFAULT 0,
    locked_until    TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

设计说明：单管理员（需求 §2.2，不做多角色/SSO/LDAP）。口令 argon2 哈希；连续失败累加 `failed_attempts`，超阈值置 `locked_until` 限流。

#### 6.3.10 instance_tokens — 实例 Bearer 凭据表（REQ-MC-OPS-02，契约 §2.4）

```sql
CREATE TABLE instance_tokens (
    token_hash      VARCHAR(128) PRIMARY KEY,            -- instance_token 只存 SHA-256 哈希，明文不落库
    instance_id     VARCHAR(40) NOT NULL REFERENCES instances(id),
    license_id      VARCHAR(40) NOT NULL REFERENCES licenses(id),
    status          VARCHAR(20) NOT NULL DEFAULT 'active',  -- active / grace / revoked（契约 §2.4.3）
    issued_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    rotated_from    VARCHAR(128) REFERENCES instance_tokens(token_hash),  -- 轮换来源（旧 token 哈希），首发为空
    expires_at      TIMESTAMPTZ,                         -- 仅 grace 态有意义：旧 token 的宽限失效时刻
    revoked_at      TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_instance_tokens_instance ON instance_tokens(instance_id);
CREATE INDEX idx_instance_tokens_license  ON instance_tokens(license_id);
CREATE INDEX idx_instance_tokens_status   ON instance_tokens(status);
```

设计说明（契约 §2.4，对客鉴权闭环）：
- `instance_token` 是激活成功时随响应**一次性明文下发**的不透明随机串（CSPRNG，≥ 32 字节 Base64URL）；OPS **只存 SHA-256 哈希**，明文不落库、不入日志、管理面只显示后 4 位掩码。它是续租/检查更新/下载授权的长期 Bearer 凭据。
- `status`：`active`（有效）/ `grace`（轮换后旧 token 的宽限期，默认 1 个续租周期内仍可用，到 `expires_at` 失效）/ `revoked`（吊销实例/License 时立即置位，契约 §2.4.3）。
- `rotated_from` 记录轮换链：续租可选下发 `next_instance_token`，新行 `rotated_from=旧 token_hash`，旧行转 `grace` 并设 `expires_at`。
- token 校验失败统一返回 `LIC-1008`（不区分过期/吊销/不存在，避免泄露状态）；吊销场景在续租路径仍返回 `LIC-1003` 让 LCS 进受限。

#### 6.3.11 request_nonces — 防重放记忆表（REQ-MC-OPS-02，契约 §2.5）

```sql
CREATE TABLE request_nonces (
    instance_id     VARCHAR(40) NOT NULL,                -- 不强制外键：激活阶段实例可能尚未绑定
    nonce           VARCHAR(64) NOT NULL,                -- 客户端生成的随机串（≥16 字节 Base64URL）
    seen_at         TIMESTAMPTZ NOT NULL DEFAULT now(),  -- 首次见到的时间，用于新鲜度窗口过期清理
    PRIMARY KEY (instance_id, nonce)
);
CREATE INDEX idx_request_nonces_seen ON request_nonces(seen_at);
```

设计说明（契约 §2.5 防重放与幂等）：
- OPS 在新鲜度窗口内记忆 `(instance_id, nonce)`：激活/续租/下载授权请求体携带 `nonce` + `request_time`，命中已存在的 `(instance_id, nonce)` 即判定重放，返回 `SVC-3004`。
- `request_time` 与服务器时间偏差须在 **±300 秒**（`NONCE_FRESHNESS_WINDOW_SECONDS`）内，超出返回 `SVC-3003`；窗口外的旧 nonce 由定期任务按 `seen_at` 清理（可遗忘）。
- 实现可选用带 TTL 的存储（如 Redis `SETNX` + 过期）替代本表，语义等价；本设计默认用 PostgreSQL 表以保持单机部署简洁，主键唯一约束天然杜绝并发重复写入。

### 6.4 SQLAlchemy 2.0 ORM 映射示例

以最复杂的 License 为例，展示 declarative + `Mapped` 风格（其余表同构）：

```python
from datetime import datetime
from sqlalchemy import String, Integer, Boolean, ForeignKey, DateTime
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship, DeclarativeBase

class Base(DeclarativeBase):
    pass

class License(Base):
    __tablename__ = "licenses"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)             # lic_xxxx
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"))
    instance_id: Mapped[str] = mapped_column(ForeignKey("instances.id"))
    edition: Mapped[str] = mapped_column(String(20))
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))     # ★续租不改
    max_users: Mapped[int] = mapped_column(Integer)
    features: Mapped[list] = mapped_column(JSONB, default=list)
    machine_fingerprint_hash: Mapped[str] = mapped_column(String(128))         # SHA-256 完整 64 位（契约 §2.6.1）
    fingerprint_schema_version: Mapped[str] = mapped_column(String(8), default="1")  # 指纹算法版本（契约 §2.6.1）
    factor_hashes: Mapped[dict | None] = mapped_column(JSONB, nullable=True)    # 各因子分摘要（契约 §2.6.4）
    lease_required: Mapped[bool] = mapped_column(Boolean, default=True)
    lease_interval_hours: Mapped[int] = mapped_column(Integer, default=168)
    grace_period_hours: Mapped[int] = mapped_column(Integer, default=336)
    degradation_policy: Mapped[dict] = mapped_column(JSONB)
    state: Mapped[str] = mapped_column(String(20), default="issued")
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoke_reason: Mapped[str | None] = mapped_column(String, nullable=True)
    signed_payload: Mapped[dict] = mapped_column(JSONB)
    key_id: Mapped[str] = mapped_column(String(60))

    leases: Mapped[list["Lease"]] = relationship(back_populates="license")
```

### 6.5 数据一致性与事务边界

| 场景 | 事务边界 | 说明 |
|---|---|---|
| 在线激活 | 单事务：CAS 消费 activation_code（`UPDATE ... WHERE status='unused'`，受影响 0 行→LIC-1001）+ 记 nonce + insert license + insert lease(v1) + insert instance_token(只存哈希) + insert audit | 全成功或整体回滚（不留半成品 License）；instance_token 明文只在响应内一次性返回，不落库 |
| 在线续租 | 单事务：记 nonce + insert lease(v+1，受 `(license_id,lease_version)` 唯一约束)+ update instance 心跳 +（可选）轮换 instance_token（新行 active、旧行转 grace）+ insert audit | **不触碰 licenses 表**；`server_time` 单调不回退（契约 §2.5.2） |
| 离线签发 | 单事务：insert license（含 `factor_hashes`/`fingerprint_schema_version`）+ insert audit | 无 lease（离线 lease_required=false） |
| 版本发布 | 上传与签名分两步：上传落盘 + insert version(draft，分配单调递增 `release_sequence`)；BackgroundTask 算 checksum+签名后 update version(ready) | checksum/签名失败 → state=failed，不进 published |
| 吊销 | 单事务：update license(state=revoked) + 标记关联 lease +**该实例所有 instance_token 置 revoked**+ insert audit | 下次续租感知 revoked，其余接口带旧 token 返回 LIC-1008 |
| token 轮换/重置 | 单事务：轮换 insert 新 instance_token + 旧行转 grace + insert audit(`license.token_rotate`)；重置 insert 新行 + 旧行 revoked + insert audit(`license.token_reset`) | 契约 §2.4.3 |
| 防重放记忆 | nonce 写入受 `(instance_id,nonce)` 主键唯一约束保护，重复写入冲突即判定 SVC-3004 | 契约 §2.5.1 |

> 签名是事务内的纯计算（无 IO），失败即抛异常触发回滚，保证"无签名的 License 绝不落库、未签名 manifest 的版本绝不进 published"（呼应 §3.3 安全约束）。

---


---

## 7. API 接口设计

OPS 暴露两个 API 面：对客面 `contract_v1`（机器调用，严格守契约）与管理面 `admin_v1`（管理员浏览器）。两面的设计原则、响应包络、错误码处理分别约定。

### 7.1 API 设计原则

| 原则 | 对客面 contract_v1 | 管理面 admin_v1 |
|---|---|---|
| 路径前缀 | `/api/contract/v1/*` | `/admin/api/v1/*` |
| 字段命名 | snake_case（契约硬性规定） | camelCase（UI §9，schema 层转换） |
| 响应包络 | **契约原生格式**，不包裹（契约 §5 直接定义响应体） | 统一 `{ success, data, message, requestId }` 包络 |
| 错误体 | 契约 §8 格式 `{ contract_version, error_code, message, suggested_action }` | `{ success:false, errorCode, errorMessage, requestId }` |
| 认证 | 授权码 / Bearer / 下载令牌 | 管理员会话（HttpOnly Cookie 或短期 JWT） |
| 演进 | 改字段须先升契约版本 | 可随仓库演进 |
| 版本化 | 路径含 `contract/v1` + body 带 `contract_version` | 路径含 `v1` |

> **关键约束**：对客面**不套管理面的 `{success,data}` 包络**。契约 §5 已逐接口定义了响应体（如激活直接返回 `{contract_version, status, license, lease}`），LCS 按契约解析。给对客面加包络就是破坏契约。这是两面最容易写错的地方。

### 7.2 管理面统一响应结构

仅管理面使用。对客面跳过本节，直接用契约原生格式。

```python
class AdminResponse(BaseModel):
    """管理面统一响应（camelCase 出参）"""
    success: bool = True
    data: Any = None
    message: str = ""
    request_id: str = Field(serialization_alias="requestId")

class AdminError(BaseModel):
    success: bool = False
    error_code: str = Field(serialization_alias="errorCode")
    error_message: str = Field(serialization_alias="errorMessage")
    request_id: str = Field(serialization_alias="requestId")

class AdminPage(BaseModel):
    """管理面分页"""
    items: list
    total: int
    page: int
    page_size: int = Field(serialization_alias="pageSize")
```

camelCase 转换由 Pydantic 的 `alias_generator=to_camel` + `populate_by_name=True` 在管理面 schema 基类统一开启，领域层不感知。

```python
from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

class AdminSchema(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)
```

---

### 7.3 对客面 API（contract_v1，契约 §5）

5 个接口，全部严格遵守契约 §5。鉴权依赖 `verify_api_credential` 前置。

#### 7.3.1 在线激活 `POST /api/contract/v1/licenses/activations`

关联：REQ-MC-OPS-06 / 契约 §5.3。鉴权：无需 Bearer（用 `activation_code` 换取 `instance_token`）；请求体携带 `nonce` + `request_time`（契约 §2.5.1 新鲜度校验）。

请求：
```json
{
  "contract_version": "v1",
  "activation_code": "XXXX-XXXX-XXXX",
  "instance_id": "inst_abcd1234",
  "machine_fingerprint_hash": "9f86d081884c7d6564a1c0c3f9e7b2a5d8c4f6e1b0a3978c2d5e8f1b4a7c0d3e6",
  "fingerprint_schema_version": "1",
  "factor_hashes": { "cpu": "...", "mac": "...", "board": "...", "os": "..." },
  "platform": "windows",
  "app_version": "v2.0.1",
  "nonce": "Base64URL(>=16B)",
  "request_time": "2026-06-09T12:00:00Z"
}
```
响应 `200`（`instance_token` 仅此一次明文下发，LCS 必须安全持久化；OPS 只存 SHA-256 哈希）：
```json
{
  "contract_version": "v1",
  "status": "activated",
  "license": { "...契约 §3 完整 License 文件，含 signature、fingerprint_schema_version、factor_hashes..." },
  "instance_token": "Base64URL(>=32B)",
  "lease": {
    "lease_id": "lease_001",
    "expires_at": "2026-06-16T12:00:00Z",
    "server_time": "2026-06-09T12:00:00Z"
  }
}
```
错误：`LIC-1001` 授权码无效/已用（CAS 消费，契约 §2.5.2） / `LIC-1002` 指纹不匹配 / `LIC-1003` 实例停用或吊销 / `SVC-3003` 请求时间偏移过大 / `SVC-3004` 重放。

#### 7.3.2 在线续租 `POST /api/contract/v1/licenses/leases`

关联：REQ-MC-OPS-06 / 契约 §5.4。**续租≠续期**：只刷租约心跳，不动 `expires_at`。鉴权：`Authorization: Bearer <instance_token>`（契约 §2.4.2，校验失败 `LIC-1008`）；请求体携带 `nonce` + `request_time`（契约 §2.5.1）。

请求：
```json
{
  "contract_version": "v1",
  "instance_id": "inst_abcd1234",
  "license_id": "lic_7f3a9c2e",
  "machine_fingerprint_hash": "9f86d081884c7d6564a1c0c3f9e7b2a5d8c4f6e1b0a3978c2d5e8f1b4a7c0d3e6",
  "lease_id": "lease_001",
  "nonce": "Base64URL(>=16B)",
  "request_time": "2026-06-09T12:00:00Z"
}
```
响应 `200`：
```json
{
  "contract_version": "v1",
  "status": "active",
  "lease": {
    "lease_id": "lease_002",
    "expires_at": "2026-06-23T12:00:00Z",
    "server_time": "2026-06-09T12:00:00Z",
    "lease_version": 2
  },
  "next_instance_token": null
}
```
`status` 取值 `active` / `revoked` / `expired`：
- 实例吊销/停用 → `revoked`（LCS 据此进受限）；
- `license.expires_at` 已过 → `expired`（不自动续期，需重新签发）；
- 正常 → `active`，新 `lease_version+1`。

`server_time` 必须**单调不回退**（契约 §2.5.2）。`next_instance_token`（可空，契约 §2.4.3 token 轮换）：非 `null` 时 LCS 必须替换持久化的 `instance_token`，旧 token 一个续租周期宽限后失效。错误：`LIC-1008` 凭据无效/失效 / `LIC-1003` 实例停用或吊销 / `LIC-1002` 指纹不匹配 / `SVC-3003` 请求时间偏移过大 / `SVC-3004` 重放。

#### 7.3.3 检查更新 `POST /api/contract/v1/updates/check`

关联：REQ-MC-OPS-09 / 契约 §5.5。鉴权：`Authorization: Bearer <instance_token>`（契约 §2.4.2，校验失败 `LIC-1008`）。

请求：
```json
{
  "contract_version": "v1",
  "instance_id": "inst_abcd1234",
  "current_version": "v2.0.1",
  "platform": "windows",
  "license_status_digest": "valid",
  "channel": "stable"
}
```
响应 `200`（有可升级版本）：
```json
{
  "contract_version": "v1",
  "update_available": true,
  "latest_version": "v2.1.0",
  "release_sequence": 42,
  "force": false,
  "release_notes": "....",
  "package": {
    "size": 524288000,
    "checksum_sha256": "abcd...",
    "min_upgradable_version": "v2.0.0",
    "max_upgradable_version": "v2.0.9",
    "manifest_url": "https://.../manifest.json",
    "requires_feature": null
  }
}
```
无更新 `update_available=false`；未授权/过期 `update_available=false` + `reason`。`release_sequence` 是全局单调递增发布序号（契约 §5.5、§7.2），LCS 据此防降级/防旧包重放（拒绝序号 ≤ 当前已安装序号的包，对应 `UPG-2007`）。

#### 7.3.4 下载授权 `POST /api/contract/v1/updates/download-grant`

关联：REQ-MC-OPS-09 / 契约 §5.6。鉴权：`Authorization: Bearer <instance_token>`（契约 §2.4.2，校验失败 `LIC-1008`）；请求体携带 `nonce` + `request_time`（契约 §2.5.1）。

请求携带 `instance_id`、目标 `version`、`license_status_digest`，以及 `nonce`/`request_time`。响应（`download_token` 一次性、限时、绑定签发时的 `instance_id`，契约 §2.4.1/§2.5.2）：
```json
{
  "contract_version": "v1",
  "download_url": "https://.../pkg.tar.gz?token=...",
  "download_token": "Base64URL(>=32B)",
  "token_expires_at": "2026-06-09T13:00:00Z",
  "one_time": true
}
```
未授权返回 `403` + `UPG-2003`；请求时间偏移过大 `SVC-3003`；重放 `SVC-3004`。

#### 7.3.5 健康检查 `GET /api/contract/v1/health`

关联：REQ-MC-OPS-04 / 契约 §5.2。轻量探活，不鉴权。
```json
{ "contract_version": "v1", "status": "ok", "server_time": "2026-06-09T12:00:00Z" }
```

#### 7.3.6 升级包下载端点 `GET /api/contract/v1/updates/download`

带 `token` 查询参数。校验 `download_token` 哈希、未过期、未使用 → `FileResponse` 流式返回（或反代 `X-Accel-Redirect`）。令牌无效/过期 → `403 UPG-2003`。下载成功写 `update.download` 审计。

---

### 7.4 管理面 API（admin_v1，UI §9）

挂 `current_admin` 依赖。以下按资源分组列出，省略统一包络（实际返回都包在 `AdminResponse` 内）。

#### 7.4.1 管理员认证 `/admin/api/v1/auth/*`

| 方法 | 路径 | 用途 |
|---|---|---|
| POST | `/auth/login` | 登录，返回会话 Cookie / JWT；连续失败锁定 |
| POST | `/auth/logout` | 注销 |
| GET | `/auth/me` | 当前管理员信息 |
| PUT | `/auth/password` | 改密（校验旧密码，argon2 重哈希） |

登录请求/响应：
```json
// POST /auth/login
{ "username": "ops_admin", "password": "***" }
// 200
{ "success": true, "data": { "username": "ops_admin", "expiresIn": 28800 }, "requestId": "req_..." }
```

#### 7.4.2 客户管理 `/admin/api/v1/customers`（REQ-01 / UC-01）

| 方法 | 路径 | 用途 |
|---|---|---|
| GET | `/customers` | 列表（分页 + 搜索 + 状态过滤） |
| POST | `/customers` | 创建客户 |
| GET | `/customers/{id}` | 客户详情（含实例数、License 数） |
| PUT | `/customers/{id}` | 编辑 |
| POST | `/customers/{id}/disable` | 停用（其实例拒绝激活/续租） |
| POST | `/customers/{id}/enable` | 启用 |

```json
// POST /customers
{ "name": "示例金融", "contact": "张经理", "note": "私有化部署" }
// 200
{ "success": true, "data": { "id": "cust_0001", "name": "示例金融", "status": "active", "createdAt": "..." } }
```

#### 7.4.3 实例管理 `/admin/api/v1/instances`（REQ-01 / UC-01）

| 方法 | 路径 | 用途 |
|---|---|---|
| GET | `/instances` | 列表（按客户/环境/状态过滤） |
| POST | `/instances` | 创建实例（绑定客户） |
| GET | `/instances/{id}` | 详情（机器指纹摘要、最近心跳、当前版本、License 状态） |
| PUT | `/instances/{id}` | 编辑 |
| POST | `/instances/{id}/disable` | 停用 |
| POST | `/instances/{id}/enable` | 启用 |

实例详情响应（对应 UI §4.3）：
```json
{
  "success": true,
  "data": {
    "id": "inst_abcd1234",
    "customerId": "cust_0001",
    "name": "生产环境",
    "environment": "prod",
    "machineFingerprintHash": "9f86d081884c7d65",
    "currentVersion": "v2.0.1",
    "lastHeartbeatAt": "2026-06-09T11:00:00Z",
    "licenseState": "valid",
    "signatureAlgorithm": "Ed25519"
  }
}
```
> 注：UI 草案此处曾写 "RSA-2048/SHA-256"，以契约为准改为 `Ed25519`（见 §3.2.2 勘误）。

#### 7.4.4 License 管理 `/admin/api/v1/licenses`（REQ-05/06/07 / UC-02）

| 方法 | 路径 | 用途 |
|---|---|---|
| GET | `/licenses` | 列表（按客户/实例/状态过滤） |
| GET | `/licenses/{id}` | 详情（含状态机当前态、降级策略、key_id） |
| POST | `/licenses/issue` | 在线签发（选客户/实例/权益/降级策略） |
| POST | `/licenses/machine-code/parse` | 上传 `.mfcode` 解析机器码（契约 §4） |
| POST | `/licenses/offline-issue` | 离线签发（基于解析出的指纹） |
| GET | `/licenses/{id}/download` | 下载签名 License 文件（`.mflic`） |
| POST | `/licenses/{id}/revoke` | 吊销（写 `revoked_at`/`revoke_reason`） |

签发请求：
```json
// POST /licenses/issue
{
  "customerId": "cust_0001",
  "instanceId": "inst_abcd1234",
  "edition": "enterprise",
  "expiresAt": "2027-06-09T12:00:00Z",
  "maxUsers": 50,
  "features": ["advanced_model", "batch_translation", "termbase_export", "custom_prompt"],
  "leaseRequired": true,
  "degradationPolicy": {
    "mode": "online",
    "expiringSoonDays": 15,
    "graceMaxConcurrency": 1,
    "graceDailyTranslationLimit": 5,
    "restrictedOnGraceEnd": true
  }
}
// 200
{ "success": true, "data": { "licenseId": "lic_7f3a9c2e", "state": "issued", "auditId": "aud_..." } }
```

机器码解析请求/响应：
```json
// POST /licenses/machine-code/parse  (multipart 上传 .mfcode 或直接 JSON)
// 200
{
  "success": true,
  "data": {
    "instanceId": "inst_abcd1234",
    "machineFingerprintHash": "9f86d081884c7d65",
    "fingerprintFactors": ["cpu", "mac", "board", "os"],
    "platform": "windows",
    "instanceMatch": true
  }
}
```
格式非法 → `LIC-1007`；与所选实例不符 → `instanceMatch:false` 告警（不阻断，提示管理员确认）。

#### 7.4.5 版本发布 `/admin/api/v1/versions`（REQ-08 / UC-03）

| 方法 | 路径 | 用途 |
|---|---|---|
| GET | `/versions` | 列表（按通道/状态过滤） |
| POST | `/versions` | 创建版本（draft） |
| GET | `/versions/{id}` | 详情（含 manifest、checksum、迁移信息、state） |
| PUT | `/versions/{id}` | 编辑（仅 draft/ready 可改元数据） |
| POST | `/versions/{id}/package` | 上传升级包（触发后台 checksum+签 manifest） |
| POST | `/versions/{id}/publish` | 发布（state→published） |
| POST | `/versions/{id}/unpublish` | 下架（state→archived，二次确认） |

创建版本请求：
```json
// POST /versions
{
  "version": "v2.1.0",
  "channel": "stable",
  "platform": "linux",
  "releaseNotes": "新增术语学习",
  "minUpgradableVersion": "v2.0.0",
  "maxUpgradableVersion": "v2.0.9",
  "requiresFeature": null,
  "rollbackAllowed": false,
  "dbMigration": {
    "migrates": true,
    "fromSchema": "20260501",
    "toSchema": "20260601",
    "reversible": false,
    "requiresDowntime": true,
    "notes": "新增术语学习表"
  }
}
```
上传包后查询详情可见 `state` 流转：`draft → (上传) → processing → ready → (发布) → published`。

> `releaseSequence` 不在创建请求里手填，由 VersionService 在版本创建时分配全局单调递增序号（契约 §7.2），写入 `versions.release_sequence` 并签入 manifest（对客字段 `release_sequence`）。`rollbackAllowed` 默认 `false`，仅签发回滚包时显式置 `true`（契约 §7.2，防降级例外）。

#### 7.4.6 审计日志 `/admin/api/v1/audits`（REQ-03 / UC-04）

| 方法 | 路径 | 用途 |
|---|---|---|
| GET | `/audits` | 检索（按客户/实例/操作类型/时间范围/结果过滤，分页） |
| GET | `/audits/{id}` | 审计详情（含 params_digest 脱敏摘要、失败原因） |

**只读**，无创建/编辑/删除端点（append-only，REQ-03）。

```json
// GET /audits?action=license.issue&result=success&page=1
{
  "success": true,
  "data": {
    "items": [{
      "id": "aud_001",
      "occurredAt": "2026-06-09T12:00:00Z",
      "operator": "ops_admin",
      "action": "license.issue",
      "customerId": "cust_0001",
      "instanceId": "inst_abcd1234",
      "licenseId": "lic_7f3a9c2e",
      "result": "success",
      "ip": "10.0.0.5",
      "durationMs": 42
    }],
    "total": 1, "page": 1, "pageSize": 50
  }
}
```

#### 7.4.7 健康监控 `/admin/api/v1/health`（REQ-04）

对应 UI §4.8，比对客 `/health` 更丰富：
```json
{
  "success": true,
  "data": {
    "service": { "status": "up", "uptimeDays": 12 },
    "database": { "connected": true, "latencyMs": 8 },
    "storage": { "writable": true, "freeBytes": 53687091200, "path": "/data/packages" },
    "recentFailures": { "count": 2, "window": "24h" },
    "keystore": { "loaded": true, "keyId": "merqfin-ops-2026" }
  }
}
```
> `keystore` 只报告私钥**是否加载成功**与 `key_id`，**绝不返回私钥内容**。

### 7.5 错误码处理

统一异常基类 `OpsError(code, message, suggested_action, http_status)`，两个面的异常处理器分别渲染：

```python
# 对客面异常处理器 → 契约 §8 格式
@app.exception_handler(OpsError)
async def contract_error_handler(request, exc):
    return JSONResponse(status_code=exc.http_status, content={
        "contract_version": "v1",
        "error_code": exc.code,
        "message": exc.message,
        "suggested_action": exc.suggested_action,
    })
```

对客错误码严格用契约 §8（`LIC-1xxx` / `UPG-2xxx` / `SVC-3xxx`）。管理面内部错误用 `OPS-xxxx`（UI §9.6），不与对客码冲突。

#### 7.5.1 OPS 侧触发的对客错误码全集（与契约 §8 对齐）

下表是 OPS 作为触发侧会下发的契约错误码（LCS 侧才触发的 `LIC-1004/1005/1006`、`UPG-2001/2002/2004/2005/2006/2007`、`SVC-3001` 不在 OPS 下发，仅列于契约 §8）：

| 错误码 | 含义 | OPS 触发点 |
|---|---|---|
| `LIC-1001` | 授权码无效（不存在/已用/与实例不匹配） | 激活：`code_hash` 未命中或 CAS 消费 0 行（契约 §2.5.2） |
| `LIC-1002` | 机器指纹不匹配 | 激活/续租：`assert_fingerprint` 失败 |
| `LIC-1003` | 实例停用或 License 吊销 | 激活/续租：停用护栏或吊销态 |
| `LIC-1007` | License/机器码文件格式错误 | 机器码解析：缺字段/类型错/含明文 |
| `LIC-1008` | 实例凭据（`instance_token`）无效或已失效 | 续租/检查更新/下载授权：Bearer 校验失败（契约 §2.4） |
| `UPG-2003` | 未授权升级/无下载授权 | 检查更新/下载授权/下载端点：requires_feature 不满足或令牌无效 |
| `SVC-3003` | 请求时间偏移过大（超出 ±300s 新鲜度窗口） | 激活/续租/下载授权：`request_time` 偏差过大（契约 §2.5.1） |
| `SVC-3004` | 重放请求（`nonce` 在新鲜度窗口内重复） | 激活/续租/下载授权：`(instance_id, nonce)` 命中 `request_nonces`（契约 §2.5.1） |

> `UPG-2007`（旧包/降级被拒，`release_sequence` 低于水位）由 LCS 在 §7.3 校验顺序中触发，OPS 不直接下发，但 OPS 必须在 manifest 与检查更新响应中如实下发 `release_sequence` 供 LCS 判定（契约 §7.2）。


---

## 8. 模块详细设计

模块是无业务主状态的可复用能力，被多个服务调用。OPS 的模块比 DataFabric 精简：核心是 `security`（私钥命门）、`machinecode`（机器码解析）、`package`（checksum）、`version`（兼容规则）。

### 8.1 安全模块 `security/`（系统命门）⭐

私钥泄露即全盘失守（OPS §6 风险表第一条）。所有与私钥相关的能力**收敛到 `security/` 一个包**，对外只暴露签名函数，业务层拿不到私钥本体。

#### 8.1.1 模块构成

| 文件 | 职责 | 是否触碰私钥 |
|---|---|---|
| `canonical.py` | 契约 §2.3 规范化 JSON | 否 |
| `keystore.py` | 私钥/公钥加载、key_id、轮换 | **是（唯一加载点）** |
| `signing.py` | Ed25519 签 License / manifest | **是（唯一使用点）** |
| `api_auth.py` | 对客凭据校验（授权码/Bearer/下载令牌） | 否（只比哈希） |
| `admin_auth.py` | 管理员口令哈希、会话签发 | 否 |

#### 8.1.2 KeyStore 接口

```python
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey, Ed25519PublicKey
)
from cryptography.hazmat.primitives import serialization

class KeyStore:
    """私钥/公钥持有者。私钥永不出本类，永不进日志/响应。"""

    def __init__(self, private_key_path: str, key_id: str):
        with open(private_key_path, "rb") as f:               # 仅本类读私钥文件
            self._private_key = serialization.load_pem_private_key(f.read(), password=None)
        if not isinstance(self._private_key, Ed25519PrivateKey):
            raise OpsError("OPS-0500", "私钥不是 Ed25519")
        self._key_id = key_id

    @property
    def key_id(self) -> str:
        return self._key_id

    def sign(self, message: bytes) -> bytes:
        """返回原始签名字节。这是私钥唯一的对外能力。"""
        return self._private_key.sign(message)

    def public_key_pem(self) -> str:
        """仅导出公钥（交付给客户侧内置），绝不含私钥。"""
        pub: Ed25519PublicKey = self._private_key.public_key()
        return pub.public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        ).decode()
```

#### 8.1.3 SigningService 接口（私钥唯一出口）

```python
import base64

class SigningService:
    """全系统唯一的签名出口。License 与 manifest 都走它。"""

    def __init__(self, keystore: KeyStore):
        self._ks = keystore

    def sign_object(self, obj: dict) -> dict:
        """写入 signature_algorithm / key_id / signature。"""
        obj = {**obj, "signature_algorithm": "Ed25519", "key_id": self._ks.key_id}
        message = canonicalize(obj)                              # 契约 §2.3
        sig = self._ks.sign(message)
        obj["signature"] = base64.urlsafe_b64encode(sig).rstrip(b"=").decode()  # Base64URL 无填充
        return obj

    def sign_license(self, license_obj: dict) -> dict:
        return self.sign_object(license_obj)

    def sign_manifest(self, manifest_obj: dict) -> dict:
        return self.sign_object(manifest_obj)
```

**安全约束（进代码评审清单）**：
1. `signing.py` / `keystore.py` 之外的任何模块不得 import KeyStore 或读私钥路径。
2. 任何 DTO / 响应 / 审计 params_digest 不得包含私钥；签名结果（公开信息）可以含。
3. 签名失败（密钥缺失/加载错）必须让签发/发布整体失败，不允许产出无签名的 License 或让版本进入 `published`。
4. CI 加一条静态检查：grep 全仓，确保 `import keystore` / `load_pem_private_key` 只出现在 `security/` 内。

#### 8.1.4 ApiAuth 接口（对客凭据，只比哈希）

```python
class ApiAuthService:
    """对客凭据校验。授权码/令牌只存哈希，比对时哈希后比对。"""

    async def verify_activation_code(self, code: str, instance_id: str) -> ActivationCode:
        code_hash = sha256_hex(code)
        rec = await self._repo.get_active_code_by_hash(code_hash)
        if rec is None:
            raise OpsError("LIC-1001", "授权码无效", http_status=400)
        if rec.instance_id != instance_id:
            raise OpsError("LIC-1001", "授权码与实例不匹配", http_status=400)
        return rec

    async def verify_instance_token(self, bearer: str) -> InstanceToken:
        # 中文注释：Bearer instance_token 校验（契约 §2.4）。续租/检查更新/下载授权统一入口。
        #          只比哈希；命中且 status∈{active,grace}（grace 须未过 expires_at）才放行。
        #          失败统一 LIC-1008，不区分过期/吊销/不存在，避免泄露状态。
        rec = await self._repo.get_instance_token_by_hash(sha256_hex(bearer))
        if rec is None or rec.status == "revoked":
            raise OpsError("LIC-1008", "实例凭据无效或已失效", http_status=401)
        if rec.status == "grace" and rec.expires_at < utcnow():
            raise OpsError("LIC-1008", "实例凭据无效或已失效", http_status=401)
        return rec

    async def verify_download_token(self, token: str) -> DownloadToken:
        rec = await self._repo.get_token_by_hash(sha256_hex(token))
        if rec is None or rec.used or rec.expires_at < utcnow():
            raise OpsError("UPG-2003", "下载授权无效或已过期", http_status=403)
        return rec
```

#### 8.1.5 端到端签发→验签时序

```mermaid
sequenceDiagram
    participant Svc as LicenseService
    participant Sign as SigningService
    participant KS as KeyStore(私钥)
    participant DB as PostgreSQL
    participant LCS as 客户侧 LCS(公钥)

    Svc->>Svc: 组装 License dict (契约§3)
    Svc->>Sign: sign_license(dict)
    Sign->>Sign: canonicalize(契约§2.3)
    Sign->>KS: sign(message)
    KS-->>Sign: 原始签名字节
    Sign->>Sign: Base64URL 无填充
    Sign-->>Svc: 带 signature 的 License
    Svc->>DB: 落库 signed_payload + 审计
    Note over LCS: 导入 License 文件
    LCS->>LCS: 同规范化 + 内置公钥验签
    LCS-->>LCS: 通过 / 失败 LIC-1004
```

### 8.2 机器码解析模块 `machinecode/`

#### 8.2.1 职责

解析客户侧导出的机器码文件（契约 §4），提取 `instance_id` 与 `machine_fingerprint_hash` 供离线签发。**只解析、只校验格式，不采集硬件信息**（采集是客户侧 LCS 的事）。

#### 8.2.2 接口

```python
@dataclass
class MachineCode:
    instance_id: str
    fingerprint_schema_version: str      # 指纹算法版本，当前 "1"（契约 §2.6.1），透传签入 License
    machine_fingerprint_hash: str        # SHA-256 完整 64 位十六进制小写（契约 §2.6.1）
    fingerprint_factors: list[str]
    factor_hashes: dict[str, str]        # {cpu/mac/board/os: SHA-256[前16位]}（契约 §4.2），透传签入 License
    platform: str           # windows / linux
    generated_at: datetime
    app_version: str | None

class MachineCodeParser:
    def parse(self, raw: dict | bytes) -> MachineCode:
        """校验契约 §4 结构；缺字段/类型错/platform 非法 → LIC-1007。
        必填含 fingerprint_schema_version / machine_fingerprint_hash(64位) / factor_hashes。
        隐私校验：fingerprint_factors 只允许因子类型名，且 factor_hashes 各值必须是定长摘要，
        若出现疑似原始硬件明文（完整 MAC/序列号样式）→ 拒绝并告警（契约 §4.3）。
        fingerprint_schema_version 与 factor_hashes 原样透传，交 LicenseService.offline_issue 签入 License。"""
        ...
```

#### 8.2.3 设计说明

- 隐私约束（契约 §4.3）：机器码只带摘要与因子类型名，OPS 解析时若检测到疑似原始硬件明文（如完整 MAC 地址正则、序列号样式）应拒绝，防止客户侧实现违规上送敏感信息。`factor_hashes` 同样校验：各因子值须为定长摘要（前 16 位十六进制），出现完整 MAC/序列号样式即拒绝并告警。
- 指纹算法版本透传（契约 §2.6.1）：解析得到的 `fingerprint_schema_version` 与 `factor_hashes` 原样交 `LicenseService.offline_issue` 签入 License（§5.3.1），OPS 不重算、不采集。`machine_fingerprint_hash` 校验为完整 64 位十六进制小写。
- 解析结果与所选实例的 `machine_fingerprint_hash` 比对：一致则正常离线签发；不一致返回 `instanceMatch:false` 告警（不阻断，由管理员确认是否换绑）。

### 8.3 升级包模块 `package/`

#### 8.3.1 职责

计算升级包 SHA-256 checksum、流式落盘、流式下载。大文件（几百 MB~GB）**不读进内存**。

#### 8.3.2 接口

```python
class PackageStore:
    async def save_stream(self, version_id: str, upload: UploadFile) -> str:
        """流式写入 storage/packages/{version_id}/{filename}，返回路径。"""
        ...

    async def compute_sha256(self, file_path: str) -> str:
        """分块读取算 SHA-256，十六进制小写（契约 §2.2）。"""
        h = hashlib.sha256()
        async with aiofiles.open(file_path, "rb") as f:
            while chunk := await f.read(1024 * 1024):   # 1MB 分块
                h.update(chunk)
        return h.hexdigest()

    def file_response(self, file_path: str) -> FileResponse:
        """流式返回；生产环境可换 X-Accel-Redirect 交给 Nginx sendfile。"""
        return FileResponse(file_path)
```

### 8.4 版本兼容模块 `version/`

#### 8.4.1 职责

纯函数式的版本兼容判断（领域规则，不依赖框架）：给定客户当前版本、候选版本列表、客户授权，算出可升级的最新版本。

#### 8.4.2 接口

```python
class CompatibilityChecker:
    def find_upgrade(
        self,
        current_version: str,
        candidates: list[Version],      # 已 published 的版本
        license_features: list[str],
        channel: str,
        platform: str,
    ) -> UpgradeDecision:
        """
        过滤规则（契约 §5.5 / §7.2）：
        1. state=published 且 channel/platform 匹配
        2. min_upgradable_version <= current <= max_upgradable_version
        3. requires_feature 为空 或 在 license_features 内
        4. 取满足条件的最高版本（同时返回其 release_sequence，供 LCS 防降级）
        返回：可升级版本 + release_sequence 或 (无更新 / 不兼容 UPG-2002 / 未授权 UPG-2003 + reason)
        """
        ...
```

#### 8.4.3 设计说明

- 版本号比较用语义化版本（`packaging.version.Version`），不靠字符串比较。
- 这是纯领域逻辑，独立可单测（OPS §4.3「版本判断、状态机可测试」）。
- **防降级序号（契约 §7.2/§7.3、`UPG-2007`）**：每个候选版本携带 `release_sequence`（全局单调递增发布序号），check/manifest 如实下发。**防降级水位判定（拒绝序号 ≤ 已安装序号的旧包，`rollback_allowed=true` 为例外）落在 LCS 侧**——OPS 不持有客户端"已应用最高序号"，故不在 OPS 裁决 `UPG-2007`；OPS 的职责是保证发布时序号单调递增（见 §5.5.1）且如实签入 manifest，杜绝旧包重放绕过的源头。

### 8.5 模块汇总

| 模块 | 核心职责 | 关键依赖 | 触碰私钥 |
|---|---|---|---|
| `security/canonical` | 契约 §2.3 规范化 | 标准库 json | 否 |
| `security/keystore` | 私钥/公钥加载、轮换 | cryptography | **是** |
| `security/signing` | Ed25519 签名唯一出口 | keystore + canonical | **是** |
| `security/api_auth` | 对客凭据校验（哈希比对） | repository | 否 |
| `security/admin_auth` | 管理员口令、会话 | argon2 | 否 |
| `machinecode/parser` | 机器码解析 + 隐私校验（factor_hashes 明文检测、schema_version 透传） | canonical | 否 |
| `package/store` | checksum、流式存取 | hashlib、aiofiles | 否 |
| `version/compatibility` | 版本兼容 + release_sequence 防降级纯函数 | packaging | 否 |

---

## 9. 测试设计

测试分层对应 OPS §4.3「核心逻辑可单测」与契约 §10.3 兼容性测试基线。

### 9.1 测试策略

| 层级 | 框架 | 覆盖对象 |
|---|---|---|
| 单元测试 | pytest | 状态机、降级规则、版本兼容、规范化 JSON、签名 |
| 契约测试 | pytest + 黄金样本 | License/manifest 签名字节稳定、错误码格式 |
| 集成测试 | pytest-asyncio + testcontainers(pg) | 服务 + 真实 DB |
| API 测试 | httpx | 对客面 + 管理面端到端 |

覆盖率目标：核心安全/状态逻辑 ≥ 90%，整体 ≥ 80%。

### 9.2 关键单元测试

#### 9.2.1 签名与验签闭环（最高优先级）

```python
def test_sign_verify_roundtrip():
    ks = KeyStore("tests/fixtures/test_ed25519.pem", "test-key")
    sign = SigningService(ks)
    license_obj = {"contract_version": "v1", "license_id": "lic_x", "edition": "trial", ...}
    signed = sign.sign_license(license_obj)
    # 用对应公钥按契约 §2.3 同规范化验签
    pub = load_pub(ks.public_key_pem())
    msg = canonicalize(signed)
    pub.verify(b64url_decode(signed["signature"]), msg)   # 不抛即通过

def test_tampered_license_fails_verify():
    # 改任意字段后验签必失败（OPS §2.5 验收 / 契约 §10.3）
    signed["max_users"] = 9999
    with pytest.raises(InvalidSignature):
        pub.verify(b64url_decode(signed["signature"]), canonicalize(signed))

def test_canonical_is_stable():
    # 字段顺序不同，规范化字节必须一致（双仓互操作硬约束）
    a = {"b": 1, "a": 2, "signature": "x"}
    b = {"a": 2, "b": 1}
    assert canonicalize(a) == canonicalize(b)
```

#### 9.2.2 续租≠续期（结构护栏验证）

```python
async def test_lease_does_not_extend_expires_at():
    lic = await issue_license(expires_at="2027-01-01T00:00:00Z")
    before = lic.expires_at
    await lease_service.renew(lic.id, instance_id, fingerprint)
    after = (await license_repo.get(lic.id)).expires_at
    assert before == after          # 续租绝不改 expires_at（契约 §3.4.4）

async def test_lease_on_expired_license_returns_expired():
    lic = await issue_license(expires_at=past_time())
    result = await lease_service.renew(lic.id, instance_id, fingerprint)
    assert result.status == "expired"   # 不自动续期
```

#### 9.2.3 状态机与降级档位

```python
@pytest.mark.parametrize("expires_in_days,revoked,expected", [
    (365, False, "valid"),
    (10,  False, "expiring_soon"),   # ≤ expiring_soon_days
    (-1,  False, "expired"),
    (365, True,  "revoked"),          # 吊销最高优先级
])
def test_compute_state(expires_in_days, revoked, expected):
    lic = make_license(expires_in_days, revoked)
    assert compute_state(lic, now=utcnow()) == expected
```

#### 9.2.4 版本兼容

```python
def test_find_upgrade_respects_compat_range():
    # current 超出 max_upgradable → 不兼容
    decision = checker.find_upgrade("v1.9.0", [v210], features, "stable", "linux")
    assert decision.reason == "UPG-2002"

def test_find_upgrade_requires_feature():
    v = make_version(requires_feature="advanced_model")
    decision = checker.find_upgrade("v2.0.1", [v], features=[], ...)
    assert not decision.update_available and decision.reason == "UPG-2003"
```

#### 9.2.5 对客鉴权闭环 / 防重放 / 防降级（契约 §2.4/§2.5/§7）

```python
async def test_activation_issues_token_and_stores_only_hash():
    # 激活成功随响应明文下发 instance_token，OPS 只存 SHA-256 哈希（契约 §2.4）
    result = await license_service.activate(valid_cmd)
    assert result.instance_token                                   # 明文一次性下发
    row = await instance_token_repo.get_by_hash(sha256_hex(result.instance_token))
    assert row.status == "active" and not hasattr(row, "plaintext")  # 库里只有哈希

async def test_bearer_invalid_token_returns_lic_1008():
    # 缺失/伪造 instance_token 调续租 → LIC-1008（契约 §2.4.2、§10.3）
    with pytest.raises(OpsError) as e:
        await api_auth.verify_instance_token("forged-token", expect_instance, expect_license)
    assert e.value.code == "LIC-1008"

async def test_concurrent_activation_same_code_only_one_succeeds():
    # 并发激活同一授权码，CAS 消费只成功一次，其余 LIC-1001（契约 §2.5.2、§10.3）
    results = await asyncio.gather(*[license_service.activate(cmd) for _ in range(5)],
                                   return_exceptions=True)
    ok = [r for r in results if not isinstance(r, Exception)]
    errs = [r for r in results if isinstance(r, OpsError) and r.code == "LIC-1001"]
    assert len(ok) == 1 and len(errs) == 4

async def test_nonce_replay_returns_svc_3004():
    # 同 (instance_id, nonce) 二次提交 → SVC-3004（契约 §2.5.1）
    await api_auth.assert_fresh(inst, nonce, utcnow())
    with pytest.raises(OpsError) as e:
        await api_auth.assert_fresh(inst, nonce, utcnow())
    assert e.value.code == "SVC-3004"

async def test_request_time_skew_returns_svc_3003():
    # request_time 偏移超 ±300s → SVC-3003（契约 §2.5.1）
    with pytest.raises(OpsError) as e:
        await api_auth.assert_fresh(inst, nonce, utcnow() + timedelta(seconds=600))
    assert e.value.code == "SVC-3003"

async def test_token_rotation_grace_window():
    # 续租下发 next_instance_token，旧 token 转 grace 仍可用一个周期，写审计 license.token_rotate
    new_token = await api_auth.rotate_instance_token(old_hash, inst, lic)
    old_row = await instance_token_repo.get_by_hash(old_hash)
    assert old_row.status == "grace" and old_row.expires_at is not None
    assert await audit_has(action="license.token_rotate")

def test_release_sequence_blocks_downgrade():
    # release_sequence ≤ 已应用水位且 rollback_allowed=false → UPG-2007（契约 §7.3，LCS 侧判定）
    decision = lcs_guard.check(release_sequence=40, applied_high_watermark=42,
                               rollback_allowed=False)
    assert decision.rejected and decision.reason == "UPG-2007"

def test_machine_code_rejects_plaintext_factor():
    # factor_hashes 含完整 MAC 明文样式 → 解析拒绝（契约 §4.3）
    with pytest.raises(OpsError) as e:
        parser.parse(machine_code_with_plaintext_mac)
    assert e.value.code == "LIC-1007"
```

### 9.3 端到端业务流程测试

#### 9.3.1 在线激活全链路（对客面）

| 步骤 | 调用 | 后端处理 | 预期 |
|---|---|---|---|
| 1 | `POST /licenses/activations`（有效授权码 + nonce/request_time） | 新鲜度校验 + 授权码 CAS 消费 + 实例 active + 指纹 | 200 |
| 2 | — | 组装 License + Ed25519 签名 | 含 signature |
| 3 | — | 落库 license + 首个 lease(v=1) + 生成 instance_token（只存哈希）+ 审计 | DB 有记录，token 仅存哈希 |
| 4 | 客户侧验签 | 公钥按 §2.3 验签 | 通过 |
| 5 | 带 Bearer instance_token 调 `POST /licenses/leases` | verify_instance_token 通过 | 200 active |

验收：返回可验签 License + 明文 instance_token（仅此一次）；停用实例后再激活 → `LIC-1003`；指纹不符 → `LIC-1002`；无效/已用码 → `LIC-1001`；缺失/伪造 Bearer 调续租 → `LIC-1008`；重放 nonce → `SVC-3004`；时间偏移超 ±300s → `SVC-3003`。

#### 9.3.2 离线签发闭环（管理面）

| 步骤 | 调用 | 预期 |
|---|---|---|
| 1 | `POST /licenses/machine-code/parse`（上传 .mfcode） | 解析出 instance_id + 指纹 |
| 2 | 上传非法机器码 | `LIC-1007` |
| 3 | `POST /licenses/offline-issue`（mode=offline, lease_required=false） | 签发离线 License + 审计 |
| 4 | `GET /licenses/{id}/download` | 下载 `.mflic` 签名文件 |

#### 9.3.3 版本发布与下载授权

| 步骤 | 调用 | 预期 |
|---|---|---|
| 1 | `POST /versions`（draft） | 创建成功 |
| 2 | `POST /versions/{id}/package`（上传包） | 202，后台算 checksum+签 manifest |
| 3 | 轮询 `GET /versions/{id}` | state: processing → ready |
| 4 | `POST /versions/{id}/publish` | state=published + 审计 |
| 5 | 对客 `POST /updates/check`（授权实例） | update_available=true |
| 6 | 对客 `POST /updates/download-grant` | 返回限时 download_url |
| 7 | 下架后再 check | 不再出现该版本 |
| 8 | 校验 manifest `release_sequence` 单调递增 | 每次发布序号 +1，`uk_versions_release_sequence` 唯一约束生效 |
| 9 | LCS 安装 ≤ 已应用水位的旧包（无 rollback 标记） | 拒绝 `UPG-2007`（防降级，契约 §7.3，落地在 LCS 侧） |

### 9.4 契约兼容性测试基线（契约 §10.3）

| 测试项 | 期望 |
|---|---|
| License 任意字段篡改 | 客户侧验签失败（黄金样本 + 公钥） |
| manifest / 包篡改 | checksum 或验签失败 |
| 跨大版本（超兼容范围） | `UPG-2002` |
| 不可逆迁移 `reversible=false` | manifest 正确标记，供 LCS 阻断 |
| 未授权下载 | `UPG-2003` |
| 授权码/令牌日志脱敏 | 日志中无明文，只有摘要 |
| 缺失/伪造 `instance_token` 调续租 | 拒绝 `LIC-1008`（契约 §2.4） |
| 激活成功下发 `instance_token` 且只存哈希 | 响应含明文 token；DB 仅 `token_hash`，无明文（契约 §2.4.1） |
| 并发激活同一授权码 | CAS 仅首个成功，其余 `LIC-1001`（契约 §2.5.2） |
| 重放续租请求（同 `(instance_id,nonce)`） | 拒绝 `SVC-3004`（契约 §2.5.1） |
| 请求时间偏移超 ±300s | 拒绝 `SVC-3003`（契约 §2.5.1） |
| 续租 `next_instance_token` 轮换 | 旧 token 转 `grace`，宽限后失效，审计 `license.token_rotate` |
| 安装 ≤ 已发布最高序号的旧包（无 rollback 标记） | manifest `release_sequence` 正确下发，供 LCS 拒绝 `UPG-2007`（契约 §7.3） |
| `factor_hashes` 含原始硬件明文 | 机器码解析拒绝并告警（契约 §4.3） |

### 9.5 安全测试要点

- 私钥隔离：CI 静态检查 `load_pem_private_key` / `import keystore` 仅出现在 `security/`。
- 审计不可变：尝试对 `audit_logs` 做 update/delete 应无对应代码路径；表权限可设只读+insert。
- 脱敏：构造含授权码/令牌的请求，断言审计 `params_digest` 与日志中均无明文。
- 管理员限流：连续错误密码触发 `locked_until`。
- 对客凭据：`instance_token` 只存哈希、明文不入库不入日志（契约 §2.4.1）；Bearer 校验失败统一 `LIC-1008`；轮换/重置写审计 `license.token_rotate` / `license.token_reset`。
- 防重放：`(instance_id, nonce)` 重复触发 `SVC-3004`；`request_time` 偏移超 ±300s 触发 `SVC-3003`；并发激活同码 CAS 仅一个成功。

---

## 10. 部署与配置

### 10.1 配置项（全部外置，`core/config.py` + 环境变量）

| 配置 | 说明 |
|---|---|
| `DATABASE_URL` | PostgreSQL 连接（asyncpg） |
| `OPS_PRIVATE_KEY_PATH` / `OPS_KEY_ID` | 私钥路径与 key_id（部署挂载，受限权限） |
| `STORAGE_PACKAGES_DIR` / `STORAGE_LICENSES_DIR` | 升级包 / License 文件本地目录 |
| `DOWNLOAD_TOKEN_TTL_SECONDS` | 下载令牌有效期（默认 3600） |
| `INSTANCE_TOKEN_GRACE_SECONDS` | 续租轮换后旧 `instance_token` 的 `grace` 宽限期（默认 1 个续租周期，契约 §2.4.3） |
| `NONCE_FRESHNESS_WINDOW_SECONDS` | 防重放新鲜度窗口 ±值（默认 300，契约 §2.5.1）；超出 `SVC-3003`，窗口内 `(instance_id,nonce)` 重复 `SVC-3004` |
| `NONCE_CLEANUP_INTERVAL_SECONDS` | `request_nonces` 过期清理周期（按 `seen_at` 清理窗口外旧 nonce） |
| `ADMIN_SESSION_TTL_SECONDS` | 管理员会话有效期（默认 28800） |
| `ENVIRONMENT` | production / staging / local（健康检查环境标签） |
| `DEV_ALLOW_HMAC` | 仅 dev 降级开关，生产必须 false（契约 §2.2） |

### 10.2 部署形态

```mermaid
graph LR
    Nginx[Nginx 反代<br/>TLS + sendfile] --> App[uvicorn/gunicorn<br/>app.main:app]
    App --> PG[(PostgreSQL)]
    App --> Keys[/keys 私钥目录<br/>受限权限挂载/]
    App --> Storage[/storage 升级包+License/]
```

- 单进程模块化单体：`gunicorn -k uvicorn.workers.UvicornWorker app.main:app`。
- 私钥目录 `keys/`、存储目录 `storage/` 用受限权限挂载，私钥文件 `chmod 400`，仅服务账户可读。
- 大文件下载交 Nginx `X-Accel-Redirect` sendfile，应用不占内存。
- Alembic 迁移随部署执行：`alembic upgrade head`。

### 10.3 健康检查

- 对客 `GET /api/contract/v1/health`：轻量探活（status + server_time），不鉴权，供 LCS 探测 OPS 可用性（对应 `SVC-3002`）。
- 管理 `GET /admin/api/v1/health`：DB 连接 / 存储可写 / 最近失败数 / keystore 加载状态（不含私钥）。

### 10.4 实施里程碑

| 阶段 | 目标 | 依赖 |
|---|---|---|
| M1 骨架 | FastAPI 双 router、config、DB、异常、request_id、Alembic 初始迁移 | — |
| M2 安全核心 | canonical + signing + keystore + 签名闭环单测 + 管理员登录 | M1 |
| M3 客户/实例 | Customer/Instance 领域 + 管理面 CRUD + 停用护栏 | M2 |
| M4 License 签发闭环 | 在线签发 + 机器码解析 + 离线签发 + 下载 + 状态机 + 审计 | M3 |
| M5 激活与续租 | 对客 activations/leases + lease 独立表 + 吊销感知 + 续租≠续期单测；instance_token 下发/Bearer 校验/轮换/吊销/重置 + nonce 防重放（request_nonces）+ 激活码 CAS（契约 §2.4/§2.5） | M4 |
| M6 版本发布 | 版本生命周期 + 包上传 + 后台 checksum/签 manifest + check/download-grant + release_sequence 单调分配/防降级序号下发（契约 §7） | M2 |
| M7 审计与健康 | 审计检索 + 双健康检查 + 私钥隔离 CI 检查 + 加固 | M3~M6 |

---

## 11. 刻意不做的（控制复杂度）

呼应 OPS §1.4 非目标与"不过度设计"原则，首版**明确不做**：

- 多角色 RBAC / 组织架构 / 菜单权限（单管理员）。
- 微服务拆分、消息队列、分布式缓存（模块化单体；OPS 无秒级耗时在线流程，连 Celery 都不需要）。
- 差分升级、增量补丁、自动灰度、多节点编排。
- 支付/订单/计费/经销商后台、多租户 SaaS 计费。
- 对象存储（本地文件系统足够）、强绑可观测性平台。
- 整机硬锁 `locked` 状态（产品恒不锁死，吊销只转 `revoked` 由客户侧降级到 `restricted`）。

分层边界（领域包独立、API 双面分离、签名模块收敛）已为未来拆分预留，真实规模触发时再演进。

---

## 12. 与其他文档的关系

| 文档 | 关系 |
|---|---|
| 《MerqFin_OPS运维运营服务器需求文档_v1.0》 | 需求来源（REQ-MC-OPS-01~09、UC-01~04），本设计逐条追溯 |
| 《MerqFin_License与升级接口契约_v1.0》 | 对客字段/接口/错误码/签名的**唯一基准**，对客面严格遵守 |
| 《MerqFin_OPS运维运营服务器UI交互需求设计文档_v1.0》 | 管理后台 API（admin_v1）实现依据；其 "RSA-2048" 字样以契约 Ed25519 为准，需勘误 |
| 《MerqFin_License与升级工程控制需求文档_v1.0》（母文档） | 三方架构与边界原则来源 |
| 《MerqFin_本地运维服务与主应用License模块需求文档_v1.0》 | 客户侧对端；本服务器是其 API 被调用方与数据源 |
| 本仓库《MerqFin_OPS运维运营服务器后端架构设计文档_v1.0》 | v2.0 的基础逻辑底稿，本文档在其上做 DataFabric 范式的详细设计扩展 |

---

## 13. 变更历史

| 版本 | 日期 | 变更内容 | 变更人 |
|---|---|---|---|
| v2.0 | 2026-06-10 | 后端详细设计初版：需求追溯、总体架构、技术选型、工程目录、服务详细设计、数据库 DDL、双面 API、模块设计、测试与部署 | Claude |
| v2.1 | 2026-06-10 | 回填契约 `v1.0 (rev)` 安全闭环补强，对齐契约唯一基准：①对客鉴权闭环——新增 `instance_tokens` 表（只存哈希）、激活随响应一次性下发 `instance_token`、续租/检查更新/下载授权全链路 Bearer 校验、失败 `LIC-1008`、token 轮换(`next_instance_token`)/吊销/重置及审计 `license.token_rotate`/`license.token_reset`（§5.3/5.4/5.7.6、§6.3.10）；②防重放与幂等——请求 `nonce`/`request_time` 新鲜度校验（`SVC-3003`/`SVC-3004`）、新增 `request_nonces` 表、激活码原子 CAS 消费、续租 `server_time` 单调不回退（§5.3.6/5.4.3、§6.3.11、§10.1）；③机器指纹算法版本——`licenses` 新增 `fingerprint_schema_version`/`factor_hashes`、`machine_fingerprint_hash` 改完整 64 位、机器码解析透传与明文检测（§5.7.3、§6.3.3、§8.2）；④升级防降级——`versions` 新增 `release_sequence`(唯一单调)/`rollback_allowed`、发布时分配序号、检查更新下发序号、`UPG-2007`（§5.5/5.6、§6.3.6、§7.4.5）；⑤错误码全集补 `LIC-1008`/`UPG-2007`/`SVC-3003`/`SVC-3004`（§7.5）；⑥测试设计补 token/CAS/nonce/降级单测与 E2E（§9）。 | Claude |
| v2.2 | 2026-06-10 | 联调缺口补强（对齐契约 §7.2.1 新增）：VersionService 打包侧补**数据库迁移脚本随包交付**——升级包内固定 `migrations/` 目录承载本次迁移脚本（schema 版本前缀命名、覆盖 `from_schema`→`to_schema` 区间、`reversible=true` 配套 `*.down`），该目录整体纳入 `checksum_sha256` 计算与签名保护范围；OPS 只负责打包与完整性保护，脚本内容属 LCS 执行侧（§5.5.1 职责、§5.5.2 `attach_package`/`_finalize_package` docstring）。 | Claude |

---

**文档版本**：v2.2
**最后更新**：2026-06-10
**文档状态**：后端详细设计完成（已回填契约 v1.0 rev 安全闭环 + 迁移脚本打包约定），待评审
