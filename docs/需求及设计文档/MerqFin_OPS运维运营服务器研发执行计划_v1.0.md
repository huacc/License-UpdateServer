# MerqFin 运维运营服务器（MC-OPS）研发执行计划 v1.0

**文档类型**: 研发执行计划（施工蓝图）
**创建日期**: 2026-06-10
**状态**: Draft
**适用范围**: MC-OPS 运维运营服务器后端 + 管理后台前端（独立仓库，从 0 到 1）
**服务端根目录**: `D:\项目\开源项目\License-UpdateServer\`
**核心原则**: 契约为唯一基准、需求可追溯、阶段性 Gate 验收、先后端后前端、不过度设计

---

## 文档说明

本文档是 MC-OPS 运维运营服务器的**完整研发执行计划**，覆盖后端服务与管理后台前端两部分，从工程初始化到端到端测试与前后端联调的全流程规划。

本计划**只描述任务，不涉及具体代码实现**。每个子阶段包含：明确目标、产出物、验收标准（可量化、可勾选）、依赖关系、追溯来源。本计划作为后续实现时的施工记录与边界依据。

### 核心追溯文档

| 简称 | 文档 | 用途 |
|------|------|------|
| **后端详设** | 《MerqFin_OPS运维运营服务器后端详细设计文档_v2.0.md》 | 后端架构、服务、数据库、API、模块、测试、部署的唯一设计依据 |
| **UI 设计** | 《MerqFin_OPS运维运营服务器UI交互需求设计文档_v1.0.md》 | 管理后台前端的设计系统、页面线框、组件、状态机、API 规格依据 |
| **契约** | 《MerqFin_License与升级接口契约_v1.0.md》 | 对客面 API / License / 机器码 / manifest / 错误码 / 签名的唯一跨边界基准 |
| **OPS 需求** | 《MerqFin_OPS运维运营服务器需求文档_v1.0.md》 | REQ-MC-OPS-01~09 需求来源 |

> 本计划中所有 `后端详设 §x.y`、`UI §x.y`、`契约 §x.y`、`REQ-MC-OPS-0N` 均指向上述文档对应章节/需求编号。

### 计划原则

1. **契约为唯一基准**：对客面（`/api/contract/v1/*`）字段名、错误码、签名规范严格遵守契约，禁止多余字段；管理面（`/admin/api/v1/*`）遵守 UI §9。
2. **需求可追溯**：每个子阶段标注追溯来源章节，无追溯来源的任务（文档遗漏）显式标注 `[待决策]` 并说明任务目标。
3. **阶段性 Gate**：每个大阶段定义一个可量化、可验证的 Gate（G0、G1…），只有通过 Gate 才能进入下一阶段。
4. **依赖零循环**：前后阶段依赖严格单向，不允许靠后阶段的产物反向支撑靠前阶段。
5. **先后端后前端**：P0~P9 完成并通过 G9（后端全链路可用）后，才进入 P10~P14（前端）；P15 为前后端联调。
6. **测试前置**：核心模块（签名、状态机、防重放、防降级）在实现阶段即随附单元测试，不留到最后统一补。
7. **遗漏处理规则**：发现详设/需求遗漏或冲突时，必须：① 标记 `[待决策]`；② 暂停当前子阶段；③ 向负责人提问；④ 收到回复后更新计划并继续。

### 关键技术约束（已确认）

| 维度 | 约束 |
|------|------|
| 后端语言/框架 | Python + FastAPI + Uvicorn（模块化单体单进程，后端详设 §3.1） |
| 数据库 | SQLAlchemy 2.0 ORM 抽象层；**首版可用 SQLite 跑通，后切 PostgreSQL**。ORM 字段使用通用类型（`JSON`、`DateTime`、`String`）而非 PG 专有类型（JSONB/TIMESTAMPTZ），迁移由 Alembic 管理，确保两库可平滑切换 |
| 部署 | **不使用 Docker**；本地虚拟环境 + uvicorn/gunicorn 直接运行 |
| 异步 | 全异步 IO；唯一耗时点（上传包算 checksum + 签 manifest）用 FastAPI BackgroundTasks，不引入 Celery（后端详设 §3.3） |
| 签名 | Ed25519 非对称签名，私钥仅在 OPS、收敛于 `modules/security/`（后端详设 §3.2、§8.1） |
| 前端框架 | React 19 + Vite + Ant Design 5 + TypeScript + Zustand |
| 前端定位 | 内部单管理员控制台，不做多角色 RBAC（UI §1.2.1） |

> **SQLite→PG 兼容红线**：详设 §6.3 的 DDL 用了 PG 方言（`TIMESTAMPTZ`/`JSONB`）。本计划在 ORM 层统一用 SQLAlchemy 通用类型表达，由 Alembic 生成各库方言；任何依赖 PG 专有特性（如 GIN 索引、`SELECT ... FOR UPDATE SKIP LOCKED`）的地方必须显式标注并提供 SQLite 退化路径（见 P1、P5 相关说明）。

---

## 阶段总览

### 后端（P0~P9）

| 阶段 | 名称 | 核心产出 | Gate |
|------|------|---------|------|
| **P0** | 工程初始化与骨架 | 目录结构 + venv + 依赖 + 配置 + FastAPI 双 router 骨架 + DB 连接 | G0 |
| **P1** | 数据库模型与迁移 | 12 张表 ORM + Alembic 迁移 + SQLite/PG 双跑 + 种子脚本 | G1 |
| **P2** | 核心基础设施层 | 日志 + 异常体系（OpsError→契约§8）+ 中间件 + 双面统一响应 + 仓储基类 | G2 |
| **P3** | 安全模块（系统命门） | canonical + keystore + signing + hashing + 签名/验签闭环单测 | G3 |
| **P4** | 鉴权与防重放模块 | admin_auth（会话）+ api_auth（凭据哈希）+ nonce 防重放 + 依赖注入 | G4 |
| **P5** | 客户/实例/审计服务 | CustomerService + InstanceService + AuditService + 仓储 + 单测 | G5 |
| **P6** | License 签发与机器码 | LicenseService（在线/离线签发、吊销、状态机）+ MachineCodeService + 单测 | G6 |
| **P7** | 激活与续租服务 | 在线激活 + instance_token 全生命周期 + LeaseService（续租≠续期）+ 单测 | G7 |
| **P8** | 版本发布与升级分发 | VersionService + UpdateService + DownloadService + release_sequence 防降级 + 单测 | G8 |
| **P9** | 后端 API 落地与全链路测试 | 对客面 + 管理面全部 Router + 契约测试 + 集成测试 + 后端 E2E | G9 |

### 前端（P10~P14）

| 阶段 | 名称 | 核心产出 | Gate |
|------|------|---------|------|
| **P10** | 前端工程初始化与设计系统 | Vite+React+Antd 骨架 + 设计令牌 + 全局布局 + 路由 + Mock 基座 | G10 |
| **P11** | 类型/API 客户端/专业组件 | TS 类型（UI §6）+ API 客户端 + 7 个授权发布专业组件 + 状态徽章 | G11 |
| **P12** | 核心管理页面（一） | 登录 + 总览首页 + 客户与实例列表 + 实例详情 | G12 |
| **P13** | 核心管理页面（二） | License 签发向导 + License 列表与吊销 + 版本发布与升级包管理 | G13 |
| **P14** | 审计/健康页与前端测试 | 审计日志页 + 服务健康页 + 组件/页面测试 + 前端 E2E（Mock） | G14 |

### 联调（P15）

| 阶段 | 名称 | 核心产出 | Gate |
|------|------|---------|------|
| **P15** | 前后端联调与系统验收 | 真实后端联调 + 契约一致性回归 + 全 UC 端到端 + 安全护栏验收 | G15 |

---

## 全局依赖关系图

```mermaid
graph TD
    P0[P0 工程骨架] --> P1[P1 数据库模型]
    P0 --> P2[P2 基础设施层]
    P1 --> P3[P3 安全模块]
    P2 --> P3
    P1 --> P4[P4 鉴权与防重放]
    P2 --> P4
    P3 --> P4
    P1 --> P5[P5 客户/实例/审计]
    P2 --> P5
    P4 --> P5
    P3 --> P6[P6 License签发与机器码]
    P5 --> P6
    P6 --> P7[P7 激活与续租]
    P4 --> P7
    P3 --> P8[P8 版本发布与分发]
    P5 --> P8
    P4 --> P8
    P6 --> P9[P9 API落地与全链路测试]
    P7 --> P9
    P8 --> P9
    P9 --> P10[P10 前端骨架与设计系统]
    P10 --> P11[P11 类型/API/专业组件]
    P11 --> P12[P12 管理页面一]
    P11 --> P13[P13 管理页面二]
    P12 --> P14[P14 审计/健康页与前端测试]
    P13 --> P14
    P9 --> P15[P15 前后端联调与验收]
    P14 --> P15
```

**依赖纪律说明**：
- 后端各服务依赖严格遵循后端详设 §5.2.2 依赖矩阵：安全模块（P3）→ 鉴权（P4）→ 业务服务（P5~P8）。
- P7 依赖 P6（激活前必须能签发 License）；P8 独立于 P6/P7（版本发布不依赖授权签发，但 UpdateService 的"未授权拒绝"判定需 P6 的状态计算，故 P8 排在 P6 后）。
- 前端 P10~P14 全部以 Mock 数据独立开发，**不依赖后端运行**；只有 P15 联调才接真实后端。这样后端未全完成时前端也能并行推进，但 Gate 顺序上仍要求 G9 先于 G15。

---

## 前置要求：开发环境清单

> 本计划不涉及基础设施的具体安装方法，由开发者自行准备。**不使用 Docker**。

| 环境 | 要求 | 用途 | 验证方式 |
|------|------|------|---------|
| **Python** | 3.11+ | 后端运行时 | `python --version` |
| **数据库（首版）** | SQLite 3（Python 内置） | 开发期快速跑通，零安装 | `python -c "import sqlite3; print(sqlite3.sqlite_version)"` |
| **数据库（目标）** | PostgreSQL 16+ | 生产目标库；P1 起 ORM 即兼容，切换点见 P1.5 | `psql -c "SELECT version();"`（准备好后） |
| **Node.js** | 20 LTS+ | 前端构建运行时 | `node -v` / `npm -v` |

**环境策略**：后端 P0~P9 默认用 SQLite 跑通全部单测/集成/E2E；P1 与 P5 标注的"PG 专有特性退化点"确保后续切 PG 零返工。前端 P10~P14 用 Mock，不依赖任何数据库。所有调试在同一台开发机完成。

**网络/目录前置**：
- [ ] 服务端根目录 `D:\项目\开源项目\License-UpdateServer\` 可创建（本计划所有前后端代码落于此目录）
- [ ] 私钥目录可写且可设置受限权限（后端详设 §10.2，`keys/`）
- [ ] 升级包/License 存储目录可写（`storage/`）

---

## 一、后端研发计划（P0~P9）

---

### P0: 工程初始化与骨架

**目标**：在 `D:\项目\开源项目\License-UpdateServer\` 下从 0 搭建后端项目骨架，建立完整目录结构、虚拟环境、依赖、配置管理、FastAPI 双 router 应用入口与数据库连接，确保项目可启动、健康检查可访问、数据库可连通。

**追溯来源**：后端详设 §4 后端工程目录设计、§2.1 总体架构图、§10.1 配置项、§10.2 部署形态、§10.3 健康检查。

---

#### P0.1 仓库与虚拟环境

**目标**：初始化独立仓库与 Python 虚拟环境，锁定依赖。

**产出物**：
- 后端根目录 `License-UpdateServer/backend/`（或仓库根，见 P0.2 目录决策）
- `pyproject.toml`：项目元数据与依赖声明
- `.env.example`：环境变量模板（含 §10.1 全部配置项）
- `.gitignore`：忽略 `.env`、`keys/`、`storage/`、`__pycache__`、本地 SQLite 文件
- `README.md`：启动说明

**验收标准**：
- [ ] 虚拟环境创建成功（Python 3.11+）
- [ ] 依赖安装零错误，至少含：fastapi、uvicorn[standard]、gunicorn、sqlalchemy>=2.0、alembic、aiosqlite（SQLite 异步驱动）、asyncpg（PG 异步驱动，预装）、pydantic>=2、pydantic-settings、cryptography（Ed25519）、argon2-cffi（管理员口令）、structlog、aiofiles、python-multipart、pytest、pytest-asyncio、httpx（测试客户端）
- [ ] `python -c "import fastapi, sqlalchemy, cryptography, argon2, structlog; print('OK')"` 输出 OK
- [ ] `.env.example` 含 §10.1 全部 10 项配置（DATABASE_URL、OPS_PRIVATE_KEY_PATH、OPS_KEY_ID、STORAGE_PACKAGES_DIR、STORAGE_LICENSES_DIR、DOWNLOAD_TOKEN_TTL_SECONDS、INSTANCE_TOKEN_GRACE_SECONDS、NONCE_FRESHNESS_WINDOW_SECONDS、NONCE_CLEANUP_INTERVAL_SECONDS、ADMIN_SESSION_TTL_SECONDS、ENVIRONMENT、DEV_ALLOW_HMAC）

**依赖**：无前置。

**追溯来源**：后端详设 §3.1 核心技术栈、§10.1 配置项。

---

#### P0.2 完整目录结构创建

**目标**：按后端详设 §4 目录树创建完整骨架与所有 `__init__.py`。

**产出物**：
- `app/` 下完整结构：`api/contract_v1/`、`api/admin_v1/`、`api/middleware/`、`services/`、`domain/{entities,value_objects,rules}/`、`modules/{security,machinecode,package,observability}/`、`infrastructure/{database,repositories}/`、`tasks/`、`bootstrap/`
- `keys/`、`storage/{packages,licenses}/`、`tests/{unit,integration,contract,e2e}/` 目录
- `alembic.ini` 占位

**验收标准**：
- [ ] 目录结构与后端详设 §4 目录树逐项一致
- [ ] 所有 Python 包含 `__init__.py`
- [ ] 四层物理分离清晰：`api/`（接口）、`services/`（应用）、`domain/`（领域）、`infrastructure/`（基础设施）、`modules/`（可复用能力）
- [ ] `api/contract_v1/schemas.py` 与 `api/admin_v1/schemas.py` 物理分开（防契约字段泄漏，§4 分层约定）

**依赖**：P0.1。

**追溯来源**：后端详设 §4 目录树及"领域包内分层约定"。

---

#### P0.3 配置管理模块

**目标**：基于 pydantic-settings 实现配置加载，支持 SQLite/PG 双库 URL 切换。

**产出物**：
- `app/settings.py`：Settings 类，加载 §10.1 全部配置项
- `.env`（本地，不提交）

**验收标准**：
- [ ] Settings 含 §10.1 全部配置项，类型与默认值正确（DOWNLOAD_TOKEN_TTL=3600、NONCE_FRESHNESS_WINDOW=300、ADMIN_SESSION_TTL=28800、DEV_ALLOW_HMAC 默认 false）
- [ ] `DATABASE_URL` 支持 `sqlite+aiosqlite:///./ops.db` 与 `postgresql+asyncpg://...` 两种格式，应用代码不感知差异
- [ ] 同步连接串属性正确生成（供 Alembic 用）
- [ ] 配置可被环境变量覆盖
- [ ] `from app.settings import settings` 可正常导入

**依赖**：P0.2。

**追溯来源**：后端详设 §10.1 配置项、§3.3 存储决策。

---

#### P0.4 FastAPI 应用入口与双 router 骨架

**目标**：创建 `app/main.py`，挂载对客面/管理面双 router（占位）、生命周期事件、两个健康检查端点。

**产出物**：
- `app/main.py`：FastAPI 实例、lifespan、双 router 挂载、异常处理器占位
- `app/api/contract_v1/router.py`（前缀 `/api/contract/v1`，挂 health）
- `app/api/admin_v1/router.py`（前缀 `/admin/api/v1`，挂 health）

**验收标准**：
- [ ] `uvicorn app.main:app` 启动成功
- [ ] `GET /api/contract/v1/health` 返回轻量探活（status + server_time，不鉴权，§10.3）
- [ ] `GET /admin/api/v1/health` 返回占位健康响应（后续 P5/P9 补全 DB/存储/keystore 状态）
- [ ] Swagger UI 可访问，对客面与管理面分组清晰
- [ ] lifespan startup/shutdown 中预留 DB 连接初始化/释放占位

**依赖**：P0.3。

**追溯来源**：后端详设 §4（main.py 职责）、§7.3.5 对客健康、§7.4.7 管理健康、§10.3 健康检查。

---

#### P0.5 数据库连接管理

**目标**：创建异步 engine/session 与 DeclarativeBase，验证 SQLite 连通（PG 预留）。

**产出物**：
- `app/infrastructure/database/session.py`：async engine、async_sessionmaker、`get_db` 依赖
- `app/infrastructure/database/base.py`：DeclarativeBase

**验收标准**：
- [ ] SQLite 异步连接成功（`sqlite+aiosqlite`）
- [ ] `get_db()` 可正常 yield AsyncSession
- [ ] 应用启动初始化连接、关闭释放
- [ ] 切换 `DATABASE_URL` 为 PG 串后连接代码无需改动（连通性待 PG 环境就绪后验证）

**依赖**：P0.3、P0.4。

**追溯来源**：后端详设 §6.4 ORM 映射、§3.3 存储决策、§10.2 部署。

---

**P0 阶段 Gate（G0）** — 全部满足方可进入 P1：
- [ ] G0.1：虚拟环境与依赖安装零错误
- [ ] G0.2：目录结构与后端详设 §4 完全一致
- [ ] G0.3：Settings 可加载全部配置，SQLite/PG URL 双格式均可解析
- [ ] G0.4：FastAPI 启动成功，对客/管理两个 health 端点均可访问
- [ ] G0.5：SQLite 异步连接成功

**失败行动**：依赖冲突→检查 Python 版本与包版本；health 不可达→检查 router 前缀与挂载。

---

### P1: 数据库模型与迁移

**目标**：将后端详设 §6.3 的 12 张表转为 SQLAlchemy 2.0 ORM 模型（用通用类型保证 SQLite/PG 双跑），配置 Alembic 迁移，建立种子脚本，并明确标注 PG 专有特性的 SQLite 退化路径。

**追溯来源**：后端详设 §6 数据库设计（§6.1 原则、§6.2 ER、§6.3.1~6.3.11 DDL、§6.4 ORM 映射、§6.5 事务边界）。

---

#### P1.1 核心业务表 ORM（7 张）

**目标**：定义 customers、instances、licenses、leases、activation_codes、versions、download_tokens 的 ORM 模型。

**产出物**：
- `app/infrastructure/database/models.py`（首批 7 张表）

**验收标准**：
- [ ] `customers`（§6.3.1）、`instances`（§6.3.2）字段/约束一致，instances 含指纹绑定、心跳、当前版本、状态
- [ ] `licenses`（§6.3.3）含 `fingerprint_schema_version`、`factor_hashes`、`machine_fingerprint_hash`(64hex)、`degradation_policy`、签名成品字段
- [ ] `leases`（§6.3.4）**物理独立于 licenses.expires_at**，含 `lease_version`、`(license_id, lease_version)` 唯一约束（续租≠续期结构护栏）
- [ ] `activation_codes`（§6.3.5）含 `code_hash`、`status`（unused/used）
- [ ] `versions`（§6.3.6）含 `release_sequence`(唯一单调)、`rollback_allowed`、`db_migration`、`signed_manifest`、`state`
- [ ] `download_tokens`（§6.3.7）含 `token_hash`、`instance_id` 绑定、`expires_at`、`used`
- [ ] JSON 类字段用 SQLAlchemy 通用 `JSON` 类型（非 PG `JSONB`）；时间用 `DateTime(timezone=True)`（非 `TIMESTAMPTZ` 字面量）
- [ ] 关联用软链接（应用层维护），与 §6.1 原则一致

**依赖**：P0.5。

**追溯来源**：后端详设 §6.3.1~6.3.7、§6.4 ORM 映射示例。

---

#### P1.2 安全与审计表 ORM（5 张）

**目标**：定义 audit_logs、admins、instance_tokens、request_nonces 的 ORM 模型（凑齐 12 张表）。

**产出物**：
- 在 `models.py` 追加：AuditLog、Admin、InstanceToken、RequestNonce

**验收标准**：
- [ ] `audit_logs`（§6.3.8）append-only 语义，含操作者/时间/客户/实例/类型/结果/IP/参数摘要；ORM 层不提供 update/delete 方法
- [ ] `admins`（§6.3.9）单账号，口令哈希字段（argon2，不存明文）
- [ ] `instance_tokens`（§6.3.10）含 `token_hash`、`instance_id`、`license_id`、`status`(active/grace/revoked)、轮换时间（契约 §2.4）
- [ ] `request_nonces`（§6.3.11）含 `(instance_id, nonce)` 唯一约束、`seen_at`（契约 §2.5）
- [ ] 表总数为 12，与后端详设 §4「12 张表」一致

**依赖**：P1.1。

**追溯来源**：后端详设 §6.3.8~6.3.11、契约 §2.4/§2.5。

---

#### P1.3 Alembic 迁移配置与初始迁移

**目标**：配置 Alembic，生成并执行初始迁移，SQLite 建库成功。

**产出物**：
- `alembic.ini`、`app/infrastructure/database/migrations/env.py`、`versions/0001_initial.py`

**验收标准**：
- [ ] `alembic upgrade head` 在 SQLite 执行成功，12 张表全部创建
- [ ] env.py 正确导入 Base.metadata，使用同步连接串
- [ ] 迁移可重复（downgrade/upgrade 往返不报错）
- [ ] 通过 SQL 验证：12 张表、关键唯一约束（leases、activation_codes、instance_tokens、request_nonces、versions.release_sequence）均存在

**依赖**：P1.1、P1.2。

**追溯来源**：后端详设 §4（migrations/）、§10.2（alembic upgrade head）。

---

#### P1.4 种子与初始化脚本

**目标**：提供初始管理员与最小种子数据脚本。

**产出物**：
- `app/bootstrap/seed_admin.py`：创建单管理员（口令 argon2 哈希）
- `app/bootstrap/health_checks.py`：启动自检占位

**验收标准**：
- [ ] 运行后 admins 表存在 1 个管理员，口令为 argon2 哈希（非明文）
- [ ] 脚本幂等（重复执行不报错、不重复插入）
- [ ] 可选种子：1 个示例客户 + 1 个实例，便于后续联调

**依赖**：P1.3。

**追溯来源**：后端详设 §4（bootstrap/seed_admin.py）、§5.7.7 AdminAuthService。

---

#### P1.5 SQLite→PG 兼容性退化点登记 ⭐

**目标**：显式登记详设 §6.3 中所有 PG 专有特性，给出 SQLite 退化路径，确保后续切 PG 零返工。这是文档未明确、按最佳实践补充的任务。

**产出物**：
- `docs/PG兼容性退化点.md`（仓库内）：逐项列出 PG 专有点与退化方案

**验收标准**：
- [ ] 登记并给出退化方案：① `JSONB`→通用 `JSON`（SQLite 存 TEXT，PG 存 JSONB，Alembic 按方言生成）；② `TIMESTAMPTZ`→`DateTime(timezone=True)`；③ 若详设含 GIN 索引/数组类型→标注 SQLite 不支持，改用 JSON + 应用层处理；④ 并发消费 `activation_codes`/`leases` 的原子性：PG 用行级锁，SQLite 用单写事务串行化，**两者都通过"UPDATE ... WHERE status='unused'（受影响行数判定）"的 CAS 写法实现**（契约 §2.5.2），不依赖库特有锁语义
- [ ] 标注哪些集成测试必须在 PG 上复跑（CAS 并发、JSON 查询）才算最终验收
- [ ] `[待决策]` 标注：若详设 §6.3 出现 SQLite 完全无法表达的约束，暂停并提问

**依赖**：P1.1、P1.2。

**追溯来源**：后端详设 §6.1 设计原则、§6.3 DDL（PG 方言）、契约 §2.5.2 幂等与并发；**SQLite 退化为本计划按最佳实践补充**。

---

**P1 阶段 Gate（G1）**：
- [ ] G1.1：12 张表 ORM 定义完成，字段/约束与详设 §6.3 一致
- [ ] G1.2：Alembic 迁移在 SQLite 执行成功，全部表/约束创建
- [ ] G1.3：种子脚本可幂等运行，初始管理员存在且口令哈希化
- [ ] G1.4：PG 兼容性退化点登记完成，CAS 写法不依赖库特有锁
- [ ] G1.5：切换 DATABASE_URL 为 PG 串后 `alembic upgrade head` 可成功（PG 环境就绪时验证；未就绪则标注为待 PG 复验项）

**失败行动**：迁移失败→检查 ORM 通用类型使用；唯一约束缺失→核对 §6.3 约束定义。

---

### P2: 核心基础设施层

**目标**：实现日志、异常体系、中间件、双面统一响应结构、仓储基类，为所有业务服务提供统一基座。重点是异常体系要能映射到契约 §8 错误码。

**追溯来源**：后端详设 §7.1 API 设计原则、§7.2 管理面统一响应、§7.5 错误码处理、§4（middleware/、observability/）、契约 §8 错误码。

---

#### P2.1 结构化日志与可观测性

**目标**：实现 structlog 配置，支持 request_id 贯穿、凭据脱敏。

**产出物**：
- `app/modules/observability/logging.py`

**验收标准**：
- [ ] structlog 输出 JSON，含 request_id、时间戳、级别
- [ ] 凭据脱敏规则：`instance_token`/`download_token`/`activation_code`/口令一律不入日志明文（仅后 4 位掩码或全掩码），与契约 §2.4.1 一致
- [ ] 可被中间件注入 request_id 上下文

**依赖**：P0.2。

**追溯来源**：后端详设 §4（observability/logging.py）、契约 §2.4.1（不入日志）。

---

#### P2.2 异常体系与错误码映射

**目标**：定义 OpsError 异常层次，建立到契约 §8 / UI §9.6 错误码的映射。

**产出物**：
- `app/core/exceptions.py`（或 `app/exceptions.py`）：OpsError 基类及子类

**验收标准**：
- [ ] 基类 OpsError 含 error_code、message、suggested_action、http_status
- [ ] 覆盖契约 §8 全部错误码的 OPS 触发子集：LIC-1001/1002/1003/1007/1008、UPG-2003/2007、SVC-3003/3004（与后端详设 §7.5.1「OPS 侧触发错误码全集」逐一对齐）
- [ ] 管理面错误（鉴权失败、资源不存在、停用护栏冲突）有对应异常
- [ ] 单元测试验证每个异常映射到正确 error_code 与 HTTP 状态

**依赖**：P0.2。

**追溯来源**：后端详设 §7.5、§7.5.1 错误码全集、契约 §8、UI §9.6。

---

#### P2.3 中间件（request_id / 错误处理 / 访问日志）

**目标**：实现三个中间件并挂载到 main.py。

**产出物**：
- `app/api/middleware/request_context.py`、`error_handler.py`、`access_log.py`

**验收标准**：
- [ ] request_context 为每请求生成 request_id，响应头返回，贯穿日志与审计
- [ ] error_handler 捕获 OpsError → **对客面**输出契约 §8 格式 `{contract_version, error_code, message, suggested_action}`；**管理面**输出 UI §9 统一结构
- [ ] 两面错误格式物理区分，不串用
- [ ] access_log 输出脱敏结构化访问日志

**依赖**：P0.4、P2.1、P2.2。

**追溯来源**：后端详设 §4（middleware/）、§7.2 管理面响应、§7.5 错误处理。

---

#### P2.4 双面统一响应与仓储基类

**目标**：定义对客面/管理面响应模型与仓储基类。

**产出物**：
- `app/api/contract_v1/schemas.py`（对客 DTO 基类，snake_case，字段=契约原文）
- `app/api/admin_v1/schemas.py`（管理 DTO 基类，alias_generator=to_camel）
- `app/infrastructure/repositories/` 仓储基类（通用 CRUD，无业务逻辑）

**验收标准**：
- [ ] 对客 DTO 强制 snake_case 且字段名 = 契约原文，无多余字段（§4 约定）
- [ ] 管理 DTO 出入参 camelCase（与 UI §6 TS 类型对齐）
- [ ] 管理面统一响应结构与后端详设 §7.2 一致
- [ ] 仓储基类提供 async CRUD，审计表仓储仅 append（无 update/delete）

**依赖**：P0.5、P1.1。

**追溯来源**：后端详设 §7.2 管理面响应、§4 分层约定、UI §6 类型定义。

---

**P2 阶段 Gate（G2）**：
- [ ] G2.1：structlog 正常输出 JSON，凭据脱敏生效
- [ ] G2.2：OpsError 体系覆盖 §7.5.1 错误码全集，映射单测通过
- [ ] G2.3：三中间件挂载成功，对客/管理错误格式正确区分
- [ ] G2.4：双面 DTO 基类与仓储基类就绪，命名规范符合 §4
- [ ] G2.5：应用启动成功，两个 health 端点正常

**失败行动**：错误格式串用→检查 error_handler 按路由前缀分流；脱敏失效→检查日志处理器。

---

### P3: 安全模块（系统命门）

**目标**：实现 `modules/security/` 全部能力——规范化 JSON、私钥加载（keystore）、Ed25519 签名唯一出口（signing）、哈希工具（hashing），并完成签名→验签闭环单元测试。这是整个系统的安全地基，私钥相关代码必须全部收敛于此模块。

**追溯来源**：后端详设 §8.1 安全模块、§3.2 签名算法决策、§8.5 模块汇总、§9.2.1 签名验签闭环、契约 §2.2 签名密钥、§2.3 规范化签名。

---

#### P3.1 规范化 JSON（canonical）

**目标**：实现契约 §2.3 规范化算法，作为签名的输入基准。

**产出物**：
- `app/modules/security/canonical.py`

**验收标准**：
- [ ] 实现：删除 `signature` 字段、递归按 key 升序、分隔符无空格、UTF-8 编码（契约 §2.3 步骤 1~3）
- [ ] 保留 `signature_algorithm`、`key_id` 参与签名
- [ ] 单元测试：同一对象不同 key 顺序 → 规范化字节完全一致；嵌套对象/数组正确处理

**依赖**：P0.2。

**追溯来源**：后端详设 §8.1、契约 §2.3 规范化签名规范。

---

#### P3.2 KeyStore（私钥单一加载点）

**目标**：实现私钥/公钥加载、key_id 管理、轮换支持。

**产出物**：
- `app/modules/security/keystore.py`

**验收标准**：
- [ ] 从 `OPS_PRIVATE_KEY_PATH` 加载 Ed25519 私钥，携带 `OPS_KEY_ID`
- [ ] 私钥仅此模块可触碰；提供公钥导出（供验签测试）
- [ ] 支持多 key_id 以备轮换（契约 §2.2）
- [ ] 私钥加载失败给出明确错误，不泄漏私钥内容到日志
- [ ] 单元测试：加载、key_id 匹配、缺失私钥的错误处理

**依赖**：P0.3。

**追溯来源**：后端详设 §8.1.2 KeyStore 接口、契约 §2.2。

---

#### P3.3 SigningService（私钥唯一出口）⭐

**目标**：实现 `sign_license` / `sign_manifest`，是系统中唯一调用私钥的出口。

**产出物**：
- `app/modules/security/signing.py`

**验收标准**：
- [ ] `sign_license(license_dict) -> license_dict`：canonical → Ed25519 签名 → 回填 `signature`、`signature_algorithm="Ed25519"`、`key_id`
- [ ] `sign_manifest(manifest_dict) -> manifest_dict`：同上
- [ ] 仅依赖 keystore + canonical，不被业务层以外的模块 import（私钥单出口护栏）
- [ ] `DEV_ALLOW_HMAC` 仅 dev 可启用 HMAC 降级，生产 false 时启用即报错（契约 §2.2）
- [ ] 单元测试见 P3.5

**依赖**：P3.1、P3.2。

**追溯来源**：后端详设 §8.1.3 SigningService、§3.2 签名决策、契约 §2.2。

---

#### P3.4 Hashing（凭据哈希与指纹比对）

**目标**：实现授权码/令牌哈希、机器指纹比对工具。

**产出物**：
- `app/modules/security/hashing.py`

**验收标准**：
- [ ] SHA-256 哈希（十六进制小写）用于 activation_code / instance_token / download_token 入库前哈希（契约 §2.4.1）
- [ ] 机器指纹比对：合成摘要全等比对；提供 factor_hashes 逐因子比对辅助（容忍策略在客户侧，OPS 仅比对绑定值）
- [ ] 常量时间比较防时序侧信道
- [ ] 单元测试：哈希稳定性、比对正确性

**依赖**：P0.2。

**追溯来源**：后端详设 §8.1.4 ApiAuth（只比哈希）、契约 §2.4.1、§2.6 指纹算法。

---

#### P3.5 签名→验签闭环单元测试 ⭐（最高优先级）

**目标**：验证签发的 License/manifest 可被独立验签通过，篡改必失败。

**产出物**：
- `tests/unit/test_signing_roundtrip.py`

**验收标准**：
- [ ] 签发 License → 用公钥独立验签通过
- [ ] 签发 manifest → 验签通过
- [ ] 任意字段篡改后验签失败（对应契约 §10.3「License 任意字段篡改 → LIC-1004」由客户侧触发，此处验证签名层）
- [ ] 规范化顺序无关：打乱 key 顺序后验签仍通过
- [ ] 覆盖率：security 模块 ≥ 90%

**依赖**：P3.3。

**追溯来源**：后端详设 §9.2.1 签名验签闭环（最高优先级）、§8.1.5 端到端签发验签时序。

---

**P3 阶段 Gate（G3）**：
- [ ] G3.1：canonical 规范化与契约 §2.3 一致，顺序无关性验证通过
- [ ] G3.2：keystore 私钥加载成功，私钥不外泄
- [ ] G3.3：signing 签发 License/manifest 成功，私钥单出口（CI 静态检查：security 外无 import 私钥）
- [ ] G3.4：hashing 凭据哈希与指纹比对正确
- [ ] G3.5：签名→验签闭环单测 100% 通过，篡改必败，覆盖率 ≥ 90%

**失败行动**：验签失败→优先排查 canonical 两侧不一致；私钥泄漏→检查 import 边界。

---

### P4: 鉴权与防重放模块

**目标**：实现管理面会话鉴权（admin_auth）、对客面凭据校验（api_auth）、nonce 防重放，并建立依赖注入（`current_admin`、`verify_api_credential`）。这是所有受保护接口的统一闸门。

**追溯来源**：后端详设 §5.7.6 ApiAuthService、§5.7.7 AdminAuthService、§8.1.4 ApiAuth、§4（dependencies.py）、契约 §2.4 鉴权、§2.5 防重放。

---

#### P4.1 AdminAuthService（管理面会话）

**目标**：实现管理员登录、会话签发/校验、登出、改密、登录限流。

**产出物**：
- `app/modules/security/admin_auth.py`、`app/services/admin_auth_service.py`

**验收标准**：
- [ ] 口令用 argon2 校验（不存明文）
- [ ] 登录成功签发会话（TTL=ADMIN_SESSION_TTL_SECONDS），登出失效
- [ ] 改密后旧会话失效
- [ ] 登录失败限流（防爆破），失败记审计
- [ ] 单账号模型，不做多角色（UI §1.2.1）
- [ ] 单元测试：登录成功/失败、会话过期、改密失效旧会话、限流触发

**依赖**：P3.4、P1.2（admins 表）。

**追溯来源**：后端详设 §5.7.7 AdminAuthService、§8.1.4。

---

#### P4.2 ApiAuthService（对客凭据校验）

**目标**：实现 activation_code 校验、Bearer instance_token 校验、download_token 校验，全部只比哈希。

**产出物**：
- `app/modules/security/api_auth.py`、`app/services/api_auth_service.py`

**验收标准**：
- [ ] activation_code 校验：哈希命中 + 状态 unused（消费在 P7 的 CAS）
- [ ] instance_token 校验：Bearer 提取 → 哈希命中 + status active/grace + 绑定 instance_id/license_id 一致 → 失败 `LIC-1008`（契约 §2.4.2 鉴权矩阵）
- [ ] download_token 校验：哈希命中 + 未过期 + 未使用 + instance 绑定一致 → 失败 `UPG-2003`
- [ ] 凭据明文不落库/不入日志
- [ ] 单元测试：命中/未命中/过期/绑定不符/状态错误各分支

**依赖**：P3.4、P1.1、P1.2。

**追溯来源**：后端详设 §5.7.6 ApiAuthService、§8.1.4、契约 §2.4.2 鉴权矩阵。

---

#### P4.3 防重放（nonce + 请求新鲜度）

**目标**：实现 request_time 新鲜度校验与 (instance_id, nonce) 去重。

**产出物**：
- `app/infrastructure/repositories/request_nonce_repository.py`、防重放校验逻辑（api_auth 或独立 helper）

**验收标准**：
- [ ] request_time 与服务器时间偏差 > ±NONCE_FRESHNESS_WINDOW（默认 300s）→ `SVC-3003`（契约 §2.5.1）
- [ ] 窗口内 (instance_id, nonce) 重复 → `SVC-3004`；唯一约束兜底并发
- [ ] 过期 nonce 按 NONCE_CLEANUP_INTERVAL 清理（后台周期任务或惰性清理）
- [ ] SQLite/PG 均通过唯一约束实现去重（P1.5 退化点）
- [ ] 单元测试：时偏拒绝、重复 nonce 拒绝、窗口外遗忘、并发同 nonce 仅一次成功

**依赖**：P1.2（request_nonces）、P2.2（SVC 错误码）。

**追溯来源**：后端详设 §5.7.6（防重放）、§9.2.5、契约 §2.5.1/§2.5.2。

---

#### P4.4 依赖注入装配

**目标**：实现 `dependencies.py`，提供 `get_db`、`current_admin`、`verify_api_credential`。

**产出物**：
- `app/dependencies.py`

**验收标准**：
- [ ] `current_admin`：从会话解析管理员，未登录/过期 → 401
- [ ] `verify_api_credential`：对客接口统一 Bearer 校验依赖（封装 P4.2）
- [ ] 健康检查端点不挂鉴权依赖
- [ ] 单元测试：受保护端点缺凭据被拒、合法凭据放行

**依赖**：P4.1、P4.2、P4.3。

**追溯来源**：后端详设 §4（dependencies.py）、§7.3/§7.4 各接口鉴权要求。

---

**P4 阶段 Gate（G4）**：
- [ ] G4.1：管理员登录/会话/改密/限流正确，口令 argon2
- [ ] G4.2：三类对客凭据校验只比哈希，失败码正确（LIC-1008 / UPG-2003）
- [ ] G4.3：防重放 SVC-3003/SVC-3004 生效，并发去重正确
- [ ] G4.4：依赖注入装配完成，受保护端点闸门生效
- [ ] G4.5：本阶段单元测试 100% 通过

**失败行动**：并发重放未拦截→检查唯一约束与 CAS；会话不失效→检查会话存储与 TTL。

---

### P5: 客户/实例/审计服务

**目标**：实现 CustomerService、InstanceService、AuditService 及其仓储，承载客户/实例 CRUD、停用护栏、指纹绑定、心跳回写、append-only 审计。这是 License 签发的前置数据基础。

**追溯来源**：后端详设 §5.7.1 CustomerService、§5.7.2 InstanceService、§5.7.4 AuditService、§6.3.1/6.3.2/6.3.8、REQ-MC-OPS-01/03。

---

#### P5.1 AuditService（append-only）

**目标**：实现审计写入（仅 append）与检索，供所有服务调用。

**产出物**：
- `app/services/audit_service.py`、`app/infrastructure/repositories/audit_repository.py`

**验收标准**：
- [ ] 记录：操作者、时间、客户、实例、操作类型、结果、IP、参数摘要（§6.3.8）
- [ ] 仓储无 update/delete（append-only 护栏）
- [ ] 支持按客户/实例/类型/时间范围检索
- [ ] 操作失败也记录（含失败原因）
- [ ] 预留审计动作枚举：含 `license.token_rotate`/`license.token_reset`（契约 §2.4.3）、签发/吊销/发布/下载授权
- [ ] 单元测试：写入、检索过滤、append-only 不可变

**依赖**：P1.2、P2.4。

**追溯来源**：后端详设 §5.7.4 AuditService、§6.3.8、REQ-MC-OPS-03。

---

#### P5.2 CustomerService（停用护栏）

**目标**：实现客户 CRUD 与停用护栏。

**产出物**：
- `app/services/customer_service.py`、`app/infrastructure/repositories/customer_repository.py`

**验收标准**：
- [ ] 创建/编辑/停用客户，记审计
- [ ] 停用护栏：停用客户后其实例不得继续在线激活/续租（REQ-MC-OPS-01 验收）
- [ ] 一个客户可绑定多实例
- [ ] 单元测试：CRUD、停用后激活被拒

**依赖**：P5.1、P1.1。

**追溯来源**：后端详设 §5.7.1 CustomerService、REQ-MC-OPS-01。

---

#### P5.3 InstanceService（指纹绑定与心跳）

**目标**：实现实例 CRUD、机器指纹绑定、心跳/版本回写。

**产出物**：
- `app/services/instance_service.py`、`app/infrastructure/repositories/instance_repository.py`

**验收标准**：
- [ ] 实例 CRUD，记录名称/客户/环境/联系人/备注
- [ ] 绑定机器指纹摘要（§6.3.2）
- [ ] 回写最近心跳、当前版本、License 状态
- [ ] 停用实例后激活/续租被拒（与 CustomerService 护栏一致）
- [ ] 单元测试：CRUD、指纹绑定、停用拒绝

**依赖**：P5.1、P5.2、P1.1。

**追溯来源**：后端详设 §5.7.2 InstanceService、§6.3.2、REQ-MC-OPS-01。

---

**P5 阶段 Gate（G5）**：
- [ ] G5.1：AuditService append-only，检索过滤正确，审计动作枚举齐备
- [ ] G5.2：CustomerService 停用护栏生效
- [ ] G5.3：InstanceService 指纹绑定、心跳回写、停用拒绝正确
- [ ] G5.4：本阶段单元测试 100% 通过，覆盖率 ≥ 85%

**失败行动**：停用护栏失效→检查激活/续租前置状态校验链。

---

### P6: License 签发与机器码

**目标**：实现 LicenseService（在线签发、离线签发、吊销、服务端权威状态机）与 MachineCodeService（机器码解析 + 隐私校验），完成离线签发闭环。这是授权能力的核心。

**追溯来源**：后端详设 §5.3 LicenseService、§5.3.7 状态机、§5.7.3 MachineCodeService、§8.2 机器码模块、§6.3.3、契约 §3 License、§4 机器码、§2.6 指纹，REQ-MC-OPS-05/07。

---

#### P6.1 领域：License 状态机与降级规则

**目标**：实现服务端权威状态计算与四档降级规则（纯函数，不依赖框架）。

**产出物**：
- `app/domain/value_objects/{edition,license_state,degradation_policy,version_no}.py`
- `app/domain/rules/{license_state_rules,degradation_rules}.py`

**验收标准**：
- [ ] license_state：issued/valid/expiring_soon/expired/revoked（§5.3.7 状态机）
- [ ] degradation_policy 值对象与契约 §3.4 字段一致（mode/expiring_soon_days/grace_*/restricted_on_grace_end）
- [ ] 四档降级判定纯函数（正常/临近/宽限降级/受限），与契约 §3.4.2 一致
- [ ] **不实现 locked 整机硬锁**（产品恒不锁死，§11 刻意不做）
- [ ] 单元测试：各状态边界、降级档位切换（§9.2.3）

