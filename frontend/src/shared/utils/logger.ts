/** 前端轻量日志上下文。 */
export interface LogContext {
  intent: string
  [key: string]: string | number | boolean | undefined
}

/** 输出关键前端流程日志，便于 P10 Mock 与路由调试。 */
export function logInfo(event: string, context: LogContext) {
  console.info(`[mc-ops] ${event}`, context)
}

/** 输出关键前端异常日志。 */
export function logError(event: string, context: LogContext) {
  console.error(`[mc-ops] ${event}`, context)
}
