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

### 2.4 对客凭据与鉴权（接口①，REQ-MC-OPS-02 / REQ-MC-LCS-03）

> 本节是 §5 OPS API 的鉴权基准。激活之外的所有对客请求**必须**携带激活时下发的实例凭据 `instance_token`，OPS 据此识别 LCS 身份。LCS↔OPS 之间除激活外不再依赖任何"知道 instance_id 就能调用"的隐式信任。

#### 2.4.1 凭据类型总览

| 凭据 | 签发时机 | 持有方 | OPS 存储形态 | 用途 |
|------|---------|--------|------------|------|
| `activation_code` | 厂商预先生成 | 客户管理员（线下交付） | 仅存 SHA-256 哈希 | **仅激活一次**，换取 `instance_token` |
| `instance_token` | 激活成功时随响应一次性下发 | LCS 安全保存 | 仅存 SHA-256 哈希 | 续租、检查更新、下载授权的长期 Bearer 凭据 |
| `download_token` | 下载授权时下发 | LCS（短时） | 仅存 SHA-256 哈希 | 一次性、限时、绑定 `instance_id` 的包下载 |

- 三类凭据 OPS **只存哈希**（SHA-256，十六进制小写），明文不落库、不入日志、不在管理面回显（管理面只显示后 4 位掩码）。
- `instance_token` 是不透明随机串（≥ 32 字节，Base64URL 编码），由 OPS 用 CSPRNG 生成；LCS 不解析其内容。

#### 2.4.2 鉴权矩阵（哪个接口需要什么）

| 接口 | 必须凭据 | OPS 校验内容 | 失败错误码 |
|------|---------|------------|-----------|
| `POST /licenses/activations` | `activation_code`（请求体）+ HTTPS | 授权码哈希命中且 `unused` + 实例/客户 `active` + 指纹匹配 | `LIC-1001`/`LIC-1002`/`LIC-1003` |
| `POST /licenses/leases` | `Authorization: Bearer <instance_token>` | token 哈希命中且 `active` + 绑定的 `instance_id`/`license_id` 一致 + 实例未停用 | `LIC-1008`（凭据无效）/`LIC-1003` |
| `POST /updates/check` | `Authorization: Bearer <instance_token>` | 同上 | `LIC-1008`/`LIC-1003` |
| `POST /updates/download-grant` | `Authorization: Bearer <instance_token>` | 同上 + 升级授权校验 | `LIC-1008`/`UPG-2003` |
| `GET /updates/download` | `download_token`（query） | 一次性令牌哈希命中、未过期、未使用、`instance_id` 绑定一致 | `UPG-2003` |
| `GET /health` | 无 | — | — |

> `Bearer` 凭据即 `instance_token`。OPS 对它的校验等价于"这台已激活实例本人在调用"，是续租/查更新/下载授权的统一身份基准。

#### 2.4.3 instance_token 生命周期：吊销 / 轮换 / 重置

| 场景 | 行为 |
|------|------|
| **轮换** | 每次续租响应可选下发 `next_instance_token`（轮换）。下发后旧 token 进入 `grace`（默认 1 个续租周期内仍可用，防 LCS 落库前崩溃），之后失效。LCS 收到即替换持久化。 |
| **吊销** | 厂商在 OPS 吊销实例/License 时，该实例所有 `instance_token` 立即置 `revoked`；下次带旧 token 的请求返回 `LIC-1003`（续租）或 `LIC-1008`（其余）。 |
| **丢失/重置** | LCS 本地凭据损坏或丢失时，凭 `activation_code` **重新激活**换取新 token（旧 token 作废）。授权码若已用尽，由厂商在 OPS 重置实例的激活配额（管理面操作，写审计）。 |

- token 校验失败统一返回 `LIC-1008`（凭据无效或已失效），不区分"过期/吊销/不存在"以免泄露状态；吊销场景在续租路径仍返回 `LIC-1003` 让 LCS 进受限。
- 轮换与重置均写 OPS 审计（`license.token_rotate` / `license.token_reset`）。

#### 2.4.4 客户侧凭据落盘保护（LCS 侧，REQ-MC-LCS-03）

