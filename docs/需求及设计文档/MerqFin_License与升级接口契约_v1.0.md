# MerqFin License 与升级接口契约 v1.0

## 文档元信息

**文档类型**: 接口与数据格式契约（Interface Contract）\
**创建日期**: 2026-06-09\
**文档版本**: v1.0\
**契约版本号**: `contract/v1`\
**状态**: Draft\
**适用范围**: MerqFin 运维运营服务器（MC-OPS，独立仓库）与客户侧本地运维服务（MC-LCS）/ 主应用（MC-APP，当前 MerqFin 仓库）之间的所有跨边界接口与文件格式\
**配套文档**:
- 《MerqFin_OPS运维运营服务器需求文档_v1.0.md》（厂商侧，独立 GitHub 仓库）
- 《MerqFin_本地运维服务与主应用License模块需求文档_v1.0.md》（客户侧，当前 MerqFin 仓库）
- 来源文档：《MerqFin_License与升级工程控制需求文档_v1.0.md》

**契约定位**：

本文档是两个仓库之间的**唯一对接基准**。任何跨边界的 API、License 文件、机器码文件、升级包 manifest 都以本文档为准。两侧实现不得依赖未在本文档登记的临时字段或口头约定。本文档独立于任一仓库的发布节奏演进，遵循 §10 的版本化与兼容性规则。

***

## 1. 契约范围与角色

### 1.1 跨边界关系

```
┌─────────────────────┐
│ MC-OPS 运维运营服务器（独立仓库）            │
│   持有签发私钥                                 │
└──────────┬──────────┘
           │ ① OPS API（HTTPS，公网/专线）
           │   契约见 §5
           ▼
┌─────────────────────┐
│ MC-LCS 本地运维服务（当前仓库，客户侧常驻）   │
│   内置验签公钥                                 │
└──────────┬──────────┘
           │ ② 本地 API（仅 localhost）
           │   契约见 §6
           ▼
┌─────────────────────┐
│ MC-APP 主应用（当前仓库，Web/API）            │
└─────────────────────┘

跨边界数据文件（契约见 §3、§4、§7）：
  · License 文件      OPS 签发 → LCS 验签
  · 机器码文件        LCS 导出 → OPS 导入
  · 升级包 manifest   OPS 签名 → LCS 验签
```

### 1.2 本文档约束的对象

| 编号 | 对接对象 | 生产方 | 消费方 | 章节 |
|------|---------|--------|--------|------|
| ① | OPS API | MC-OPS | MC-LCS | §5 |
| ② | 本地 API | MC-LCS | MC-APP | §6 |
| A | License 文件 | MC-OPS | MC-LCS | §3 |
| B | 机器码文件 | MC-LCS | MC-OPS | §4 |
| C | 升级包 manifest | MC-OPS | MC-LCS | §7 |
| — | 错误码 | 双方 | 双方 | §8 |
| — | 签名与密钥 | 双方 | 双方 | §2 |

### 1.3 不在本契约范围

- 各仓库内部实现细节（数据库结构、内部服务划分、UI）。
- MC-OPS 厂商内部管理后台的页面与接口（不跨边界）。
- MC-APP 与翻译业务自身的内部 API。

***

## 2. 通用约定

### 2.1 传输与编码

- ① OPS API 使用 HTTPS。② 本地 API 仅监听 `127.0.0.1`，可使用 HTTP 或本机命名管道/Unix socket。
- 所有 JSON 请求与响应使用 UTF-8。
- 时间统一使用 RFC 3339 / ISO 8601 UTC，带 `Z` 后缀，例如 `2026-06-09T12:00:00Z`。
- 所有跨边界 JSON 对象包含 `contract_version` 字段，值为 `"v1"`。
- 字节流字段（签名、机器码 payload）使用 Base64URL（无填充）编码。

### 2.2 签名与密钥（非对称）

