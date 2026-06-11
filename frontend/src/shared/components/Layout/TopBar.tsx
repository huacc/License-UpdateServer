import { Avatar, Breadcrumb, Dropdown, type MenuProps } from 'antd'
import { LockKeyhole, LogOut, ShieldCheck, UserRound } from 'lucide-react'
import { Link } from 'react-router-dom'

import { LAYOUT_SIZES } from '@/shared/constants'

/** 顶部栏组件入参。 */
export interface TopBarProps {
  breadcrumbs: Array<{ label: string; path?: string }>
  environment: 'production' | 'staging' | 'local'
  serviceHealth: 'ok' | 'degraded' | 'down'
  admin: { name: string }
  onChangePassword: () => void
  onLogout: () => void
}

const environmentText = {
  production: '生产',
  staging: '预发',
  local: '本地',
}

const healthText = {
  ok: '服务正常',
  degraded: '服务降级',
  down: '服务异常',
}

/** 渲染 UI 设计文档 3.3 的 64px 顶部栏。 */
export function TopBar({ breadcrumbs, environment, serviceHealth, admin, onChangePassword, onLogout }: TopBarProps) {
  const menuItems: MenuProps['items'] = [
    {
      key: 'password',
      icon: <LockKeyhole size={16} />,
      label: '修改密码',
      onClick: onChangePassword,
    },
    {
      key: 'logout',
      icon: <LogOut size={16} />,
      label: '退出登录',
      onClick: onLogout,
    },
  ]

  return (
    <header className="ops-topbar" style={{ height: LAYOUT_SIZES.topBarHeight }}>
      <div className="ops-topbar__left">
        <Link to="/overview" className="ops-topbar__brand">
          <span className="ops-topbar__logo">
            <ShieldCheck size={22} />
          </span>
          <span>OPS 控制台</span>
        </Link>
        <Breadcrumb
          className="ops-topbar__breadcrumbs"
          items={breadcrumbs.map((item) => ({
            title: item.path ? <Link to={item.path}>{item.label}</Link> : item.label,
          }))}
        />
      </div>
      <div className="ops-topbar__right">
        <span className="ops-topbar__env">{environmentText[environment]}</span>
        <span className="ops-topbar__health">
          <span className="ops-topbar__health-dot" data-health={serviceHealth} />
          {healthText[serviceHealth]}
        </span>
        <Dropdown menu={{ items: menuItems }} trigger={['click']}>
          <button className="ant-btn ant-btn-text" type="button">
            <Avatar size={28} icon={<UserRound size={16} />} />
            <span>{admin.name}</span>
          </button>
        </Dropdown>
      </div>
    </header>
  )
}
