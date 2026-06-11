import { Button, Tooltip } from 'antd'
import { ChevronsLeft, ChevronsRight } from 'lucide-react'
import { Link } from 'react-router-dom'

import type { OpsMenuItem } from '@/app/navigation'
import { LAYOUT_SIZES } from '@/shared/constants'

/** 左侧导航组件入参。 */
export interface SideNavProps {
  collapsed: boolean
  activeKey: string
  menuItems: OpsMenuItem[]
  footer: { serverVersion: string; activeKeyFingerprint: string }
  onCollapse: (collapsed: boolean) => void
  onMenuClick: (key: string) => void
}

/** 判断导航项是否处于选中态。 */
function isActive(item: OpsMenuItem, activeKey: string): boolean {
  if (item.key === activeKey) {
    return true
  }
  return Boolean(item.children?.some((child) => child.key === activeKey))
}

/** 渲染单个导航项，折叠态仅显示图标并提供 tooltip。 */
function NavItem({
  item,
  activeKey,
  collapsed,
  child,
  onMenuClick,
}: {
  item: OpsMenuItem
  activeKey: string
  collapsed: boolean
  child?: boolean
  onMenuClick: (key: string) => void
}) {
  const active = isActive(item, activeKey)
  const content = (
    <Link
      to={item.path ?? '#'}
      className={`ops-sidenav__item${child ? ' ops-sidenav__item--child' : ''}${active ? ' ops-sidenav__item--active' : ''}`}
      onClick={() => onMenuClick(item.key)}
    >
      {item.icon}
      <span className="ops-sidenav__label">{item.label}</span>
    </Link>
  )

  return collapsed ? <Tooltip title={item.label}>{content}</Tooltip> : content
}

/** 渲染 UI 设计文档 3.4 的 220px/64px 左侧导航。 */
export function SideNav({ collapsed, activeKey, menuItems, footer, onCollapse, onMenuClick }: SideNavProps) {
  return (
    <aside
      className={`ops-sidenav${collapsed ? ' ops-sidenav--collapsed' : ''}`}
      style={{
        flexBasis: collapsed ? LAYOUT_SIZES.sideNavCollapsedWidth : LAYOUT_SIZES.sideNavWidth,
        width: collapsed ? LAYOUT_SIZES.sideNavCollapsedWidth : LAYOUT_SIZES.sideNavWidth,
      }}
    >
      <div className="ops-sidenav__header">
        <Tooltip title={collapsed ? '展开导航' : '折叠导航'}>
          <Button
            aria-label={collapsed ? '展开导航' : '折叠导航'}
            icon={collapsed ? <ChevronsRight size={16} /> : <ChevronsLeft size={16} />}
            size="small"
            type="text"
            onClick={() => onCollapse(!collapsed)}
          />
        </Tooltip>
        <span className="ops-sidenav__title">OPS</span>
      </div>
      <nav className="ops-sidenav__nav" aria-label="OPS 主导航">
        {menuItems.map((item) => (
          <div key={item.key}>
            <NavItem item={item} activeKey={activeKey} collapsed={collapsed} onMenuClick={onMenuClick} />
            {!collapsed &&
              item.children?.map((child) => (
                <NavItem
                  key={child.key}
                  item={child}
                  activeKey={activeKey}
                  collapsed={collapsed}
                  child
                  onMenuClick={onMenuClick}
                />
              ))}
          </div>
        ))}
      </nav>
      <footer className="ops-sidenav__footer">
        <div className="ops-sidenav__footer-text">服务 {footer.serverVersion}</div>
        <div className="ops-sidenav__footer-text secret-masked">key ******{footer.activeKeyFingerprint}</div>
      </footer>
    </aside>
  )
}