| 项目 | 约定 |
|------|------|
| 签名算法 | Ed25519（`signature_algorithm = "Ed25519"`） |
| 私钥归属 | 仅存于 MC-OPS 运维运营服务器，不下发客户侧 |
| 公钥分发 | 验签公钥内置于 MC-LCS（随产品交付），并支持配置覆盖 |
| 密钥标识 | 每个公钥有 `key_id`，签名对象携带 `key_id` 以支持轮换 |
| 签名范围 | 对"规范化 JSON（去除 `signature` 字段后按 key 升序、无多余空白）"的 UTF-8 字节签名 |
| checksum | 文件完整性使用 SHA-256，十六进制小写 |

> 说明：原始兼容实现使用 HMAC-SHA256（对称密钥 `TRANSLATE_SIGNING_KEY`），不满足"私钥不进入客户环境"要求。`contract/v1` 起一律使用 Ed25519 非对称签名。对称实现仅可作为 dev 环境降级开关，不得用于交付。

### 2.3 签名计算规范（canonical form）

1. 取待签名 JSON 对象，删除 `signature` 字段（保留 `signature_algorithm`、`key_id`）。
2. 递归按 key 升序排序，分隔符无空格（`,` 与 `:`）。
3. UTF-8 编码得到字节串 `M`。
4. `signature = Base64URL(Ed25519_Sign(private_key, M))`。
5. 验签方以相同规范化方式还原 `M` 并验证。

***

## 3. License 文件格式（契约 A）

**生产方**：MC-OPS（REQ-MC-OPS-05 / 07）。**消费方**：MC-LCS（REQ-MC-LCS-03）。

### 3.1 结构

```json
{
  "contract_version": "v1",
  "license_id": "lic_7f3a9c2e",
  "customer_id": "cust_0001",
  "customer_name": "示例金融",
  "instance_id": "inst_abcd1234",
  "edition": "enterprise",
  "issued_at": "2026-06-09T12:00:00Z",
  "expires_at": "2027-06-09T12:00:00Z",
  "max_users": 50,
  "features": ["advanced_model", "batch_translation", "termbase_export", "custom_prompt"],
  "machine_fingerprint_hash": "9f86d081884c7d65",
  "lease_required": true,
  "lease_interval_hours": 168,
  "grace_period_hours": 336,
  "degradation_policy": {
    "mode": "online",
    "expiring_soon_days": 15,
    "grace_max_concurrency": 1,
    "grace_daily_translation_limit": 5,
    "restricted_on_grace_end": true
  },
  "signature_algorithm": "Ed25519",
  "key_id": "merqfin-ops-2026",
  "signature": "Base64URL(...)"
}
```

### 3.2 字段定义

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `contract_version` | string | 是 | 固定 `"v1"` |
| `license_id` | string | 是 | License 唯一标识 |
| `customer_id` | string | 是 | 客户标识 |
| `customer_name` | string | 是 | 客户名称（展示用） |
| `instance_id` | string | 是 | 部署实例标识 |
| `edition` | enum | 是 | `trial` / `standard` / `enterprise` |
| `issued_at` | datetime | 是 | 签发时间 UTC |
| `expires_at` | datetime | 是 | 到期时间 UTC（离线 License 必须有限期） |
| `max_users` | int | 是 | 最大启用用户数 |
| `features` | string[] | 是 | 授权功能清单，取值见 §3.3 |
| `machine_fingerprint_hash` | string | 是 | 绑定机器指纹摘要（与机器码一致） |
| `lease_required` | bool | 是 | 是否要求在线续租；在线 License 为 `true`，离线 License 为 `false`（见 §3.4 在线/离线分流） |
| `lease_interval_hours` | int | 否 | 续租周期（`lease_required=true` 时有意义）；默认 `168`（7 天） |
| `grace_period_hours` | int | 否 | 续租失败/到期后的宽限期时长；默认 `336`（14 天）；缺省由 LCS 默认策略决定 |
| `degradation_policy` | object | 否 | 渐进降级策略，OPS 签发时按客户写入；缺省由 LCS 默认策略决定。结构见 §3.4 |
| `signature_algorithm` | string | 是 | 固定 `"Ed25519"` |
| `key_id` | string | 是 | 签名公钥标识 |
| `signature` | string | 是 | §2.3 规范签名 |

