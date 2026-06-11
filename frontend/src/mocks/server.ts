import { setupServer } from 'msw/node'

import { handlers } from './handlers'

/** Vitest 运行时的 MSW server。 */
export const server = setupServer(...handlers)
