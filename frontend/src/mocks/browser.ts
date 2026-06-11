import { setupWorker } from 'msw/browser'

import { handlers } from './handlers'

/** 浏览器端 MSW worker，用于 P10~P14 Mock 独立开发。 */
export const worker = setupWorker(...handlers)
