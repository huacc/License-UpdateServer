/** 默认语言，P14 按 UI §10.4 首版仅中文但预留 key 化文案结构。 */
export const defaultLocale = 'zh-CN'

/** 中文文案表，后续接入多语言时可按相同 key 增加其他 locale。 */
export const zhCNMessages = {
  'audit.title': '审计日志',
  'audit.description': '只读追溯所有授权与发布敏感操作',
  'audit.export': '导出 CSV',
  'audit.keyword': '搜索操作者/参数摘要',
  'audit.action': '操作类型',
  'audit.customer': '客户',
  'audit.instance': '实例',
  'audit.result': '结果',
  'audit.timeRange': '时间范围',
  'audit.search': '搜索',
  'audit.reset': '重置',
  'audit.detail': '详情',
  'audit.sensitiveNotice': '凭据/授权码已脱敏，不展示明文',
  'health.title': '服务健康',
  'health.description': '运维运营服务器自身运行状态',
  'health.refresh': '刷新',
  'health.warning': '存在健康告警',
  'health.normal': '服务健康',
  'responsive.operationWarning': '请在更大屏幕完成签发、离线出证或版本发布操作，当前小屏仅建议查看与审计检索。',
} as const

/** 文案 key 类型，保证调用方只能读取已登记文案。 */
export type MessageKey = keyof typeof zhCNMessages

/** 读取默认中文文案，所有新页面避免散落重复硬编码。 */
export function t(key: MessageKey): string {
  return zhCNMessages[key]
}