**依赖**：P0.2。

**追溯来源**：后端详设 §5.3.7 状态机、§9.2.3 状态机与降级、契约 §3.4。

---

#### P6.2 MachineCodeService（机器码解析）

**目标**：解析机器码文件，校验隐私约束，透传 schema_version 与 factor_hashes。

**产出物**：
- `app/modules/machinecode/parser.py`、`app/services/machine_code_service.py`

**验收标准**：
- [ ] 解析契约 §4 机器码：instance_id、machine_fingerprint_hash(64hex)、fingerprint_schema_version、factor_hashes、platform
- [ ] 隐私校验：检测到疑似原始硬件明文（完整 MAC/序列号样式而非定长摘要）→ 拒绝并告警（契约 §4.3）
- [ ] 格式错误 → `LIC-1007`
- [ ] 单元测试：合法解析、明文检测拒绝、格式错误

**依赖**：P3.1、P2.2。

**追溯来源**：后端详设 §5.7.3 MachineCodeService、§8.2 机器码模块、契约 §4/§2.6。

---

#### P6.3 LicenseService 签发与吊销

**目标**：实现在线签发、离线签发（基于机器码）、吊销、状态计算，编排签名与审计。

**产出物**：
- `app/services/license_service.py`、`app/infrastructure/repositories/license_repository.py`