### 3.3 功能清单取值（feature flags）

与现有 `backend/system/system_service.py` 的 `_DEFAULT_FEATURES` 对齐，`contract/v1` 登记如下取值，新增功能须在本契约登记：

| feature 值 | 含义 |
|-----------|------|
| `advanced_model` | 高级模型 |
| `batch_translation` | 批量翻译 |
| `termbase_export` | 术语库导出 |
| `custom_prompt` | 自定义 Prompt |

> 注：原兼容实现 License 字段为 `license_version` / `valid_until` / `bound_device` / `feature_flags[{feature_name,enabled,description}]`。`contract/v1` 不再使用该结构；迁移映射见 §9。

### 3.4 渐进降级策略（`degradation_policy`）与在线/离线分流

授权失效不是"一刀切关停"，而是**分档渐进降级**：临近 → 宽限降级 → 受限关核心。所有阈值由 OPS 签发时写入 License，可按客户覆盖；客户端只执行，不自行决定策略。

#### 3.4.1 字段结构

| 字段 | 类型 | 默认 | 说明 |
|------|------|------|------|
| `mode` | enum | — | `online` / `offline`，决定走在线租约控制还是离线有效期控制（见 §3.4.4） |
| `expiring_soon_days` | int | `15` | 距到期/距下次必须续租成功 ≤ 此天数时进入 `expiring_soon`，仅提醒不限制 |
| `grace_max_concurrency` | int | `1` | 宽限降级期允许的最大并发翻译任务数；`1` 即强制串行 |
| `grace_daily_translation_limit` | int | `5` | 宽限降级期每自然日（UTC）允许发起的翻译篇数上限 |
| `restricted_on_grace_end` | bool | `true` | 宽限期满后是否进入受限模式（关闭翻译核心能力）。本产品恒为 `true`，不做整机硬锁 |

> 设计取舍：本产品**不提供 `locked`（整机锁死）状态**。即使进入 `restricted`，查看历史、导出数据、导入新 License、导出机器码始终保留——避免客户"数据都取不出来"。这与来源文档 §1.4 "不直接让系统不可用" 一致。

#### 3.4.2 四档降级模型

以"7 天续租 + 14 天宽限"默认策略为例：

| 档位 | 在线触发条件 | 离线触发条件 | 限制 |
|------|------------|------------|------|
| 正常 `valid` | 租约有效 | 未到期 | 无限制 |
| 临近 `expiring_soon` | 距续租截止/到期 ≤ `expiring_soon_days` | 距 `expires_at` ≤ `expiring_soon_days` | 仅提醒，功能不变 |
| 宽限降级 `lease_grace` | 续租失败，在 `grace_period_hours` 内 | 已过 `expires_at`，在 `grace_period_hours` 内 | **并发 ≤ `grace_max_concurrency`（默认串行）+ 每日 ≤ `grace_daily_translation_limit` 篇（默认 5）** |
| 受限 `restricted` | 宽限期满 / 被吊销 / 时间回拨 | 宽限期满 / 时间回拨 | **关闭翻译核心能力**（禁止新建任务、禁止执行中任务继续）；保留查看/导出/导入 License |

#### 3.4.3 受限模式下"翻译核心能力"的界定

进入 `restricted` 后（对应用户决策"禁止新建+禁止执行中任务继续"）：

- 禁止：新建翻译任务、已排队/执行中任务继续推进（任务被挂起，不再消耗模型调用）。
- 保留：查看历史任务与产物、导出数据、导入新 License、导出机器码、查看授权状态。

#### 3.4.4 在线 / 离线两条控制线