> OPS 只存哈希解决的是"服务端被脱库不泄露明文"；但 `instance_token` 的明文必须由 LCS 长期持有以发起 Bearer 请求。若它在客户机上明文落盘，拷走即可冒用——本节定死 LCS 侧的最低保护基线，否则两仓会各写一套（一边裸存 JSON、一边加密），联调时无法互认。

| 项目 | 约定 |
|------|------|
| 保护对象 | LCS 本地持久化的 `instance_token` 明文，及离线导入的 License 文件副本中的等价敏感字段 |
| 最低基线 | **必须经操作系统级密钥库保护**，不得明文落盘：Windows 用 DPAPI（`CryptProtectData`，机器或当前服务账户作用域）；Linux 用 root 属主、`0600` 权限文件 + 服务专用密钥封装（如 `libsecret`/keyring 可用时优先，不可用时落 `0600` 加密文件，密钥不与密文同目录） |
| 作用域 | 凭据加密绑定本机（DPAPI 机器作用域 / Linux 主机密钥），随机器码迁移即失效，与指纹换机策略一致 |
| 不落盘项 | `instance_token` / `download_token` / `activation_code` 明文**不得写入日志、诊断包、崩溃转储**；诊断包导出（§6 `/local/v1/diagnostics`）须对其脱敏（仅留后 4 位掩码） |
| 损坏处理 | 本地密钥库不可用或密文损坏时，按"凭据丢失"走 §2.4.3 重新激活换发，不得回退到明文存储 |

- 本节是 LCS 内部实现约束，不新增跨边界字段，不改变 §5 任何请求/响应结构；OPS 侧无需感知，但它是 `instance_token` 鉴权模型"最后一公里"的闭环条件。
- 验收基线：在客户机上以普通用户身份读取 LCS 数据目录，无法得到任何可直接用于 Bearer 调用的明文凭据。

### 2.5 防重放与幂等（接口①）

跨网络的对客写操作必须可抵御重放与并发竞态。

#### 2.5.1 请求新鲜度

- 激活、续租、下载授权请求体携带 `nonce`（客户端生成的随机串，≥ 16 字节 Base64URL）与 `request_time`（RFC 3339 UTC）。
- OPS 校验 `request_time` 与服务器时间偏差在 **±300 秒** 内，否则拒绝（`SVC-3003` 请求时间偏移过大）。
- OPS 在新鲜度窗口内记忆 `(instance_id, nonce)`，重复出现即判定重放并拒绝（`SVC-3004` 重放请求）。窗口外的 nonce 可遗忘。

#### 2.5.2 关键操作的幂等与并发

| 操作 | 规则 |
|------|------|
| 激活码消费 | OPS 必须以**原子 CAS** 消费：`UPDATE activation_codes SET status='used' WHERE code_hash=? AND status='unused'`，受影响行数为 0 即视为已用（`LIC-1001`）。杜绝两个并发请求同时激活同一码。 |
| 续租 | 以 `(license_id, lease_version)` 唯一约束保证递增唯一；并发续租只有一个成功落最新 `lease_version`，其余重试读取当前租约即可。续租天然幂等于"取得不早于自己已知版本的有效租约"。 |
| 下载令牌 | 一次性：下载端点消费 token 时 CAS 置 `used=true`；重复使用直接 `UPG-2003`。 |

> 续租 `server_time` 必须**单调不回退**：OPS 保证同一实例后发的续租响应 `server_time` ≥ 前一次；LCS 侧若收到比已知可信时间更早的 `server_time`，按异常处理（疑似重放/回拨）。

### 2.6 机器指纹算法规范（契约 B 的计算基准，REQ-MC-LCS-02）

机器码文件（§4）只承载摘要与因子类型，但**摘要的计算方式必须由本契约定死**，否则 OPS 与 LCS 会各自实现一套，导致同机重算指纹不一致、容忍策略无法落地。

#### 2.6.1 算法版本与字段

机器码文件新增 `fingerprint_schema_version` 字段（见 §4.2），当前固定 `"1"`。算法版本独立于 `contract_version` 演进：指纹采集/规范化规则变化时只升 `fingerprint_schema_version`，不必升契约大版本。