**验收标准**：
- [ ] 签发：组装契约 §3 License（含 fingerprint_schema_version、factor_hashes 原样签入）→ 调 SigningService → 落库 → 记审计（REQ-MC-OPS-05）
- [ ] 离线签发：导入机器码（P6.2）→ 隐私校验 → 签发 mode=offline、lease_required=false 的 License（REQ-MC-OPS-07）
- [ ] 吊销：置 License/实例 revoked，并使该实例所有 instance_token 失效（契约 §2.4.3，token 表操作在 P7 接入，本阶段预留接口）
- [ ] 状态计算调用 P6.1 规则
- [ ] License 任意字段篡改 → 验签必败（沿用 P3.5）
- [ ] 单元测试：在线/离线签发、吊销、状态计算

**依赖**：P6.1、P6.2、P3.3、P5.1、P5.3。

**追溯来源**：后端详设 §5.3 LicenseService、§6.3.3、契约 §3、REQ-MC-OPS-05/07。

---

**P6 阶段 Gate（G6）**：
- [ ] G6.1：状态机与四档降级规则单测通过，无 locked 态
- [ ] G6.2：机器码解析正确，明文检测拒绝生效（LIC-1007）
- [ ] G6.3：在线/离线签发可生成可验签 License，factor_hashes 原样签入
- [ ] G6.4：吊销逻辑正确，审计记录完整
- [ ] G6.5：本阶段单元测试 100% 通过，覆盖率 ≥ 85%

