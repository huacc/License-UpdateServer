# MC-OPS SQLite -> PostgreSQL 兼容性退化点登记

## 文档信息

- 所属阶段：P1.5 SQLite->PG 兼容性退化点登记
- 依据文档：
  - `docs/需求及设计文档/MerqFin_OPS运维运营服务器研发执行计划_v1.0.md`
  - `docs/需求及设计文档/MerqFin_OPS运维运营服务器后端详细设计文档_v2.0.md`
  - `docs/需求及设计文档/MerqFin_License与升级接口契约_v1.0.md`

## 总原则

首版开发期使用 SQLite 跑通迁移、种子、集成测试和 E2E；生产目标库为 PostgreSQL。ORM 层必须使用 SQLAlchemy 通用类型和通用约束表达，避免把 PG 方言写入应用模型。需要 PG 专有能力时，在迁移或查询层显式隔离，并给 SQLite 退化路径。

## 退化点清单

| 编号 | 后端详设目标 | PostgreSQL 表达 | SQLite 退化路径 | 当前 P1 落地 |
|---|---|---|---|---|
| C-1 | JSONB 字段：`features`、`degradation_policy`、`signed_payload`、`factor_hashes`、`db_migration`、`signed_manifest` | PG 可用 `JSONB`，后续可加 GIN 索引 | 使用 SQLAlchemy 通用 `JSON`，SQLite 存 JSON 文本，由应用层解析 | 已在 ORM 与迁移中统一用 `JSON` |
| C-2 | `TIMESTAMPTZ` 时间字段 | PG `TIMESTAMPTZ` | SQLAlchemy `DateTime(timezone=True)`，SQLite 按文本/驱动适配保存 | 已在 ORM 与迁移中统一使用 `DateTime(timezone=True)` |
| C-3 | JSON 查询与索引优化 | PG 可加 GIN 索引、表达式索引 | SQLite 不使用 GIN；首版通过普通字段过滤 + 应用层 JSON 判断 | P1 不创建 GIN；列为 PG 复验项 |
| C-4 | 数组类型 | PG 可使用数组，但详设当前 JSON 字段承载列表 | SQLite 无数组类型 | 全部列表字段用 `JSON`，如 `features` |
| C-5 | 激活码并发消费 | PG 可用行级锁或 `UPDATE ... WHERE status='unused'` CAS | SQLite 单写事务串行化，同样使用 `UPDATE ... WHERE status='unused'` 受影响行数判定 | P1 只建唯一约束与状态字段；CAS 逻辑在 P7 实现 |
| C-6 | 租约版本并发递增 | PG 可配合事务隔离和唯一约束 | SQLite 依赖单写事务 + `(license_id, lease_version)` 唯一约束冲突保护 | P1 已创建 `uk_leases_license_version` |
| C-7 | 下载令牌一次性消费 | PG 可用 CAS 更新 `used=false` | SQLite 同样使用 `UPDATE ... WHERE used=false` 受影响行数判定 | P1 已创建 `download_tokens.used` 与主键 |
| C-8 | 防重放 nonce | PG 主键唯一约束或 Redis `SETNX` | SQLite 复合主键 `(instance_id, nonce)` | P1 已创建复合主键 |
| C-9 | release_sequence 单调唯一 | PG 可用序列或事务内分配 | SQLite 用事务内最大值 +1，并由唯一约束兜底 | P1 已创建 `uk_versions_release_sequence` |
| C-10 | 管理员服务端会话 | PG 普通表 + TTL 清理任务 | SQLite 普通表 + 应用层清理过期会话 | P1 补充 `admin_sessions`，只存 `session_hash` |

## PG 必复验项

以下项目在 SQLite 通过后，切换到 PostgreSQL 环境仍必须复跑，才算生产目标库最终验收：

1. `alembic upgrade head` / `alembic downgrade base` / `alembic upgrade head` 往返迁移。
2. 激活码并发 CAS：同一 `activation_codes.code_hash` 多并发消费仅一个成功。
3. 租约版本并发：同一 `license_id` 的同一 `lease_version` 只能插入一次。
4. 下载令牌一次性消费：同一 `download_tokens.token_hash` 只能成功使用一次。
5. `request_nonces` 复合主键防重放。
6. JSON 字段读写与查询：`features`、`degradation_policy`、`signed_payload`、`signed_manifest`。
7. `release_sequence` 唯一约束与单调分配。

## 待决策

当前详设 §6.3 中未发现 SQLite 完全无法表达且必须阻断 P1 的结构性约束。以下事项后续阶段需要继续确认：

- `[待决策]` PG 生产迁移是否要为 JSON 查询补 GIN 索引；若补，应以 PG 方言迁移分支实现，SQLite 保持无索引退化。
- `[待决策]` 高并发激活/续租是否需要引入 Redis 或 PG 行级锁；当前计划默认 CAS 写法跨 SQLite/PG 通用。
- `[待决策]` `release_sequence` 后续是否改用 PG sequence；当前 P1 仅建立唯一约束，分配逻辑留到 P8 VersionService。
- `[待决策]` 后端详设 §6.3 只列出 11 张表，但研发计划 P1 写明 12 张表且 P1.2 标题为 5 张安全与审计表；当前按管理面服务端会话最佳实践补齐 `admin_sessions`，P4 可直接复用。
