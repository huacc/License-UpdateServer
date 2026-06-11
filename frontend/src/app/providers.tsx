import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { ConfigProvider } from 'antd'
import zhCN from 'antd/locale/zh_CN'

import { AppRouter } from '@/app/router'
import { colors, spacing, typography } from '@/design-system/tokens'

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 0,
      staleTime: 30_000,
    },
  },
})

/** 应用级 Provider，统一 Antd 主题、React Query 和路由。 */
export function AppProviders() {
  return (
    <ConfigProvider
      locale={zhCN}
      theme={{
        token: {
          colorPrimary: colors.primary600,
          colorSuccess: colors.success500,
          colorWarning: colors.warning500,
          colorError: colors.error500,
          borderRadius: spacing.radiusBase,
          fontFamily: typography.fontFamilyBase,
          fontSize: typography.fontSizeBase,
        },
        components: {
          Button: {
            borderRadius: spacing.radiusBase,
            controlHeight: 32,
          },
          Table: {
            borderColor: colors.borderLight,
            headerBg: colors.gray50,
          },
        },
      }}
    >
      <QueryClientProvider client={queryClient}>
        <AppRouter />
      </QueryClientProvider>
    </ConfigProvider>
  )
}