| 维度 | 在线模式 `mode=online` | 离线模式 `mode=offline` |
|------|----------------------|----------------------|
| `lease_required` | `true` | `false` |
| 时间基准 | 续租响应的 `server_time`（可信服务器时间） | License `issued_at` + 本地单调时钟（无服务器时间源） |
| 进入宽限的触发 | 续租失败（网络不可达/服务端错误）且超过 `lease_interval_hours` | 系统时间越过 `expires_at` |
| 进入受限的触发 | 宽限期满 / 续租返回 `revoked` / 时间回拨 | 宽限期满 / 时间回拨 |
| 续期方式 | 在线续租延租约；`expires_at` 到期仍需 OPS 重新签发（续租 ≠ 续期，见下） | 仅离线重新签发新 License 导入 |

> **续租 ≠ 续期**：在线续租（`/licenses/leases`）只延长租约心跳有效期，用于吊销感知与防快照回滚；它**不延长 License 的 `expires_at`**。`expires_at` 到期后无论是否在线，都必须由 OPS 重新签发新 License。

***

## 4. 机器码文件格式（契约 B）

**生产方**：MC-LCS（REQ-MC-LCS-02）。**消费方**：MC-OPS（REQ-MC-OPS-07）。

### 4.1 结构

```json
{
  "contract_version": "v1",
  "instance_id": "inst_abcd1234",
  "machine_fingerprint_hash": "9f86d081884c7d65",
  "fingerprint_factors": ["cpu", "mac", "board", "os"],
  "platform": "windows",
  "generated_at": "2026-06-09T12:00:00Z",
  "app_version": "v2.0.1"
}
```

### 4.2 字段定义

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `contract_version` | string | 是 | 固定 `"v1"` |
| `instance_id` | string | 是 | 本地生成或厂商预分配的实例标识 |
| `machine_fingerprint_hash` | string | 是 | 机器指纹摘要，与 License `machine_fingerprint_hash` 比对 |
| `fingerprint_factors` | string[] | 是 | 参与指纹计算的因子类型（仅类型名，**不含原始硬件明文**） |
| `platform` | enum | 是 | `windows` / `linux` |
| `generated_at` | datetime | 是 | 生成时间 UTC |
| `app_version` | string | 否 | 导出时主应用版本 |

### 4.3 隐私约束

- 机器码文件**只携带摘要与因子类型名**，不得包含 MAC、序列号、磁盘 ID 等原始硬件明文（对应 REQ-MC-OPS-01 / REQ-MC-LCS-02 质量要求）。
- 指纹容忍策略（单因子变化不立即失效）是 LCS 内部实现，不在文件中暴露具体阈值。

***

## 5. OPS API 契约（接口①）

**方向**：MC-LCS → MC-OPS（HTTPS）。客户管理员不直接登录 OPS。

### 5.1 认证（REQ-MC-OPS-02）

- 所有请求携带 `Authorization: Bearer <token>` 或等效凭据；激活类请求另带授权码。
- 凭据类型：授权码（activation_code）、实例标识 + License 租约、下载令牌（download token）。
- 凭据、令牌、授权码**不得明文记入日志**。

### 5.2 接口清单

| 方法 | 路径 | 用途 | 关联需求 |
|------|------|------|---------|
| POST | `/api/contract/v1/licenses/activations` | 在线激活 | OPS-06 / LCS-03 |
| POST | `/api/contract/v1/licenses/leases` | 在线续租 | OPS-06 / LCS-03 |
| POST | `/api/contract/v1/updates/check` | 检查更新 | OPS-09 / LCS-05 |
| POST | `/api/contract/v1/updates/download-grant` | 获取下载授权 | OPS-09 / LCS-05 |
| GET | `/api/contract/v1/health` | 服务健康 | OPS-04 |

### 5.3 在线激活 `POST /licenses/activations`

请求：
```json
{
  "contract_version": "v1",
  "activation_code": "XXXX-XXXX-XXXX",
  "instance_id": "inst_abcd1234",
  "machine_fingerprint_hash": "9f86d081884c7d65",
  "platform": "windows",
  "app_version": "v2.0.1"
}
```
响应 `200`：
```json
{
  "contract_version": "v1",
  "status": "activated",
  "license": { "...见 §3 License 文件..." },
  "lease": {
    "lease_id": "lease_001",
    "expires_at": "2026-06-16T12:00:00Z",
    "server_time": "2026-06-09T12:00:00Z"
  }
}
```
错误：授权码无效 `LIC-1001`；实例停用/吊销 `LIC-1003`；指纹不匹配 `LIC-1002`（见 §8）。

