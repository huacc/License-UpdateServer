import { RouterProvider } from 'react-router-dom'

import { createAppBrowserRouter } from '@/app/routes'

/** 渲染应用路由。 */
export function AppRouter() {
  return <RouterProvider router={createAppBrowserRouter()} />
}
