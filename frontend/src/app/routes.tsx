import { Navigate, createBrowserRouter, createMemoryRouter, type RouteObject } from 'react-router-dom'

import { RequireAuth } from '@/app/RequireAuth'
import { LoginPage } from '@/features/auth/LoginPage'
import { SecurityPage } from '@/features/auth/SecurityPage'
import { AuditsPage } from '@/features/audits/AuditsPage'
import { CustomersPage } from '@/features/customers/CustomersPage'
import { HealthPage } from '@/features/health/HealthPage'
import { InstanceDetailPage } from '@/features/instances/InstanceDetailPage'
import { LicenseIssuePage } from '@/features/licenses/LicenseIssuePage'
import { LicenseListPage } from '@/features/licenses/LicenseListPage'
import { OverviewPage } from '@/features/overview/OverviewPage'
import { ProductsPage } from '@/features/products/ProductsPage'
import { VersionsPage } from '@/features/versions/VersionsPage'

/** P10-P13 主路由表。 */
export const appRoutes: RouteObject[] = [
  { path: '/login', element: <LoginPage /> },
  {
    path: '/',
    element: <RequireAuth />,
    children: [
      { index: true, element: <Navigate replace to="/overview" /> },
      { path: 'overview', element: <OverviewPage /> },
      { path: 'products', element: <ProductsPage /> },
      { path: 'customers', element: <CustomersPage /> },
      { path: 'instances/:instanceId', element: <InstanceDetailPage /> },
      { path: 'licenses', element: <LicenseListPage /> },
      { path: 'licenses/issue', element: <LicenseIssuePage /> },
      { path: 'licenses/offline-issue', element: <LicenseIssuePage /> },
      { path: 'versions', element: <VersionsPage /> },
      { path: 'versions/create', element: <VersionsPage /> },
      { path: 'audits', element: <AuditsPage /> },
      { path: 'health', element: <HealthPage /> },
      { path: 'security', element: <SecurityPage /> },
    ],
  },
  { path: '*', element: <Navigate replace to="/overview" /> },
]

/** 创建浏览器路由实例。 */
export function createAppBrowserRouter() {
  return createBrowserRouter(appRoutes)
}

/** 创建测试用内存路由实例。 */
export function createAppMemoryRouter(initialEntries: string[]) {
  return createMemoryRouter(appRoutes, { initialEntries })
}
