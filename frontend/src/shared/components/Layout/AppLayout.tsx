import { Form, Input, Modal, message } from 'antd'
import { useMemo, useState } from 'react'
import { matchPath, Outlet, useLocation, useNavigate } from 'react-router-dom'

import { navItems, routeMetas } from '@/app/navigation'
import { authApi, type ChangePasswordRequest } from '@/shared/api'
import { useAuthStore } from '@/shared/stores/authStore'
import { logError, logInfo } from '@/shared/utils/logger'
import { testOnlyModalMotionProps } from '@/shared/utils/modalMotion'

import { PageHeader } from './PageHeader'
import { SideNav } from './SideNav'
import { TopBar } from './TopBar'
import './layout.css'

interface ChangePasswordFormValues extends ChangePasswordRequest {
  confirmPassword: string
}

/** 根据当前路径查找页面元信息。 */
function useCurrentRouteMeta() {
  const location = useLocation()

  return useMemo(() => {
    return routeMetas.find((meta) => matchPath({ path: meta.path, end: true }, location.pathname)) ?? routeMetas[0]
  }, [location.pathname])
}

/** OPS 管理后台全局布局，追溯 UI 设计文档 3.2~3.5。 */
export function AppLayout() {
  const [collapsed, setCollapsed] = useState(false)
  const [passwordOpen, setPasswordOpen] = useState(false)
  const [passwordSubmitting, setPasswordSubmitting] = useState(false)
  const [passwordForm] = Form.useForm<ChangePasswordFormValues>()
  const [messageApi, messageContextHolder] = message.useMessage()
  const routeMeta = useCurrentRouteMeta()
  const navigate = useNavigate()
  const adminName = useAuthStore((state) => state.adminName)

  /** 调用登出接口，并在无论接口成功失败时都清理前端会话。 */
  const handleLogout = () => {
    logInfo('admin_logout_click', { intent: '管理员从顶部栏退出登录' })
    void authApi.logout().finally(() => navigate('/login'))
  }

  /** 打开改密弹窗，并重置前一次输入。 */
  const handleOpenPassword = () => {
    logInfo('admin_change_password_open', { intent: '打开单管理员修改密码弹窗' })
    passwordForm.resetFields()
    setPasswordOpen(true)
  }

  /** 提交单管理员密码修改，入口统一走管理面 auth/password 接口。 */
  const handlePasswordFinish = async (values: ChangePasswordFormValues) => {
    if (values.newPassword !== values.confirmPassword) {
      messageApi.error('两次输入的新密码不一致')
      return
    }
    setPasswordSubmitting(true)
    try {
      await authApi.changePassword({ oldPassword: values.oldPassword, newPassword: values.newPassword })
      logInfo('admin_change_password_success', { intent: '单管理员密码修改成功' })
      messageApi.success('密码已更新')
      setPasswordOpen(false)
      passwordForm.resetFields()
    } catch (error) {
      logError('admin_change_password_failed', { intent: '单管理员密码修改失败并展示提示', message: String(error) })
      messageApi.error(error instanceof Error ? error.message : '密码修改失败')
    } finally {
      setPasswordSubmitting(false)
    }
  }

  return (
    <div className="ops-shell">
      {messageContextHolder}
      <TopBar
        breadcrumbs={routeMeta.breadcrumbs}
        environment="production"
        serviceHealth="ok"
        admin={{ name: adminName || 'admin' }}
        onChangePassword={handleOpenPassword}
        onLogout={handleLogout}
      />
      <div className="ops-main">
        <SideNav
          activeKey={routeMeta.navKey}
          collapsed={collapsed}
          footer={{ serverVersion: 'v0.10.0', activeKeyFingerprint: 'A9F21C' }}
          menuItems={navItems}
          onCollapse={setCollapsed}
          onMenuClick={(key) => logInfo('side_nav_click', { intent: '切换 OPS 左侧导航', key })}
        />
        <main className="ops-content">
          <PageHeader actions={routeMeta.actions} description={routeMeta.description} title={routeMeta.title} />
          <div className="ops-page-body">
            <Outlet />
          </div>
        </main>
      </div>
      <Modal
        {...testOnlyModalMotionProps}
        cancelText="取消"
        confirmLoading={passwordSubmitting}
        destroyOnHidden
        okText="保存"
        onCancel={() => setPasswordOpen(false)}
        onOk={() => passwordForm.submit()}
        open={passwordOpen}
        title="修改密码"
      >
        <Form<ChangePasswordFormValues> form={passwordForm} layout="vertical" onFinish={handlePasswordFinish}>
          <Form.Item label="当前密码" name="oldPassword" rules={[{ required: true, message: '请输入当前密码' }]}>
            <Input.Password autoComplete="current-password" />
          </Form.Item>
          <Form.Item
            label="新密码"
            name="newPassword"
            rules={[
              { required: true, message: '请输入新密码' },
              { min: 8, message: '新密码至少 8 位' },
            ]}
          >
            <Input.Password autoComplete="new-password" />
          </Form.Item>
          <Form.Item
            label="确认新密码"
            name="confirmPassword"
            rules={[{ required: true, message: '请再次输入新密码' }]}
          >
            <Input.Password autoComplete="new-password" />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  )
}