**失败行动**：离线 License 验签失败→检查 factor_hashes 是否被改动后再签名。

---

### P7: 激活与续租服务

**目标**：实现对客在线激活（含 instance_token 一次性下发、激活码 CAS 消费）、instance_token 全生命周期（轮换/吊销/重置）、LeaseService（续租≠续期），这是对客鉴权模型的核心闭环。

**追溯来源**：后端详设 §5.3.5/5.3.6 激活、§5.4 LeaseService（续租≠续期）、§5.4.3 续租伪代码、§6.3.4/6.3.5/6.3.10、契约 §2.4/§2.5/§5.3/§5.4，REQ-MC-OPS-06。

---

#### P7.1 在线激活与 instance_token 下发

**目标**：实现激活流程：校验授权码（CAS 消费）→ 校验指纹 → 签发 License → 一次性下发 instance_token。

**产出物**：
- 扩展 `license_service.py`（激活编排）、`app/infrastructure/repositories/{activation_code,instance_token}_repository.py`

**验收标准**：
- [ ] 激活码原子 CAS 消费：`UPDATE activation_codes SET status='used' WHERE code_hash=? AND status='unused'`，受影响 0 行 → `LIC-1001`；并发同码仅一次成功（契约 §2.5.2）
- [ ] 指纹不匹配 → `LIC-1002`；实例/客户停用 → `LIC-1003`
- [ ] 激活成功生成 instance_token（CSPRNG ≥32B Base64URL），**只存 SHA-256 哈希**，明文仅随响应返回一次（契约 §2.4.1）
- [ ] 响应含 License + instance_token + 初始 lease
- [ ] nonce/request_time 防重放接入（P4.3）
- [ ] 单元测试：正常激活、并发重复激活仅一次、指纹/停用拒绝、重放拒绝

