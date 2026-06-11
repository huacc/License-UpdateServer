import { Alert, Button, Form, Input } from 'antd'
import { KeyRound, LogIn, ShieldCheck } from 'lucide-react'
import { useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'

import { ApiClientError, authApi } from '@/shared/api'
import { logError, logInfo } from '@/shared/utils/logger'
import './login.css'

/** 登录表单字段。 */
interface LoginFormValues {
  username: string
  password: string
}

/** 管理员登录页，追溯 UI 设计文档 4.8 的登录入口与单管理员会话。 */
export function LoginPage() {
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const navigate = useNavigate()
  const location = useLocation()
  const redirectTo = (location.state as { from?: string } | null)?.from ?? '/overview'

  /** 提交登录表单，成功后写入会话并跳转来源页。 */
  const handleFinish = async (values: LoginFormValues) => {
    logInfo('admin_login_submit', { intent: '调用管理面登录接口', username: values.username })
    setError('')
    setSubmitting(true)
    try {
      await authApi.login(values)
      navigate(redirectTo, { replace: true })
    } catch (exception) {
      const message = exception instanceof ApiClientError ? exception.message : '登录失败，请稍后重试'
      logError('admin_login_failed', { intent: '展示管理员登录失败状态', message: String(exception) })
      setError(message)
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <main className="login-page">
      <section className="login-card">
        <div className="login-card__brand">
          <span className="login-card__logo">
            <ShieldCheck size={28} />
          </span>
          <div>
            <h1>MerqFin OPS</h1>
            <p>厂商内部运维运营控制台</p>
          </div>
        </div>
        <Alert
          className="login-card__notice"
          message="仅限授权管理员访问，连续失败将触发临时限流。"
          showIcon
          type="info"
        />
        {error && <Alert message={error} showIcon type="error" />}
        <Form<LoginFormValues>
          initialValues={{ username: 'ops_admin' }}
          layout="vertical"
          onFinish={handleFinish}
          className="login-card__form"
        >
          <Form.Item label="管理员账号" name="username" rules={[{ required: true, message: '请输入管理员账号' }]}>
            <Input autoComplete="username" prefix={<KeyRound size={16} />} />
          </Form.Item>
          <Form.Item label="密码" name="password" rules={[{ required: true, message: '请输入密码' }]}>
            <Input.Password autoComplete="current-password" />
          </Form.Item>
          <Button block htmlType="submit" icon={<LogIn size={16} />} loading={submitting} type="primary">
            登录
          </Button>
        </Form>
      </section>
    </main>
  )
}