| 项目 | 规范 |
|------|------|
| 摘要算法 | SHA-256，输出 **完整 64 位十六进制小写**（不再截断到 16 位） |
| 因子类型 | `cpu` / `mac` / `board` / `os`（详见 §2.6.2），`fingerprint_factors` 按此固定顺序列出实际参与的类型 |
| 规范化 | 每个因子值先按 §2.6.3 规范化为字符串；缺失因子用空串占位但仍保留其在序列中的位置 |
| 合成摘要 | `machine_fingerprint_hash = SHA-256( schema_version + "\n" + join(规范化因子值, "\n") )` |
| 分因子摘要 | `factor_hashes = { 因子类型: SHA-256(规范化因子值)[前 16 位] }`，用于容忍判断（见 §4.2、§2.6.4） |

#### 2.6.2 平台因子与采集优先级

| 因子 | Windows 采集源（优先级降序） | Linux 采集源（优先级降序） |
|------|------------------------------|----------------------------|
| `cpu` | `wmic cpu ProcessorId` → 注册表 `HARDWARE\DESCRIPTION\System\CentralProcessor\0` | `/proc/cpuinfo` Serial → CPU model+flags 摘要 |
| `mac` | 首个非虚拟、非回环物理网卡 MAC（排除 Hyper-V/VMware/Loopback 虚拟网卡） | `/sys/class/net/*/address` 首个非 `lo` 非虚拟网卡 |
| `board` | `wmic baseboard SerialNumber` / `csproduct UUID` | `/sys/class/dmi/id/product_uuid` 或 `board_serial` |
| `os` | `MachineGuid`（`HKLM\SOFTWARE\Microsoft\Cryptography`） | `/etc/machine-id` |

- **缺失因子处理**：某因子全部采集源失败 → 该因子规范化值取空串，并从 `fingerprint_factors` 中省略该类型（但合成摘要仍保留其占位换行，保证同机稳定）。
- 至少需成功采集 **2 个** 因子，否则导出机器码失败并提示（避免仅凭 hostname 这类弱因子绑定）。

#### 2.6.3 因子值规范化

- 去首尾空白，转小写；MAC 统一为 `aa:bb:cc:dd:ee:ff` 冒号分隔小写格式。
- 全零/全 F/已知占位值（如 `00000000-0000-0000-0000-000000000000`、`ffffffffffff`）视为无效，按缺失处理。
- 规范化只在 LCS 侧进行；OPS 收到的是已计算好的摘要，不重新采集。

#### 2.6.4 容忍策略（LCS 侧，阈值不进文件）