### 5.4 在线续租 `POST /licenses/leases`

请求携带 `instance_id`、`license_id`、`machine_fingerprint_hash`、当前 `lease_id`。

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
  }
}
```
`status` 取值：`active` / `revoked` / `expired`。被吊销时返回 `revoked`，LCS 据此进入受限模式。`server_time` 用于 LCS 更新"最后可信服务器时间"（REQ-MC-LCS-04）。

### 5.5 检查更新 `POST /updates/check`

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
无更新时 `update_available=false`；未授权/过期时返回 `update_available=false` 且带 `reason`（见 §8）。

### 5.6 下载授权 `POST /updates/download-grant`

请求携带 `instance_id`、目标 `version`、`license_status_digest`。响应返回限时下载地址或下载令牌：
```json
{
  "contract_version": "v1",
  "download_url": "https://.../pkg.tar.gz?token=...",
  "token_expires_at": "2026-06-09T13:00:00Z"
}
```
未授权返回 `403` + `UPG-2003`。

***

## 6. 本地 API 契约（接口②）

**方向**：MC-APP → MC-LCS。**仅监听 `127.0.0.1`**（REQ-MC-APP-05 / 非功能"本地接口限制"）。

### 6.1 接口清单

| 方法 | 路径 | 用途 | 关联需求 |
|------|------|------|---------|
| GET | `/local/v1/health` | 本地运维服务健康检查 | LCS-01 / APP-05 |
| GET | `/local/v1/license/status` | 查询授权状态（受限模式判定来源） | LCS-03 / APP-01/03 |
| POST | `/local/v1/license/activate` | 在线激活（转发 OPS） | LCS-03 / APP-01 |
| POST | `/local/v1/license/import` | 离线导入 License 文件 | LCS-03 / APP-01 |
| GET | `/local/v1/license/machine-code` | 导出机器码文件 | LCS-02 / APP-01 |
| POST | `/local/v1/update/check` | 检查更新（转发 OPS） | LCS-05 / APP-02 |
| POST | `/local/v1/update/upload` | 上传离线升级包 | LCS-05 / APP-02 |
| POST | `/local/v1/update/tasks` | 创建并执行升级任务 | LCS-05 / APP-02 |
| GET | `/local/v1/update/tasks/{task_id}` | 查询升级任务进度 | LCS-05 / APP-02 |
| GET | `/local/v1/update/history` | 升级历史 | LCS-05 / APP-04 |
| GET | `/local/v1/diagnostics` | 导出诊断包 | LCS-05 / APP-04 |

### 6.2 授权状态 `GET /local/v1/license/status`（核心）

这是主应用受限模式判定的**唯一来源**（REQ-MC-APP-03 拦截设计原则）。

响应 `200`：
```json
{
  "contract_version": "v1",
  "state": "valid",
  "edition": "enterprise",
  "customer_name": "示例金融",
  "expires_at": "2027-06-09T12:00:00Z",
  "days_remaining": 365,
  "max_users": 50,
  "current_active_users": 12,
  "features": ["advanced_model", "batch_translation", "termbase_export", "custom_prompt"],
  "lease": { "required": true, "state": "active", "last_renewed_at": "2026-06-09T12:00:00Z" },
  "degradation": {
    "tier": "normal",
    "max_concurrency": null,
    "daily_translation_limit": null,
    "daily_translation_used": 0,
    "grace_ends_at": null
  },
  "reason": null,
  "suggested_action": null
}
```

`state` 枚举（主应用据此控制入口）：

| state | 含义 | 主应用行为 |
|-------|------|-----------|
| `valid` | 授权有效 | 正常 |
| `expiring_soon` | 临近到期（默认 ≤`expiring_soon_days` 天） | 正常 + 提醒 |
| `lease_grace` | 续租失败/已过期，在宽限期内 | **宽限降级**：串行 + 每日限篇（见 §6.3 与 §3.4） |
| `restricted` | 宽限期满/吊销/时间回拨/已过期且无宽限 | 受限模式：关闭翻译核心能力 |
| `device_mismatch` | 机器指纹不匹配 | 受限模式 |
| `time_tampered` | 检测到时间回拨 | 受限模式 |
| `no_license` | 无 License | 受限模式 |
| `service_unavailable` | 本地运维服务不可用（由 APP 侧探测得出） | 保守受限策略 |

> 原 `expired` 状态合并入 `lease_grace`（仍在宽限）或 `restricted`（宽限已满），不再单独下发；这样主应用只需按 `lease_grace` / `restricted` 两档施加限制。

`degradation` 对象（`state=lease_grace` 时主应用据此施加运行时限制；其余状态各字段为 `null`/`0`）：

| 字段 | 类型 | 说明 |
|------|------|------|
| `tier` | enum | `normal` / `grace` / `restricted`，与 §3.4.2 档位对应 |
| `max_concurrency` | int\|null | 宽限降级期最大并发（来自 `degradation_policy.grace_max_concurrency`，默认 1） |
| `daily_translation_limit` | int\|null | 宽限降级期每日翻译篇数上限（默认 5） |
| `daily_translation_used` | int | 当日（UTC）已发起篇数，由 LCS 计数 |
| `grace_ends_at` | datetime\|null | 宽限期截止时间，到点后转入 `restricted` |

### 6.3 分档拦截语义（与 REQ-MC-APP-03 对齐）

授权降级是**渐进式三档**（对应 §3.4.2 与 §6.2 `degradation.tier`），不是"可用/整机锁死"二选一。主应用按 `state` + `degradation` 施加对应档位的限制：

**档位 × 操作矩阵**：

| 操作 | `valid` / `expiring_soon`（正常档） | `lease_grace`（宽限降级档） | `restricted`（受限档） |
|------|------|------|------|
| 新建翻译任务 | ✅ 允许 | ⚠️ 允许，但**当日累计 ≤ `daily_translation_limit`（默认 5 篇）**，超出禁止 | ❌ 禁止 |
| 翻译任务并发 | ✅ 不限（按系统配置） | ⚠️ **强制串行 `max_concurrency=1`**，超出排队 | ❌ 不适用（已禁止新建） |
| 执行中任务继续 | ✅ 允许 | ✅ 允许跑完 | ❌ 不再继续（停止/不调度后续阶段） |
| 新增启用用户 | ✅ 允许（≤ `max_users`） | ❌ 禁止新增 | ❌ 禁止新增 |
| 调用未授权 feature | ❌ 禁止 | ❌ 禁止 | ❌ 禁止 |
| 查看历史任务 | ✅ | ✅ | ✅ 始终允许 |
| 导出数据 / 下载产物 | ✅ | ✅ | ✅ 始终允许 |
| 导入新 License / 导出机器码 | ✅ | ✅ | ✅ 始终允许 |
| 知识库 / 术语库读取 | ✅ | ✅ | ✅ 始终允许 |

**关键约束**：

- **读/可达性操作在任何档位都不拦截**：查看历史、导出数据、导入新 License、知识库/术语库读取始终允许。产品不做"整机硬锁"，过期客户永远能拿回自己的数据并自助续期。
- **宽限降级档（`lease_grace`）的两项限制**来自 License `degradation_policy`：每日翻译篇数上限（`grace_daily_translation_limit`，默认 5）与强制串行（`grace_max_concurrency`，默认 1）。每日计数按 UTC 日切，由 LCS 维护并通过 `degradation.daily_translation_used` 下发。
- **受限档（`restricted`）关闭翻译核心能力**：禁止新建任务，且执行中的任务不再继续推进（不调度后续阶段、不占用模型额度）。
- 拦截点在主应用业务入口，**不在翻译服务内部**。翻译服务不感知 License。
- 离线 License（`degradation_policy.mode=offline`）同样适用本三档，只是触发源是 `expires_at` 硬过期而非续租失败（见 §3.4.3）。

### 6.4 机器码导出 `GET /local/v1/license/machine-code`

返回 §4 机器码文件（`application/json` 或可下载附件）。

### 6.5 升级任务进度 `GET /local/v1/update/tasks/{task_id}`

```json
{
  "contract_version": "v1",
  "task_id": "task_001",
  "status": "running",
  "phase": "migrating",
  "from_version": "v2.0.1",
  "to_version": "v2.1.0",
  "progress": 0.6,
  "migration_report_ref": null,
  "error_code": null,
  "error_message": null
}
```

`phase` 枚举：`verifying` → `backing_up` → `stopping` → `installing` → `migrating` → `validating` → `starting` → `health_check` → `done` / `rolling_back` / `rolled_back` / `failed`。

***

## 7. 升级包 manifest 格式（契约 C）

**生产方**：MC-OPS（REQ-MC-OPS-08）。**消费方**：MC-LCS（REQ-MC-LCS-05/06）。

### 7.1 结构

```json
{
  "contract_version": "v1",
  "package_id": "pkg_2_1_0",
  "version": "v2.1.0",
  "released_at": "2026-06-09T00:00:00Z",
  "channel": "stable",
  "platform": "linux",
  "file_name": "merqfin-v2.1.0.tar.gz",
  "size": 524288000,
  "checksum_sha256": "abcd...",
  "min_upgradable_version": "v2.0.0",
  "max_upgradable_version": "v2.0.9",
  "requires_feature": null,
  "db_migration": {
    "migrates": true,
    "from_schema": "20260501",
    "to_schema": "20260601",
    "reversible": false,
    "requires_downtime": true,
    "notes": "新增术语学习表"
  },
  "signature_algorithm": "Ed25519",
  "key_id": "merqfin-ops-2026",
  "signature": "Base64URL(...)"
}
```

### 7.2 关键字段

| 字段 | 类型 | 说明 |
|------|------|------|
| `checksum_sha256` | string | 升级包文件 SHA-256，LCS 下载后必校验 |
| `min/max_upgradable_version` | string | 版本兼容范围，超出则 LCS 拒绝（错误 `UPG-2002`） |
| `requires_feature` | string\|null | 需要的授权功能；不满足则拒绝 |
| `db_migration.reversible` | bool | `false` 表示不可逆，LCS 必须阻止自动升级、转人工确认（REQ-MC-LCS-06） |
| `db_migration.requires_downtime` | bool | 是否需要停机 |
| `signature` | string | 对 manifest 的 §2.3 规范签名 |

### 7.3 校验顺序（LCS 强制）

1. 验 manifest 签名（`signature` + `key_id` 公钥）→ 失败 `UPG-2001`。
2. 校验升级包 `checksum_sha256` → 失败 `UPG-2001`。
3. 校验版本兼容范围 → 失败 `UPG-2002`。
4. 校验 `requires_feature` 与当前授权 → 失败 `UPG-2003`。
5. 若 `db_migration.reversible=false` → 阻断自动升级，要求人工确认。
6. 校验备份空间 → 不足 `UPG-2004`。

***

## 8. 错误码契约

跨边界统一错误码，响应体格式：
```json
{ "contract_version": "v1", "error_code": "LIC-1002", "message": "设备机器码不匹配", "suggested_action": "请联系厂商重新签发" }
```

| 错误码 | 含义 | 触发侧 |
|--------|------|--------|
| `LIC-1001` | 授权码无效 | OPS |
| `LIC-1002` | 机器指纹不匹配 | OPS / LCS |
| `LIC-1003` | 实例停用或 License 吊销 | OPS |
| `LIC-1004` | License 验签失败 | LCS |
| `LIC-1005` | License 已过期 | LCS |
| `LIC-1006` | 时间回拨异常 | LCS |
| `LIC-1007` | License 文件格式错误 | LCS |
| `UPG-2001` | 升级包/ manifest 验签或 checksum 失败 | LCS |
| `UPG-2002` | 版本不兼容 | LCS |
| `UPG-2003` | 未授权升级/无下载授权 | OPS / LCS |
| `UPG-2004` | 备份空间不足 | LCS |
| `UPG-2005` | 数据迁移失败（已回滚） | LCS |
| `UPG-2006` | 不可逆迁移需人工实施 | LCS |
| `SVC-3001` | 本地运维服务不可用 | APP 探测 |
| `SVC-3002` | OPS 服务不可用 | LCS |

> 错误码与现有兼容实现的 `SYS-0001/0002`、`LIC-0001/0002/0003` 不冲突；迁移映射见 §9。

***

## 9. 与现有兼容实现的映射

当前 `backend/system/system_service.py` 为兼容/占位实现，迁移到 `contract/v1` 的映射：

| 现有 | contract/v1 | 处理 |
|------|------------|------|
| HMAC-SHA256（`TRANSLATE_SIGNING_KEY`） | Ed25519 非对称 | 替换，dev 可降级 |
| License 字段 `license_version` | `contract_version` + `edition` | 重构 |
| `valid_until` | `expires_at` | 重命名 |
| `bound_device` | `machine_fingerprint_hash` | 重命名 |
| `feature_flags[{feature_name,enabled,description}]` | `features: string[]` | 扁平化（仅保留启用项） |
| `_get_device_fingerprint`（仅 Linux） | §4 机器码 + 跨平台因子 | 增强 |
| 错误 `LIC-0001/0002/0003` | `LIC-1007/1002/1005` | 映射 |
| 错误 `SYS-0001/0002` | `UPG-2001/2005` | 映射 |
| `/api/v1/system/license*`、`/upgrade*` | 主应用转调本地 API（§6） | 改写 |

***

## 10. 契约版本化与兼容性

### 10.1 版本规则

- 契约版本号 `contract/vN`，体现在路径前缀 `/api/contract/v1/`、`/local/v1/` 和各 JSON 的 `contract_version`。
- **向后兼容变更**（加可选字段、加枚举值且消费方有默认处理）：不升大版本，登记到变更历史。
- **破坏性变更**（删字段、改类型、改语义、改签名算法）：升 `contract/v2`，两个仓库协商窗口期并行支持。

### 10.2 双仓协作规则（对应来源文档 1.6 边界原则）

- OPS 仓库可独立演进，但**不得破坏已发布客户端可识别的接口与文件格式**。
- 客户侧仓库可独立演进，但**不得内置私钥或签发逻辑**。
- 任一侧要改跨边界字段，先改本契约文档并升版本，再各自实现；禁止靠临时字段或口头约定对接。

### 10.3 兼容性测试基线

| 测试项 | 期望 |
|--------|------|
| 旧客户端 + 新 OPS（兼容变更内） | 正常激活、续租、检查更新 |
| License 任意字段篡改 | LCS 验签失败 `LIC-1004` |
| manifest/包篡改 | LCS 拒绝 `UPG-2001` |
| 跨大版本（超兼容范围） | 拒绝 `UPG-2002` |
| 不可逆迁移 | 阻断自动升级 `UPG-2006` |

***

## 11. 附录

### 11.1 契约清单速查

| 契约 | 格式/接口 | 章节 | 生产→消费 |
|------|----------|------|-----------|
| A | License 文件 | §3 | OPS→LCS |
| B | 机器码文件 | §4 | LCS→OPS |
| C | 升级包 manifest | §7 | OPS→LCS |
| ① | OPS API | §5 | LCS→OPS |
| ② | 本地 API | §6 | APP→LCS |
| — | 错误码 | §8 | 双向 |
| — | 签名/密钥 | §2 | 双向 |

### 11.2 变更历史

| 版本 | 日期 | 变更内容 | 变更人 |
|------|------|----------|--------|
| v1.0 | 2026-06-09 | 初版，定义 License/机器码/manifest 文件格式、OPS API、本地 API、错误码、签名与版本化规则；从《MerqFin_License与升级工程控制需求文档_v1.0》拆分对接契约 | Claude |