**依赖**：P6.3、P4.2、P4.3。

**追溯来源**：后端详设 §5.3.6 激活伪代码、§9.2.5、契约 §2.4.1/§2.5.2/§5.3、REQ-MC-OPS-06。

---

#### P7.2 instance_token 轮换/吊销/重置

**目标**：实现 token 全生命周期管理。

**产出物**：
- 扩展 `instance_token_repository.py`、相关服务方法

**验收标准**：
- [ ] 轮换：续租响应可下发 `next_instance_token`，旧 token 进 grace（INSTANCE_TOKEN_GRACE_SECONDS）后失效，记审计 `license.token_rotate`（契约 §2.4.3）
- [ ] 吊销：吊销实例/License 时该实例所有 token 立即 revoked
- [ ] 重置：凭授权码重新激活换发新 token（旧作废）；授权码用尽由管理面重置激活配额，记审计 `license.token_reset`
- [ ] token 校验失败统一 `LIC-1008`（不区分过期/吊销/不存在）
- [ ] 单元测试：轮换 grace、吊销立即失效、重置换发

**依赖**：P7.1。

**追溯来源**：后端详设 §5.7.6、契约 §2.4.3。

---

#### P7.3 LeaseService（续租≠续期）⭐

**目标**：实现在线续租，租约物理独立于 expires_at，含吊销感知与 server_time 单调。

**产出物**：
- `app/services/lease_service.py`、`app/infrastructure/repositories/lease_repository.py`

**验收标准**：
- [ ] 续租只延长 lease（租约心跳），**不修改 License.expires_at**（结构护栏：lease 独立表，§5.4.4）
- [ ] Bearer instance_token 鉴权（P4.2）
- [ ] `(license_id, lease_version)` 唯一递增；并发续租仅一个落最新版本（契约 §2.5.2）
- [ ] 被吊销 → 返回 `revoked`（LCS 据此进受限）；其余凭据失效返回 `LIC-1008`
- [ ] server_time 单调不回退（契约 §2.5.2）
- [ ] 可选下发 next_instance_token（接 P7.2 轮换）
- [ ] 单元测试：续租不改 expires_at（§9.2.2 结构护栏）、并发版本唯一、吊销感知、server_time 单调、重放拒绝

**依赖**：P7.1、P7.2、P4.2、P4.3。

**追溯来源**：后端详设 §5.4 LeaseService、§5.4.3 续租伪代码、§9.2.2 续租≠续期、§6.3.4、契约 §5.4/§2.5.2、REQ-MC-OPS-06。

---

**P7 阶段 Gate（G7）**：
- [ ] G7.1：激活码 CAS 并发仅一次成功，instance_token 只存哈希、明文仅一次
- [ ] G7.2：token 轮换/吊销/重置正确，LIC-1008 统一
- [ ] G7.3：续租不改 expires_at（结构护栏单测通过），版本唯一、吊销感知、server_time 单调
- [ ] G7.4：激活/续租重放防护（SVC-3003/3004）生效
- [ ] G7.5：本阶段单元测试 100% 通过，覆盖率 ≥ 90%（核心闭环）

**失败行动**：续租误改 expires_at→检查 lease 表与 license 表是否被同一事务错误联动。

---

### P8: 版本发布与升级分发

**目标**：实现 VersionService（版本生命周期、包上传、后台 checksum+签 manifest、release_sequence 单调分配、migrations 打包纳入 checksum）、UpdateService（检查更新、兼容/授权判定）、DownloadService（一次性下载令牌）。

**追溯来源**：后端详设 §5.5 VersionService、§5.6 UpdateService/DownloadService、§8.3 升级包模块、§8.4 版本兼容模块、§6.3.6/6.3.7、契约 §7 manifest、§5.5/§5.6，REQ-MC-OPS-08/09。

---

#### P8.1 领域：版本兼容与防降级规则

**目标**：实现版本兼容（min/max + requires_feature）与 release_sequence 防降级纯函数。

**产出物**：
- `app/domain/rules/compatibility_rules.py`、`app/modules/version/`（兼容纯函数）

**验收标准**：
- [ ] min/max_upgradable_version 兼容判定，超出 → `UPG-2002`
- [ ] release_sequence 防降级：低于水位且非 rollback → `UPG-2007`（契约 §7.3）
- [ ] requires_feature 与授权匹配判定
- [ ] 单元测试：兼容边界、防降级、回滚包放行（§9.2.4）

**依赖**：P0.2。

**追溯来源**：后端详设 §8.4 版本兼容模块、§9.2.4、契约 §7.2/§7.3。

---

#### P8.2 VersionService（发布生命周期 + 后台签名）

**目标**：实现版本 draft→ready→published→archived，包上传、后台 checksum+签 manifest、release_sequence 分配、migrations 打包。

**产出物**：
- `app/services/version_service.py`、`app/infrastructure/repositories/version_repository.py`、`app/tasks/package_tasks.py`、`app/modules/package/{checksum,storage}.py`

**验收标准**：
- [ ] 版本状态机 draft→ready→published→archived（§5.5.6）
- [ ] 包上传流式落盘，不进内存（§8.3）
- [ ] 后台 BackgroundTask：算 SHA-256（**含包内 `migrations/` 目录**，契约 §7.2.1）→ 组装 manifest（契约 §7.1）→ 签名 → 回写 ready
- [ ] publish 时分配全局单调递增 release_sequence；archived 不下调水位（§5.5.5）
- [ ] migrations 打包：声明 `db_migration.migrates=true` 但缺 `migrations/` → 阻止发布（契约 §7.2.1，缺步由 LCS 侧拦截，OPS 侧校验目录存在性）
- [ ] rollback_allowed 默认 false，仅回滚包置 true
- [ ] 单元测试：状态流转、release_sequence 单调、后台签名回写、migrations 缺失阻止发布

**依赖**：P8.1、P3.3、P5.1。

**追溯来源**：后端详设 §5.5 VersionService、§5.5.6、§8.3、§6.3.6、契约 §7.1/§7.2.1、REQ-MC-OPS-08。

---

#### P8.3 UpdateService（检查更新）

**目标**：实现检查更新，返回可升级版本 + release_sequence + 授权/兼容判定。

**产出物**：
- `app/services/update_service.py`

**验收标准**：
- [ ] Bearer instance_token 鉴权（P4.2）
- [ ] 返回 latest_version、release_sequence、force、release_notes、package 元数据（契约 §5.5）
- [ ] 未授权/过期 → update_available=false + reason
- [ ] 兼容判定调 P8.1 规则
- [ ] 下架版本不出现在结果（REQ-MC-OPS-08 验收）
- [ ] 单元测试：有更新/无更新/未授权/下架不可见

**依赖**：P8.1、P8.2、P4.2、P6.1（状态计算）。

**追溯来源**：后端详设 §5.6 UpdateService、§5.6.3 检查更新伪代码、契约 §5.5、REQ-MC-OPS-09。

---

#### P8.4 DownloadService（一次性下载令牌）

**目标**：实现下载授权令牌签发与下载端点校验。

**产出物**：
- `app/services/download_service.py`、`app/infrastructure/repositories/download_token_repository.py`

**验收标准**：
- [ ] download-grant：签发限时（DOWNLOAD_TOKEN_TTL）、一次性、绑定 instance_id 的 token，只存哈希（契约 §2.4.1/§5.6）
- [ ] 下载端点消费 token：CAS 置 used=true；重复使用/过期/换实例 → `UPG-2003`
- [ ] 大文件下载交 Nginx X-Accel-Redirect（应用不占内存，§10.2；本地开发用 FileResponse 退化）
- [ ] 单元测试：令牌签发、一次性消费、重复拒绝、跨实例拒绝

**依赖**：P8.3、P4.2、P3.4。

**追溯来源**：后端详设 §5.6 DownloadService、§5.6.4 下载授权时序、§6.3.7、契约 §5.6、REQ-MC-OPS-09。

---

**P8 阶段 Gate（G8）**：
- [ ] G8.1：版本兼容/防降级规则单测通过（UPG-2002/UPG-2007）
- [ ] G8.2：版本状态机正确，后台 checksum+签 manifest 回写成功，release_sequence 单调
- [ ] G8.3：migrations 打包纳入 checksum，缺失阻止发布
- [ ] G8.4：检查更新授权/兼容判定正确，下架不可见
- [ ] G8.5：下载令牌一次性绑定实例，重复/跨实例拒绝
- [ ] G8.6：本阶段单元测试 100% 通过，覆盖率 ≥ 85%

**失败行动**：release_sequence 非单调→检查 publish 分配逻辑与并发；checksum 不含 migrations→检查打包范围。

---

### P9: 后端 API 落地与全链路测试

**目标**：将 P3~P8 的服务装配为完整的对客面（contract_v1）与管理面（admin_v1）HTTP 接口，补全管理健康检查，并完成契约一致性测试、集成测试、后端 E2E 业务流测试。这是后端交付前的总验收。

**追溯来源**：后端详设 §7.3 对客面 API、§7.4 管理面 API、§9.3 端到端业务流程、§9.4 契约兼容性基线、§9.5 安全测试、契约 §5/§10.3，UI §9 API 规格。

---

#### P9.1 对客面 API 落地（contract_v1）

**目标**：实现契约 §5 全部对客接口。

**产出物**：
- `app/api/contract_v1/{licenses,updates,downloads,health}.py` + schemas.py

**验收标准**：
- [ ] `POST /api/contract/v1/licenses/activations`（§7.3.1）
- [ ] `POST /api/contract/v1/licenses/leases`（§7.3.2）
- [ ] `POST /api/contract/v1/updates/check`（§7.3.3）
- [ ] `POST /api/contract/v1/updates/download-grant`（§7.3.4）
- [ ] `GET /api/contract/v1/health`（§7.3.5，不鉴权）
- [ ] `GET /api/contract/v1/updates/download`（§7.3.6，token 校验）
- [ ] DTO 字段名 = 契约原文，无多余字段；错误响应 = 契约 §8 格式
- [ ] 鉴权矩阵正确（激活无 Bearer，其余必须 Bearer）

**依赖**：P7、P8。

**追溯来源**：后端详设 §7.3、契约 §5。