- LCS 本地持久化激活时的 `factor_hashes`。每次校验重算当前 `factor_hashes` 并与基线逐因子比对。
- 默认容忍 **1 个** 因子变化（如换网卡）：变化因子数 ≤ 1 → 通过并告警；≥ 2 → 判定 `device_mismatch` 进受限。容忍阈值是 LCS 内部实现，不在机器码/License 文件暴露。
- `factor_hashes` 是离线激活闭环的一部分：随机器码上送 OPS（§4），OPS 将其连同 `machine_fingerprint_hash` 一并绑定签入 License，供后续换机核验。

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
  "machine_fingerprint_hash": "<SHA-256 64位十六进制，见 §2.6>",
  "fingerprint_schema_version": "1",
  "factor_hashes": { "cpu": "...", "mac": "...", "board": "...", "os": "..." },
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
| `machine_fingerprint_hash` | string | 是 | 绑定机器指纹合成摘要（SHA-256 64 位十六进制，算法见 §2.6） |
| `fingerprint_schema_version` | string | 是 | 指纹算法版本，当前 `"1"`（见 §2.6.1） |
| `factor_hashes` | object | 否 | 各因子分摘要（来自机器码 §4），供 LCS 换机/容忍核验；离线签发时由 OPS 原样签入 |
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
  "fingerprint_schema_version": "1",
  "instance_id": "inst_abcd1234",
  "machine_fingerprint_hash": "9f86d081884c7d6564a1c0c3f9e7b2a5d8c4f6e1b0a3978c2d5e8f1b4a7c0d3e6",
  "fingerprint_factors": ["cpu", "mac", "board", "os"],
  "factor_hashes": {
    "cpu": "9f86d081884c7d65",
    "mac": "3b8c4f6e1b0a3978",
    "board": "2d5e8f1b4a7c0d3e",
    "os": "a1c0c3f9e7b2a5d8"
  },
  "platform": "windows",
  "generated_at": "2026-06-09T12:00:00Z",
  "app_version": "v2.0.1"
}
```

### 4.2 字段定义

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `contract_version` | string | 是 | 固定 `"v1"` |
| `fingerprint_schema_version` | string | 是 | 指纹算法版本，当前 `"1"`（计算规范见 §2.6）；独立于 `contract_version` 演进 |
| `instance_id` | string | 是 | 本地生成或厂商预分配的实例标识 |
| `machine_fingerprint_hash` | string | 是 | 合成机器指纹摘要，SHA-256 完整 64 位十六进制小写（§2.6.1），与 License `machine_fingerprint_hash` 比对 |
| `fingerprint_factors` | string[] | 是 | 实际参与计算的因子类型（仅类型名，按 `cpu/mac/board/os` 固定顺序，**不含原始硬件明文**） |
| `factor_hashes` | object | 是 | 各因子分量摘要 `{类型: SHA-256(规范化值)[前16位]}`，供 OPS 绑定与 LCS 换机容忍判断（§2.6.4） |
| `platform` | enum | 是 | `windows` / `linux` |
| `generated_at` | datetime | 是 | 生成时间 UTC |
| `app_version` | string | 否 | 导出时主应用版本 |

### 4.3 隐私约束

- 机器码文件**只携带摘要与因子类型名**，不得包含 MAC、序列号、磁盘 ID 等原始硬件明文（对应 REQ-MC-OPS-01 / REQ-MC-LCS-02 质量要求）。`factor_hashes` 也是摘要而非明文。
- 指纹容忍策略（单因子变化不立即失效，默认容忍 1 个因子）是 LCS 内部实现，阈值不在文件中暴露（§2.6.4）。
- OPS 解析机器码时若检测到 `factor_hashes` 中出现疑似原始明文（完整 MAC/序列号样式而非定长摘要），应拒绝并告警。

***

## 5. OPS API 契约（接口①）

**方向**：MC-LCS → MC-OPS（HTTPS）。客户管理员不直接登录 OPS。

### 5.1 认证（REQ-MC-OPS-02）

鉴权基准见 **§2.4 对客凭据与鉴权**、防重放见 **§2.5**。要点：

- **激活**用 `activation_code`（请求体）换取 `instance_token`；**激活之外的所有请求**必须携带 `Authorization: Bearer <instance_token>`。
- 写操作（激活、续租、下载授权）请求体携带 `nonce` + `request_time`（§2.5.1 新鲜度校验）。
- 凭据类型与鉴权矩阵见 §2.4.1 / §2.4.2；`instance_token` 的吊销/轮换/重置见 §2.4.3。
- 凭据、令牌、授权码、`instance_token`**不得明文记入日志**。

### 5.2 接口清单

| 方法 | 路径 | 用途 | 关联需求 |
|------|------|------|---------|
| POST | `/api/contract/v1/licenses/activations` | 在线激活 | OPS-06 / LCS-03 |
| POST | `/api/contract/v1/licenses/leases` | 在线续租 | OPS-06 / LCS-03 |
| POST | `/api/contract/v1/updates/check` | 检查更新 | OPS-09 / LCS-05 |
| POST | `/api/contract/v1/updates/download-grant` | 获取下载授权 | OPS-09 / LCS-05 |
| GET | `/api/contract/v1/health` | 服务健康 | OPS-04 |

### 5.3 在线激活 `POST /licenses/activations`

请求（无需 Bearer；`nonce`/`request_time` 见 §2.5.1）：
```json
{
  "contract_version": "v1",
  "activation_code": "XXXX-XXXX-XXXX",
  "instance_id": "inst_abcd1234",
  "machine_fingerprint_hash": "<SHA-256 64位十六进制，见 §2.6>",
  "fingerprint_schema_version": "1",
  "factor_hashes": { "cpu": "...", "mac": "...", "board": "...", "os": "..." },
  "platform": "windows",
  "app_version": "v2.0.1",
  "nonce": "Base64URL(>=16B)",
  "request_time": "2026-06-09T12:00:00Z"
}
```
响应 `200`（`instance_token` 仅此一次明文下发，LCS 必须安全持久化；OPS 只存哈希）：
```json
{
  "contract_version": "v1",
  "status": "activated",
  "license": { "...见 §3 License 文件..." },
  "instance_token": "Base64URL(>=32B)",
  "lease": {
    "lease_id": "lease_001",
    "expires_at": "2026-06-16T12:00:00Z",
    "server_time": "2026-06-09T12:00:00Z"
  }
}
```
错误：授权码无效/已用 `LIC-1001`（CAS 消费见 §2.5.2）；实例停用/吊销 `LIC-1003`；指纹不匹配 `LIC-1002`；请求时间偏移过大 `SVC-3003`；重放 `SVC-3004`（见 §8）。

### 5.4 在线续租 `POST /licenses/leases`

鉴权：`Authorization: Bearer <instance_token>`（§2.4.2）。请求携带 `instance_id`、`license_id`、`machine_fingerprint_hash`、当前 `lease_id`，以及 `nonce`/`request_time`（§2.5.1）。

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
`status` 取值：`active` / `revoked` / `expired`。被吊销时返回 `revoked`，LCS 据此进入受限模式。`server_time` 用于 LCS 更新"最后可信服务器时间"（REQ-MC-LCS-04），且必须单调不回退（§2.5.2）。

`next_instance_token`（可选，token 轮换，§2.4.3）：非 `null` 时 LCS 必须替换持久化的 `instance_token`，旧 token 在一个续租周期宽限后失效。

错误：凭据无效/失效 `LIC-1008`；实例停用/吊销 `LIC-1003`；指纹不匹配 `LIC-1002`；请求时间偏移过大 `SVC-3003`；重放 `SVC-3004`。

### 5.5 检查更新 `POST /updates/check`

鉴权：`Authorization: Bearer <instance_token>`（§2.4.2）。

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
无更新时 `update_available=false`；未授权/过期时返回 `update_available=false` 且带 `reason`（见 §8）。

- `release_sequence`：OPS 维护的全局单调递增发布序号（详见 §7 manifest 同名字段）。LCS 用它做防降级判断——拒绝序号 ≤ 当前已安装序号的包（见 §7.3）。

### 5.6 下载授权 `POST /updates/download-grant`

鉴权：`Authorization: Bearer <instance_token>`（§2.4.2）。请求携带 `instance_id`、目标 `version`、`license_status_digest`，以及 `nonce`/`request_time`（§2.5.1）。

响应返回限时、一次性、绑定 `instance_id` 的下载令牌（§2.4.1）：
```json
{
  "contract_version": "v1",
  "download_url": "https://.../pkg.tar.gz?token=...",
  "download_token": "Base64URL(>=32B)",
  "token_expires_at": "2026-06-09T13:00:00Z",
  "one_time": true
}
```
`download_token` 一次性、限时（默认 1 小时）、绑定签发时的 `instance_id`；下载端点消费后即失效（§2.5.2）。未授权返回 `403` + `UPG-2003`。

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

### 6.5 License 激活 / 导入 / 翻译计数上报（请求体）

#### 6.5.1 在线激活 `POST /local/v1/license/activate`

主应用只传授权码，机器指纹、`nonce`、`instance_token` 持久化等全部由 LCS 处理（APP 不接触 OPS）。
```json
// 请求
{ "contract_version": "v1", "activation_code": "XXXX-XXXX-XXXX" }
// 200：转 §6.2 status 结构（激活成功后即为最新授权状态）
```
错误透传 OPS 错误码（§8），并补 `SVC-3002`（OPS 不可达，提示改用离线导入）。

#### 6.5.2 离线导入 `POST /local/v1/license/import`

```json
// 请求：multipart 上传 .mflic，或 JSON 直传 License 文件内容
{ "contract_version": "v1", "license": { "...§3 License 文件..." } }
// 200：转 §6.2 status 结构
```
验签失败 `LIC-1004`；指纹不匹配 `LIC-1002`/`device_mismatch`；格式错误 `LIC-1007`；已过期按 §3.4 进 `lease_grace`/`restricted`。

#### 6.5.3 翻译计数上报 `POST /local/v1/usage/translation`（APP→LCS）

宽限降级档每日篇数计数由 LCS 维护以防绕过（§6.3）。主应用在**成功创建翻译任务时**调用本接口领取配额，LCS 原子自增当日计数并裁决放行。
```json
// 请求
{ "contract_version": "v1", "job_id": "job_abc", "requested_at": "2026-06-09T12:00:00Z" }
// 200 放行
{ "contract_version": "v1", "allowed": true, "daily_translation_used": 3, "daily_translation_limit": 5 }
// 200 超限（lease_grace 当日已达上限）
{ "contract_version": "v1", "allowed": false, "daily_translation_used": 5, "daily_translation_limit": 5,
  "reason": "daily_limit_reached", "grace_ends_at": "2026-06-20T12:00:00Z" }
