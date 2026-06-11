import { Navigate, useLocation } from 'react-router-dom'

import { AppLayout } from '@/shared/components/Layout/AppLayout'
import { useAuthStore } from '@/shared/stores/authStore'

/** 管理面路由守卫，未登录时跳转登录页并保留来源路径。 */
export function RequireAuth() {
  const isAuthenticated = useAuthStore((state) => state.isAuthenticated)
  const location = useLocation()

  if (!isAuthenticated) {
    return <Navigate replace state={{ from: location.pathname }} to="/login" />
  }

  return <AppLayout />
}