---

#### P9.2 管理面 API 落地（admin_v1）

**目标**：实现 UI §9 / 后端详设 §7.4 全部管理接口。

**产出物**：
- `app/api/admin_v1/{auth,customers,instances,licenses,versions,audits,health}.py` + schemas.py

**验收标准**：
- [ ] 认证 `/admin/api/v1/auth/*`（§7.4.1，登录/登出/改密）
- [ ] 客户 `/admin/api/v1/customers`（§7.4.2）
- [ ] 实例 `/admin/api/v1/instances`（§7.4.3）
- [ ] License `/admin/api/v1/licenses`（§7.4.4，issue/offline-issue/machine-code/parse/revoke/download）
- [ ] 版本 `/admin/api/v1/versions`（§7.4.5，创建/上传/manifest/发布/下架）
- [ ] 审计 `/admin/api/v1/audits`（§7.4.6）
- [ ] 健康 `/admin/api/v1/health`（§7.4.7，补全 DB/存储可写/最近失败数/keystore 加载状态）
- [ ] 出入参 camelCase，与 UI §6/§9 对齐；全部挂 current_admin 鉴权（health 除外）

**依赖**：P5、P6、P7、P8、P4.4。

**追溯来源**：后端详设 §7.4、UI §9、§10.3 健康检查。

---

#### P9.3 契约一致性测试

**目标**：验证对客面字段/错误码与契约逐字一致。

**产出物**：
- `tests/contract/` 测试集

**验收标准**：
- [ ] 每个对客接口请求/响应字段名与契约 §5 逐字比对
- [ ] 错误码触发与契约 §8 一致（LIC-1001/1002/1003/1007/1008、UPG-2003/2007、SVC-3003/3004）
- [ ] License/manifest 文件结构与契约 §3/§7 一致
- [ ] 契约兼容性基线（契约 §10.3）全部用例通过

**依赖**：P9.1。

**追溯来源**：后端详设 §9.4 契约兼容性基线、契约 §10.3。

---

#### P9.4 集成测试（服务 + 库）

**目标**：服务层接真实 DB 的集成测试，覆盖 CAS 并发等需真库验证项。

**产出物**：
- `tests/integration/` 测试集

**验收标准**：
- [ ] 关键流程接 SQLite 跑通：激活、续租、签发、版本发布、下载授权
- [ ] CAS 并发（激活码、租约版本、下载令牌一次性）在真库验证仅一次成功
- [ ] **P1.5 标注的 PG 必复跑项**在 PG 环境复验（CAS 并发、JSON 查询）；PG 未就绪则标注为待复验
- [ ] 审计写入贯穿验证

**依赖**：P9.1、P9.2。

**追溯来源**：后端详设 §9.1 测试策略、§9.2.5、P1.5 退化点。

---

#### P9.5 后端 E2E 业务流测试

**目标**：端到端验证三大业务流（无前端，用 httpx 直调 API）。

**产出物**：
- `tests/e2e/` 测试集

**验收标准**：
- [ ] 在线激活全链路（§9.3.1）：授权码→激活→instance_token→续租→吊销感知
- [ ] 离线签发闭环（§9.3.2）：机器码解析→离线签发→验签
- [ ] 版本发布与下载授权（§9.3.3）：创建→上传→签 manifest→检查更新→下载授权→一次性下载→防降级拒旧包
- [ ] 安全测试要点（§9.5）：私钥隔离、凭据脱敏、防重放、防降级抽样验证

**依赖**：P9.1、P9.2、P9.3、P9.4。

**追溯来源**：后端详设 §9.3 端到端业务流程、§9.5 安全测试要点。

---

**P9 阶段 Gate（G9）** — 后端交付门，必须全绿才进前端联调（P15 前置）：
- [ ] G9.1：对客面 6 个端点全部实现，字段/错误码契约一致
- [ ] G9.2：管理面 7 组接口全部实现，camelCase 与 UI 对齐，鉴权生效
- [ ] G9.3：契约一致性测试 + 契约兼容性基线（§10.3）全部通过
- [ ] G9.4：集成测试通过，CAS 并发在真库仅一次成功
- [ ] G9.5：三大 E2E 业务流通过，安全要点抽验通过
- [ ] G9.6：管理健康检查反映 DB/存储/keystore 真实状态
- [ ] G9.7：私钥单出口 CI 静态检查通过（security 外无私钥 import）

**失败行动**：契约字段不符→以契约为准修正 DTO；E2E 失败→按业务流分段定位到具体服务。

---

## 二、前端研发计划（P10~P14）

> 前端为 OPS 管理后台控制台。**全程以 Mock 数据独立开发，不依赖后端运行**（Mock 契约严格对齐 P9 已落地的管理面 `/admin/api/v1/*` 出入参与 UI §9）。技术栈：React 19 + Vite + Ant Design 5 + TypeScript + Zustand。追溯主依据为 UI 设计文档。

---

### P10: 前端工程初始化与设计系统

**目标**：从 0 搭建前端工程骨架，落地 UI §2 设计系统与 §3 全局布局/导航，配置路由与 Mock 基座。

**追溯来源**：UI §2 完整设计系统、§3 全局布局与导航、§1.2 设计原则。

---

#### P10.1 项目初始化与目录结构