```
- `restricted` 档直接 `allowed:false` + `reason:"restricted"`；`valid`/`expiring_soon` 恒 `allowed:true` 且不计限额。
- 计数键 `(instance, UTC 日)`，由 LCS 原子自增，同一 `job_id` 重复上报幂等（不重复计数）。
- 这是 `current_active_users`/`daily_translation_used` 的权威来源：用户数同样由 APP 在启用/停用用户时上报 `POST /local/v1/usage/active-users {count}`，LCS 仅缓存展示，`max_users` 上限判定由 APP 持有用户表执行、以 LCS 下发上限为准。

### 6.6 创建升级任务 `POST /local/v1/update/tasks`

```json
// 请求
{
  "contract_version": "v1",
  "source": "online",                  // online（先 download-grant 下载）/ offline（用已上传包）
  "target_version": "v2.1.0",
  "package_ref": null,                  // offline 时为 §6.7 upload 返回的 artifact_id
  "confirm_irreversible_migration": false, // db_migration.reversible=false 时必须显式 true 才放行
  "confirm_token": null                 // 二次确认令牌（预检返回，见下）
}
// 200
{ "contract_version": "v1", "task_id": "task_001", "status": "pending", "phase": "verifying" }
```
- 创建前 LCS 先做**预检**（验签/兼容/防降级/备份空间/不可逆迁移）；预检不通过直接返回对应错误码（`UPG-2001`～`UPG-2006`），不创建任务。
- 不可逆迁移（`db_migration.reversible=false`）：首次调用返回 `409` + `UPG-2006` + `confirm_token` 与风险摘要；管理员确认后带 `confirm_irreversible_migration=true` + `confirm_token` 重新提交方可执行。
- 防降级：`target_version` 必须高于当前已安装版本且不低于 LCS 记录的最高已应用 `release_sequence`，否则 `UPG-2002`（除非包 manifest `rollback_allowed=true` 且 `confirm_irreversible_migration` 流程确认，见 §7.2）。

### 6.7 上传离线升级包 `POST /local/v1/update/upload`

```json
// 请求：multipart，字段 file=<升级包>，可附 manifest=<manifest.json>
// 200
{ "contract_version": "v1", "artifact_id": "art_8821", "file_name": "merqfin-v2.1.0.tar.gz",
  "size": 524288000, "checksum_sha256": "abcd...", "manifest_present": true }
```
返回的 `artifact_id` 用于 §6.6 `package_ref`。校验在创建任务时统一进行（§7.3），上传阶段只落盘 + 计算 checksum。

### 6.8 升级任务进度 `GET /local/v1/update/tasks/{task_id}`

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
  "release_sequence": 42,
  "min_upgradable_version": "v2.0.0",
  "max_upgradable_version": "v2.0.9",
  "requires_feature": null,
  "rollback_allowed": false,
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
| `release_sequence` | int | **全局单调递增的发布序号**（OPS 侧每发布一个版本 +1，跨版本唯一）。LCS 持久化"已成功应用的最高序号"，用于防降级/防旧包重放（见 §7.3） |
| `min/max_upgradable_version` | string | 版本兼容范围，超出则 LCS 拒绝（错误 `UPG-2002`） |
| `requires_feature` | string\|null | 需要的授权功能；不满足则拒绝 |
| `rollback_allowed` | bool | 是否允许降级安装（目标版本 ≤ 当前版本）。默认 `false`；仅当 OPS 显式签发回滚包且 `true` 时，LCS 才允许在人工确认下降级安装 |
| `db_migration.reversible` | bool | `false` 表示不可逆，LCS 必须阻止自动升级、转人工确认（REQ-MC-LCS-06） |
| `db_migration.requires_downtime` | bool | 是否需要停机 |
| `signature` | string | 对 manifest 的 §2.3 规范签名 |

> `release_sequence` 与 `version` 的关系：`version` 是人类可读语义版本，`release_sequence` 是机器判定用的单调发布序号。防降级判定以 `release_sequence` 为准（语义版本字符串比较不可靠，且无法表达"同版本号重新发布"）。

### 7.2.1 数据库迁移脚本的交付与执行约定

> manifest 的 `db_migration` 只**声明**迁移的元信息（版本区间、是否可逆、是否停机），但**迁移脚本本身在哪、由谁打包、LCS 如何按序执行**此前未定。这是 OPS（打包侧）与 LCS（执行侧）之间一条隐含耦合——不钉死，OPS 可能把脚本散落在包里任意位置，LCS 按另一套约定去找，联调必返工。本节定死这条边界。

| 项目 | 约定 |
|------|------|
| 脚本位置 | 迁移脚本随升级包交付，固定置于包内 `migrations/` 目录；OPS 打包时写入，LCS 解包后从该目录读取，不依赖包外下载 |
| 命名与排序 | 文件名以可排序的 schema 版本前缀命名（如 `20260501__add_term_table.sql` / `.py`），LCS **按文件名字典序顺序执行**，对应 `db_migration.from_schema` → `to_schema` 的递增区间 |
| 区间自洽 | 包内 `migrations/` 必须**完整覆盖** `from_schema`（不含）到 `to_schema`（含）之间的每一步；缺步即视为"迁移脚本缺失"，LCS 拒绝升级（`UPG-2002`） |
| 可逆与回滚 | `reversible=true` 时，每个前进脚本须配套同名 `*.down` 回滚脚本（如 `20260501__add_term_table.down.sql`）；`reversible=false` 时无需 down 脚本，但 LCS 必须按 §6.6 转人工确认（`UPG-2006`） |
| 完整性 | `migrations/` 目录整体纳入升级包 `checksum_sha256` 校验范围（§7.3 第 2 步），脚本被篡改即 checksum 失败（`UPG-2001`） |
| 执行记录 | LCS 持久化"已应用到的 schema 版本"，与 `release_sequence` 水位（§7.2）并列；二者共同构成升级幂等与防降级依据 |

- 本约定只规范"脚本在包内的组织方式与 LCS 的读取/执行契约"，**不规范脚本内容本身**（DDL/数据迁移逻辑属 LCS 仓内实现）。
- OPS 侧对应职责见 REQ-MC-OPS-08（打包时写入 `migrations/` 并纳入 checksum）；LCS 侧执行见 REQ-MC-LCS-06。

### 7.3 校验顺序（LCS 强制）

1. 验 manifest 签名（`signature` + `key_id` 公钥）→ 失败 `UPG-2001`。
2. 校验升级包 `checksum_sha256` → 失败 `UPG-2001`。
3. 校验版本兼容范围（`min/max_upgradable_version` 包含当前版本）→ 失败 `UPG-2002`。
4. **防降级 / 防旧包重放**：
   - 若 `release_sequence` ≤ LCS 已记录的"最高已应用序号" 且 `rollback_allowed=false` → 拒绝（`UPG-2007` 旧包/降级被拒）。
   - 若 `release_sequence` ≤ 最高已应用序号 但 `rollback_allowed=true` → 允许，但**必须人工二次确认**后才执行。
   - 升级成功后，LCS 把"最高已应用序号"更新为本次 `release_sequence`（仅升级方向更新；回滚不下调该水位，回滚后再次升级仍需序号高于水位）。
5. 校验 `requires_feature` 与当前授权 → 失败 `UPG-2003`。
6. 若 `db_migration.reversible=false` → 阻断自动升级，要求人工确认（`UPG-2006`）。
7. 校验备份空间 → 不足 `UPG-2004`。

> 离线升级包同样走本校验顺序。旧的合法签名包（签名/checksum 都有效但 `release_sequence` 低于水位）会在第 4 步被拒，杜绝"拿历史合法包回灌降级"的绕过。

***

## 8. 错误码契约

跨边界统一错误码，响应体格式：
```json
{ "contract_version": "v1", "error_code": "LIC-1002", "message": "设备机器码不匹配", "suggested_action": "请联系厂商重新签发" }
```

| 错误码 | 含义 | 触发侧 |
|--------|------|--------|
| `LIC-1001` | 授权码无效（不存在/已用/与实例不匹配） | OPS |
| `LIC-1002` | 机器指纹不匹配 | OPS / LCS |
| `LIC-1003` | 实例停用或 License 吊销 | OPS |
| `LIC-1004` | License 验签失败 | LCS |
| `LIC-1005` | License 已过期 | LCS |
| `LIC-1006` | 时间回拨异常 | LCS |
| `LIC-1007` | License/机器码文件格式错误 | LCS / OPS |
| `LIC-1008` | 实例凭据（instance_token）无效或已失效 | OPS |
| `UPG-2001` | 升级包/ manifest 验签或 checksum 失败 | LCS |
| `UPG-2002` | 版本不兼容 | LCS |
| `UPG-2003` | 未授权升级/无下载授权 | OPS / LCS |
| `UPG-2004` | 备份空间不足 | LCS |
| `UPG-2005` | 数据迁移失败（已回滚） | LCS |
| `UPG-2006` | 不可逆迁移需人工实施 | LCS |
| `UPG-2007` | 旧包/降级被拒（`release_sequence` 低于水位且未允许回滚） | LCS |
| `SVC-3001` | 本地运维服务不可用 | APP 探测 |
| `SVC-3002` | OPS 服务不可用 | LCS |
| `SVC-3003` | 请求时间偏移过大（超出 ±300s 新鲜度窗口） | OPS |
| `SVC-3004` | 重放请求（nonce 在新鲜度窗口内重复） | OPS |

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
| 缺失/伪造 `instance_token` 调续租 | 拒绝 `LIC-1008` |
| 重放已用激活码（并发或重复） | 仅首个成功，其余 `LIC-1001` |
| 重放续租请求（同 nonce） | 拒绝 `SVC-3004` |
| 请求时间偏移超 ±300s | 拒绝 `SVC-3003` |
| 重复使用下载令牌 | 拒绝 `UPG-2003` |
| 安装 ≤ 当前序号的旧包（无 rollback 标记） | 拒绝 `UPG-2007` |
| 同机换 1 个因子重算指纹 | 通过并告警；换 ≥2 因子 `device_mismatch` |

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
| — | 签名/密钥 | §2.2/§2.3 | 双向 |
| — | 对客凭据与鉴权 | §2.4 | LCS→OPS |
| — | 防重放与幂等 | §2.5 | LCS→OPS |
| — | 机器指纹算法 | §2.6 | LCS（OPS 校验） |

### 11.2 变更历史

| 版本 | 日期 | 变更内容 | 变更人 |
|------|------|----------|--------|
| v1.0 | 2026-06-09 | 初版，定义 License/机器码/manifest 文件格式、OPS API、本地 API、错误码、签名与版本化规则；从《MerqFin_License与升级工程控制需求文档_v1.0》拆分对接契约 | Claude |
| v1.0 (rev) | 2026-06-10 | 联调前安全闭环补强（仍属 `contract/v1`，向后扩展）：①新增 §2.4 对客凭据与鉴权（`instance_token` 激活一次性下发、全链路 Bearer、吊销/轮换/重置）；②新增 §2.5 防重放与幂等（nonce/request_time、激活码 CAS、续租版本唯一、下载令牌一次性、server_time 单调）；③新增 §2.6 机器指纹算法规范（`fingerprint_schema_version`、SHA-256 全 64 位、平台因子与采集优先级、`factor_hashes` 容忍策略）；④§3/§4 同步新增指纹字段；⑤§5 激活/续租/检查更新/下载授权补鉴权与 nonce 字段；⑥§6 补本地升级 API 请求/响应体（check/upload/tasks/history/diagnostics）；⑦§7 manifest 新增 `release_sequence`/`rollback_allowed` 防降级防旧包重放，§7.3 校验顺序对应扩展；⑧§8 新增 `LIC-1008`/`UPG-2007`/`SVC-3003`/`SVC-3004`。 | Claude |