**目标**：在 `D:\项目\开源项目\License-UpdateServer\frontend\` 用 Vite 创建 React+TS 项目，安装依赖，建立目录结构。

**产出物**：
- `frontend/`：Vite + React 19 + TS 项目；`package.json`、`vite.config.ts`、`tsconfig.json`、`tailwind.config.js`（若用 Tailwind）、`.eslintrc`、`.prettierrc`
- 目录骨架：`src/app/`（入口/路由/Provider）、`src/features/`（按页面域：overview/customers/instances/licenses/versions/audits/health/auth）、`src/shared/`（components/hooks/utils/types/api/constants）、`src/design-system/`（tokens/components/styles）、`src/mocks/`（handlers/data）

**验收标准**：
- [ ] `npm run dev` 启动成功，浏览器可访问默认页
- [ ] 依赖就绪：antd@5、react-router-dom@6、zustand、axios、@tanstack/react-query（可选）、msw、vitest、@testing-library/react、playwright
- [ ] 路径别名 `@/` 可用，TS 零编译错误
- [ ] ESLint + Prettier 生效

**依赖关系**：无（前端起点）。**追溯来源**：UI §1.4 文档使用说明、§3。

---

#### P10.2 设计系统落地（设计令牌）

**目标**：将 UI §2 的色彩/字体/间距/圆角/阴影/状态徽章规范固化为设计令牌与全局样式。

**产出物**：
- `src/design-system/tokens/`：`colors.ts`（§2.1.1 基础色 + §2.1.2 授权与发布场景专用色）、`typography.ts`（§2.2）、`spacing.ts`（§2.3）、`motion.ts`
- `src/design-system/styles/tokens.css`：CSS 变量；Antd `ConfigProvider` 主题 token 映射

**验收标准**：
- [ ] 色彩令牌与 UI §2.1.1/§2.1.2 逐项一致（含 License 状态语义色：valid/expiring_soon/lease_grace/restricted/revoked）
- [ ] 字号阶（含 §2.2 的页面标题 22px 等）、间距、圆角、阴影令牌齐全
- [ ] §2.4 状态徽章规范可用：6+ 种 License 状态、版本状态、签名状态各有对应色与标签
- [ ] Antd 主题与令牌联动（主色、圆角、字体）

**依赖关系**：P10.1。**追溯来源**：UI §2.1、§2.2、§2.3、§2.4。

---

#### P10.3 全局布局与导航

**目标**：实现 UI §3 的整体信息架构、顶部栏、左侧导航、页面标题区。

**产出物**：
- `src/shared/components/Layout/`：`AppLayout.tsx`（顶部栏 64px + 左侧导航 220px/折叠 64px + 内容区）、`TopBar.tsx`（含管理员菜单：改密/退出）、`SideNav.tsx`、`PageHeader.tsx`（标题区 72px：标题+说明+主操作按钮）

**验收标准**：
- [ ] 信息架构与 UI §3.1 一致：一级模块为 运营总览 / 客户实例 / License / 版本发布 / 审计 / 系统；**无多角色"用户权限"模块**（单管理员，UI §3.1 注）
- [ ] 顶部栏 64px、左侧导航 220px（可折叠 64px）、标题区 72px，尺寸与 §3.2~§3.5 一致
- [ ] 当前导航项高亮；折叠态正常
- [ ] 页面标题区右侧主操作按钮槽位（如"签发 License""创建版本"）按 §3.5 就位

**依赖关系**：P10.2。**追溯来源**：UI §3.1~§3.5。

---

#### P10.4 路由与 Mock 基座（MSW）

**目标**：配置路由结构与占位页；建立 MSW Mock 基座，对齐管理面 `/admin/api/v1/*`。

**产出物**：
- `src/app/router.tsx`：登录路由 + 主布局下子路由（总览/客户实例/实例详情/License 签发/License 列表/版本发布/审计/健康）
- `src/mocks/`：MSW handlers 骨架 + 各资源 Mock 数据；`browser.ts`

**验收标准**：
- [ ] 全部页面占位路由可访问；未登录跳转登录页
- [ ] MSW 启动，请求 `/admin/api/v1/*` 返回 Mock；路径/出入参字段命名与 UI §9 + P9 管理面一致（camelCase）
- [ ] Mock 覆盖：customers/instances/licenses/versions/audits/health/auth 基础读写

**依赖关系**：P10.3。**追溯来源**：UI §9 API 规格、后端详设 §7.4 管理面 API。

---

**P10 阶段 Gate（G10）**：
- [ ] G10.1：`npm run dev` / `npm run build` 成功，TS 零错
- [ ] G10.2：设计令牌与 UI §2 一致，状态徽章可用
- [ ] G10.3：全局布局尺寸与导航结构符合 UI §3（单管理员、无 RBAC 菜单）
- [ ] G10.4：路由齐全，MSW 生效且字段命名对齐 UI §9

**失败行动**：令牌不符→逐项比对 §2；布局尺寸偏差→对照 §3.2 像素表。

---

### P11: 类型定义 / API 客户端 / 授权发布专业组件

**目标**：落地 UI §6 全部 TS 类型、API 客户端封装、UI §5 的 7 个授权与发布专业组件。这是所有页面的复用基座。

**追溯来源**：UI §6 数据结构与类型定义、§5 授权与发布专业组件、§8 组件库规格、§9 API 规格。

---

#### P11.1 TypeScript 类型定义

**目标**：将 UI §6 的枚举与接口类型全部落地，作为页面与 API 的类型契约。

**产出物**：
- `src/shared/types/`：`enums.ts`（§6.1 基础枚举：edition、licenseState、versionState、signatureState 等）、`customer.ts`/`instance.ts`（§6.2，含 `InstanceDetailData` 实例凭据/token 状态/指纹 schema 版本）、`license.ts`（§6.3）、`version.ts`（§6.4，含 `release_sequence`、`rollback_allowed`、`PackageSignResultDTO.dbMigration`）、`audit.ts`（§6.5）

**验收标准**：
- [ ] 枚举值与 UI §6.1 完全一致
- [ ] 所有接口字段与 UI §6.2~§6.5 一致，含本轮新增的实例凭据状态、指纹 schema 版本、release_sequence/rollback_allowed、迁移脚本探测结果（§6.6 字段来源与脱敏约定一并落地）
- [ ] 脱敏字段（凭据后 4 位掩码）在类型上有显式表达（如 `MaskedSecret` 类型）
- [ ] TS 零编译错误

**依赖关系**：P10.4。**追溯来源**：UI §6.1~§6.6。

---

#### P11.2 API 客户端封装

**目标**：封装 Axios 客户端与管理面 API 模块，统一响应解包、错误码映射、会话凭据携带。

**产出物**：
- `src/shared/api/client.ts`：Axios 实例（baseURL、超时、请求/响应拦截器：注入管理员会话、解包统一响应、错误码→提示映射）
- `src/shared/api/*.ts`：customers/instances/licenses/versions/audits/health/auth 各资源 API 方法

**验收标准**：
- [ ] 响应解包匹配后端详设 §7.2 管理面统一响应结构
- [ ] 错误码提示映射覆盖 UI §9.6 错误码对照表
- [ ] 401（会话失效）统一跳登录；危险操作错误（如吊销失败）有明确提示
- [ ] 所有 API 方法签名与 §11.1 类型对齐，走 MSW 可通

**依赖关系**：P11.1。**追溯来源**：UI §9.1 通用约定、§9.6、后端详设 §7.2。

---

#### P11.3 授权与发布专业组件

**目标**：实现 UI §5 的 7 个专业组件，供页面复用。

**产出物**（`src/shared/components/professional/`）：
- `LicenseStatusBadge`（§5.1）、`MachineCodeVerifyCard`（§5.2）、`SignatureBadge`（§5.3）、`ManifestPanel`（§5.4）、`LeaseCountdown`（§5.5）、`DangerConfirmDialog`（§5.6）、`AuditTrailLink` + `MaskedSecret`（§5.7）

**验收标准**：
- [ ] 各组件 Props 与 UI §8.2 OPS 专业组件 Props 规格一致
- [ ] `LicenseStatusBadge` 覆盖全部 License 状态语义色（§2.4 + §5.1）
- [ ] `DangerConfirmDialog` 实现危险操作二次确认护栏（§5.6，吊销/下架用）
- [ ] `MaskedSecret` 默认掩码、点击/hover 不泄露完整凭据（脱敏约定 §6.6）
- [ ] `ManifestPanel` 展示 manifest 校验状态（签名✅、checksum、release_sequence、迁移脚本纳入校验）
- [ ] 每个组件有 Storybook 或独立预览 + 基础渲染测试

**依赖关系**：P11.1。**追溯来源**：UI §5.1~§5.7、§8.2、§8.3。

---

**P11 阶段 Gate（G11）**：
- [ ] G11.1：UI §6 全部类型落地，TS 零错，含本轮新增字段
- [ ] G11.2：API 客户端走 MSW 全通，错误码映射齐全
- [ ] G11.3：7 个专业组件 Props 合规、渲染测试通过、危险护栏与脱敏生效

**失败行动**：类型缺字段→回查 §6 对应小节补全；组件 Props 不符→对照 §8.2。

---

### P12: 核心管理页面（一）— 登录 / 总览 / 客户实例 / 实例详情

**目标**：实现登录页、运营总览首页、客户与实例列表、实例详情页。

**追溯来源**：UI §4.8（登录）、§4.1（总览）、§4.2（客户与实例列表）、§4.3（实例详情）；REQ-MC-OPS-01/02。

---

#### P12.1 管理员登录页

**目标**：实现 UI §4.8 单管理员登录与服务健康概览入口。

**产出物**：`src/features/auth/LoginPage.tsx` + 会话状态（Zustand store）

**验收标准**：
- [ ] 登录表单（单账号），登录成功写会话、跳总览；失败有提示与限流提示
- [ ] 顶部栏"改密"入口可用（对接 `/admin/api/v1/auth/*`）
- [ ] 未登录访问任意页跳登录

**依赖关系**：P11.2。**追溯来源**：UI §4.8、后端详设 §7.4.1、§5.7.7 AdminAuthService。

---

#### P12.2 运营总览首页

**目标**：实现 UI §4.1 总览——待处理事项（即将到期/续租异常/待发布版本）+ 服务健康概览。

**产出物**：`src/features/overview/OverviewPage.tsx` + 卡片/列表组件

**验收标准**：
- [ ] 展示 §4.1 定义的概览块：授权与发布整体状态、待处理事项、服务健康概览
- [ ] 待处理项可跳转对应页面（即将到期→License 列表筛选等）
- [ ] 数据走 Mock，字段对齐 §9.5 健康/统计

**依赖关系**：P12.1。**追溯来源**：UI §4.1。

---

#### P12.3 客户与实例列表

**目标**：实现 UI §4.2——左侧客户列表 + 右侧该客户实例表格，支持客户 CRUD/停用、实例创建、查看授权与心跳。

**产出物**：`src/features/customers/CustomerInstanceListPage.tsx` + 客户表单/实例表单 Modal

**验收标准**：
- [ ] 左客户列表 + 右实例表格联动布局符合 §4.2 线框
- [ ] 客户创建/编辑/停用功能完整；停用客户其实例不可再激活的状态在 UI 有体现
- [ ] 实例表格展示授权状态、当前版本、最近心跳
- [ ] 走 Mock，字段对齐 §9.2 客户与实例

**依赖关系**：P12.1。**追溯来源**：UI §4.2、§9.2、REQ-MC-OPS-01。

---

#### P12.4 实例详情页

**目标**：实现 UI §4.3——实例完整档案：基本信息、机器指纹摘要、当前 License、租约/续租历史、版本与心跳、相关审计、**实例凭据状态与吊销/重置入口**。

**产出物**：`src/features/instances/InstanceDetailPage.tsx`

**验收标准**：
- [ ] 展示 §4.3 各区块；机器指纹摘要展示为截断显示（非算法变更，本轮已澄清）
- [ ] 实例凭据区展示 instance_token 状态（active/grace/revoked）、后 4 位掩码、吊销/重置入口（DangerConfirmDialog 护栏）
- [ ] 指纹 schema 版本展示；租约用 `LeaseCountdown` 倒计时
- [ ] 相关审计用 `AuditTrailLink` 跳转
- [ ] 走 Mock，字段对齐 §6.2 `InstanceDetailData` + §9.2

**依赖关系**：P11.3、P12.3。**追溯来源**：UI §4.3、§6.2、§5.5、§5.7、REQ-MC-OPS-01/02。

---

**P12 阶段 Gate（G12）**：
- [ ] G12.1：登录/会话/改密链路通，未登录拦截生效
- [ ] G12.2：总览块齐全、待办可跳转
- [ ] G12.3：客户实例列表 CRUD/停用完整，布局符合 §4.2
- [ ] G12.4：实例详情各区块齐全，凭据状态/吊销重置护栏、指纹 schema 版本到位

**失败行动**：布局偏差→对照 §4.x 线框；字段缺失→回查 §6/§9。

---

### P13: 核心管理页面（二）— License 签发 / License 列表 / 版本发布

**目标**：实现 License 签发向导（在线/离线）、License 列表与吊销、版本发布与升级包管理三大核心业务页面。

**追溯来源**：UI §4.4、§4.5、§4.6；§7 交互流程与状态机；REQ-MC-OPS-05/06/07/08/09。

---

#### P13.1 License 签发向导（在线 / 离线）

**目标**：实现 UI §4.4 分步向导，覆盖在线签发与离线（机器码导入）签发两条路径，确认前完整回显授权内容。

**产出物**：`src/features/licenses/IssueLicenseWizard.tsx` + 各步骤子组件

**验收标准**：
- [ ] 分步向导：选择客户实例 → 授权权益（edition/有效期/max_users/features）→ 降级策略（degradation_policy）→ 确认回显
- [ ] 离线路径：上传机器码 → `MachineCodeVerifyCard` 校验展示（指纹摘要、factor_hashes、schema 版本、隐私检测结果）→ 签发
- [ ] 确认步骤完整回显将签入的全部字段；提交后展示签名状态（`SignatureBadge`）
- [ ] 流程符合 §7.2（在线）/§7.3（离线闭环）状态机
- [ ] 走 Mock，字段对齐 §9.3

**依赖关系**：P11.3、P12.3。**追溯来源**：UI §4.4、§7.2、§7.3、§9.3、REQ-MC-OPS-05/07。

---

#### P13.2 License 列表与吊销

**目标**：实现 UI §4.5——全量 License 台账，按客户/实例/状态筛选，执行续租、重新签发、吊销（危险操作护栏）。

**产出物**：`src/features/licenses/LicenseListPage.tsx`

**验收标准**：
- [ ] 列表 + 多维筛选；状态用 `LicenseStatusBadge`
- [ ] 吊销走 `DangerConfirmDialog` 二次确认，符合 §7.5 吊销护栏流程
- [ ] 重新签发/续租入口可用
- [ ] 走 Mock，字段对齐 §9.3

**依赖关系**：P13.1。**追溯来源**：UI §4.5、§7.5、§9.3、REQ-MC-OPS-05/06。

---

#### P13.3 版本发布与升级包管理

**目标**：实现 UI §4.6——创建版本、上传升级包、生成 checksum 与签名 manifest、设置兼容范围与升级资格、发布/下架；含 `release_sequence`（自动分配）、`rollback_allowed`、迁移脚本纳入 checksum 的回显。

**产出物**：`src/features/versions/VersionPublishPage.tsx` + 创建版本向导 + `ManifestPanel`

**验收标准**：
- [ ] 列表 + 状态 Tab（草稿/已发布/已下架）符合 §4.6 线框
- [ ] 创建版本向导：版本信息 → 上传包 → 兼容与资格 → 确认发布；上传后回显 checksum、签名状态、`release_sequence`（自动分配、只读）、`migrations/` 纳入 checksum（📂 迁移脚本：N 个）
- [ ] `rollback_allowed` 仅回滚包显式可设；声明 `db_migration.migrates=true` 但缺 `migrations/` 时阻止发布并 🔴 提示
- [ ] 下架走危险护栏；下架后不出现在检查更新（Mock 行为体现）
- [ ] 走 Mock，字段对齐 §9.4 + `CreateVersionReq`/`PackageSignResultDTO`

**依赖关系**：P11.3。**追溯来源**：UI §4.6、§7.4、§9.4、REQ-MC-OPS-08/09、契约 §7/§7.2.1。

---

**P13 阶段 Gate（G13）**：
- [ ] G13.1：签发向导在线/离线双路径完整，确认回显齐全，离线机器码校验展示到位
- [ ] G13.2：License 列表筛选完整，吊销护栏符合 §7.5
- [ ] G13.3：版本发布向导完整，release_sequence/rollback_allowed/迁移脚本回显正确，下架护栏生效

**失败行动**：向导步骤缺失→对照 §4.4/§4.6 线框与 §7 状态机；字段不符→回查 §9.3/§9.4。

---

### P14: 审计/健康页与前端测试

**目标**：实现审计日志页、服务健康与登录页（健康部分），并完成前端组件/页面测试与基于 Mock 的前端 E2E。

**追溯来源**：UI §4.7、§4.8、§9.5、§10（响应式与可访问性）、§11（功能覆盖矩阵）。

---

#### P14.1 审计日志页

**目标**：实现 UI §4.7——只读敏感操作追溯，按客户/实例/操作类型/时间范围查询。

**产出物**：`src/features/audits/AuditLogPage.tsx`

**验收标准**：
- [ ] 多维筛选 + 只读列表；操作类型覆盖客户/实例/签发/续期/吊销/发布/下架/下载授权/API 失败/token 轮换重置
- [ ] 凭据相关字段脱敏（`MaskedSecret`）；走 Mock，字段对齐 §9.5
- [ ] 与各页"操作→审计追溯链"（§7.6）联动可跳转

**依赖关系**：P11.3。**追溯来源**：UI §4.7、§7.6、§9.5、REQ-MC-OPS-03。

---

#### P14.2 服务健康页

**目标**：实现 UI §4.8 健康部分——DB 连接、文件存储可写、最近任务失败数、keystore 加载状态（不含私钥）。

**产出物**：`src/features/health/HealthPage.tsx`

**验收标准**：
- [ ] 展示 §4.8 健康指标；走 Mock，字段对齐 §9.5 与后端详设 §10.3 管理健康检查
- [ ] 健康异常态有醒目提示

**依赖关系**：P12.1。**追溯来源**：UI §4.8、§9.5、后端详设 §10.3、REQ-MC-OPS-04。

---

#### P14.3 响应式、可访问性与多语言

**目标**：落地 UI §10 的断点策略、表格响应式降级、A11y、多语言基础。

**产出物**：响应式样式 + A11y 属性 + i18n 基础（如需）

**验收标准**：
- [ ] 断点策略符合 §10.1；表格在窄屏降级符合 §10.2
- [ ] 关键交互满足 §10.3 A11y（键盘可达、对比度、aria 标签）
- [ ] 多语言按 §10.4 预留（默认中文）

**依赖关系**：P12、P13。**追溯来源**：UI §10.1~§10.4。

---

#### P14.4 前端测试（组件 / 页面 / E2E-Mock）

**目标**：编写组件测试、页面集成测试与基于 Mock 的前端 E2E，覆盖 UI §11 功能覆盖矩阵。

**产出物**：
- `tests/unit/`（Vitest + RTL：专业组件、关键交互）
- `tests/integration/`（页面级，走 MSW）
- `tests/e2e/`（Playwright，走 Mock）

**验收标准**：
- [ ] 7 个专业组件单测通过（含危险护栏、脱敏断言）
- [ ] 三大核心页面（签发向导、License 列表吊销、版本发布）集成测试通过
- [ ] E2E 覆盖 §11.2 用例流程（OPS 段）：UC-01 维护客户实例、UC-02 签发、UC-03 发布、UC-04 审计查询
- [ ] §11.3 安全护栏覆盖项全部有对应测试（吊销二次确认、凭据脱敏、危险操作）

**依赖关系**：P12、P13、P14.1、P14.2。**追溯来源**：UI §11.1~§11.3。

---

**P14 阶段 Gate（G14）** — 前端交付门：
- [ ] G14.1：审计页筛选/脱敏/追溯链到位
- [ ] G14.2：健康页指标齐全，异常态提示
- [ ] G14.3：响应式/A11y/多语言符合 §10
- [ ] G14.4：组件+页面+E2E(Mock) 全通过，覆盖 §11 矩阵与安全护栏

**失败行动**：覆盖缺口→对照 §11.1 需求→页面矩阵补测；护栏缺失→对照 §11.3。

---

## 三、前后端联调与系统验收（P15）

### P15: 前后端联调与系统验收

**目标**：前端从 Mock 切换到真实后端（P9 产物），完成契约一致性回归、全用例端到端、安全护栏系统级验收。**前置：G9 与 G14 均已通过。**

**追溯来源**：后端详设 §9.3 E2E、§9.4 契约兼容性基线、§10.3 健康；UI §11、§12.3 跨阶段验收清单；契约 §10.3。

---

#### P15.1 联调环境对接与契约校准

**目标**：前端 API baseURL 切到真实后端，逐接口校验出入参与错误码一致性。

**产出物**：联调配置（环境变量切换 Mock/真实后端）+ 接口校准记录（差异清单）

**验收标准**：
- [ ] 管理面 7 组接口前后端逐一打通，字段命名（camelCase）与 UI §9 一致
- [ ] 统一响应解包、错误码提示映射与后端实际返回一致（UI §9.6 ↔ 契约 §8/后端 §7.5）
- [ ] 会话鉴权（登录/改密/会话失效跳登录）真实链路通
- [ ] 发现的契约差异全部以契约/UI 文档为准修正，记录在差异清单

**依赖关系**：G9、G14。**追溯来源**：UI §9、后端详设 §7.2/§7.4/§7.5。

---

#### P15.2 全用例端到端联调

**目标**：在真实后端上跑通 OPS 全部管理用例与对客面被调用链路。

**验收标准**：
- [ ] UC-01 维护客户与实例：创建客户→建实例→绑定→停用，停用后激活/续租被拒（对客面真实返回 `LIC-1003`）
- [ ] UC-02 签发 License：在线签发 + 离线（机器码导入）签发，前端导出的 License 可被验签（与后端 §9.3.2 一致）
- [ ] UC-03 发布版本：创建→上传→后台 checksum+签 manifest→发布；`release_sequence` 单调；下架后不出现在检查更新
- [ ] UC-04 审计查询：上述操作均可在审计页查到，凭据脱敏
- [ ] 对客面被调用链路抽验：激活返回一次性 `instance_token`，续租 Bearer 校验、吊销感知（前端吊销后，对客续租返回 revoked / `LIC-1008`）

**依赖关系**：P15.1。**追溯来源**：后端详设 §9.3、UI §11.2、契约 §5/§7。

---

#### P15.3 契约一致性与安全护栏系统验收

**目标**：跑通契约兼容性基线与安全护栏的系统级验收，作为分仓联调的最终门。

**验收标准**：
- [ ] 契约兼容性基线（契约 §10.3 / 后端 §9.4）全部通过：License 篡改验签失败、manifest 篡改拒绝、跨大版本拒绝、不可逆迁移阻断、缺失/伪造 instance_token 拒绝、重放激活码仅首个成功、重放续租拒绝、时间偏移拒绝、重复下载令牌拒绝、旧包降级 `UPG-2007`、换 1 因子通过/≥2 因子 device_mismatch
- [ ] 安全护栏（UI §11.3）系统级验证：吊销二次确认、凭据全程脱敏（库/日志/UI/审计）、私钥不出 OPS
- [ ] 健康检查双端（对客轻量 / 管理详细）真实反映状态
- [ ] 全链路无核心功能缺口，差异清单清零

**依赖关系**：P15.2。**追溯来源**：契约 §10.3、后端详设 §9.4/§9.5、UI §11.3、§12.3。

---

**P15 阶段 Gate（G15）** — 系统交付门：
- [ ] G15.1：管理面全接口前后端联调通过，契约差异清零
- [ ] G15.2：UC-01~04 + 对客被调用链路端到端通过
- [ ] G15.3：契约兼容性基线全绿
- [ ] G15.4：安全护栏系统级验收通过，私钥隔离确认
- [ ] G15.5：双端健康检查真实可用

**失败行动**：联调字段不符→以契约/UI 为准定位是前端解包还是后端 DTO 问题；安全基线失败→回到对应后端阶段（P3 签名 / P4 防重放 / P7 鉴权 / P8 防降级）修复后重测。

---

## 四、待决策项汇总（文档遗漏与需确认点）

> 以下为编写计划时识别出的、详设/UI/契约**未完全覆盖或需实现期确认**的点。按"遗漏处理规则"，执行到对应阶段时若仍未澄清，须标记 `[待决策]`、暂停该子阶段并提问。

| 编号 | 阶段 | 待决策内容 | 现计划默认处理 |
|------|------|-----------|---------------|
| D-1 | P1/P5 | SQLite 下并发激活 CAS：详设用 PG `UPDATE...WHERE status='unused'` 受影响行数判定；SQLite 写串行化下语义等价但需验证。`request_nonces` 若用进程内 TTL map 替代表，重启丢失窗口的影响 | 默认 ORM `UPDATE...WHERE` 行数判定（两库通用）；nonce 默认落表，进程内 map 作为 PG/SQLite 之外的可选优化，联调环境用表 |
| D-2 | P1 | 详设 §6.3 用 JSONB/TIMESTAMPTZ/GIN；SQLite 无对应类型与 GIN 索引 | ORM 统一用通用 `JSON`/`DateTime`；GIN 索引仅 PG 生效，SQLite 退化为普通查询，迁移脚本按方言分支 |
| D-3 | P10.1 | 前端目录根：本计划放 `License-UpdateServer\frontend\`（与后端 `backend\` 同级），文档未明确前后端是否同仓 | 默认前后端同仓（`License-UpdateServer\` 下 `backend/` + `frontend/`），如需分仓在 P10.1 调整 |
| D-4 | P10.2 | UI §2 设计令牌的具体色值/字号若有未列全项 | 缺项以 Antd 5 默认 token + §2 已列项就近取值，标注后提请确认 |
| D-5 | P14.3 | 多语言：UI §10.4 提到多语言但 OPS 为内部单管理员，是否首版做 i18n | 默认仅中文 + 预留 i18n 结构，不做多语言切换 |
| D-6 | 全局 | 私钥生成/轮换的运维流程（keystore 初始化、key_id 命名）详设 §8.1 给了接口未给运维 SOP | P3 实现 keystore 接口；运维 SOP 作为部署文档另出，本计划 P3 标注 `[待决策]` 提问是否需在本计划内补 |

---

## 五、需求/用例 → 阶段追溯矩阵

### 5.1 REQ-MC-OPS → 阶段

| 需求 | 名称 | 后端阶段 | 前端阶段 |
|------|------|---------|---------|
| REQ-MC-OPS-01 | 客户与实例管理 | P5 | P12.3 / P12.4 |
| REQ-MC-OPS-02 | API 认证与管理入口保护 | P4 | P12.1 |
| REQ-MC-OPS-03 | 审计日志 | P5（AuditService） | P14.1 |
| REQ-MC-OPS-04 | 服务健康与监控 | P2/P9（HealthService） | P14.2 |
| REQ-MC-OPS-05 | License 签发 | P6 | P13.1 |
| REQ-MC-OPS-06 | 在线激活与续租 | P7 | P13.2（续租入口） |
| REQ-MC-OPS-07 | 离线 License 生成 | P6（含机器码解析） | P13.1（离线路径） |
| REQ-MC-OPS-08 | 版本发布与升级包管理 | P8 | P13.3 |
| REQ-MC-OPS-09 | 检查更新与下载授权 | P8 | P13.3（资格展示） |

### 5.2 用例（OPS 段）→ 阶段

| 用例 | 名称 | 后端 | 前端 | 联调 |
|------|------|------|------|------|
| UC-01 | 维护客户与实例 | P5 | P12.3/P12.4 | P15.2 |
| UC-02 | 签发/续期 License | P6/P7 | P13.1/P13.2 | P15.2 |
| UC-03 | 发布升级版本 | P8 | P13.3 | P15.2 |
| UC-04 | 查看审计日志 | P5 | P14.1 | P15.2 |
| UC-05~06 | 在线/离线激活（OPS 被调用方） | P6/P7 | — | P15.2 |
| UC-09 | 在线检查并执行升级（OPS 被调用方） | P8 | — | P15.2 |

---

## 六、关键护栏清单（贯穿全程的不可妥协项）

实现任意阶段时，以下护栏一票否决，任何阶段 Gate 都隐含校验：

1. **私钥单出口**：私钥仅 `modules/security/`（keystore/signing）触碰，其余任何模块/服务/API 不得 import 私钥（P3 起，CI 静态检查，G9.7）。
2. **对客面零多余字段**：`/api/contract/v1/*` 的 DTO 字段名 = 契约原文，禁止泄漏内部字段（P9，G9.1）。
3. **续租≠续期**：lease 物理独立于 `licenses.expires_at`，续租永不改 expires_at（P7，G7）。
4. **凭据只存哈希 + 全程脱敏**：activation_code/instance_token/download_token 入库只存 SHA-256，日志/UI/审计/诊断全脱敏（P4/P5/前端 P11.3，G15.4）。
5. **防重放 + 防降级**：nonce ±300s 窗口 + CAS 幂等（P4/P7）；release_sequence 单调水位（P8）。
6. **不整机硬锁**：OPS 吊销只置 `revoked`，不存在 `locked` 态（P6 状态机）。
7. **迁移脚本完整性**：声明 `migrates=true` 必须有包内 `migrations/` 且纳入 checksum（P8/前端 P13.3，契约 §7.2.1）。

---

**文档版本**：v1.0
**最后更新**：2026-06-10
**文档状态**：研发执行计划初稿，待评审

