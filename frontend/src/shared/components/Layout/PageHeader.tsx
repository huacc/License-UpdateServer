import { Button } from 'antd'
import { Plus } from 'lucide-react'
import { useNavigate } from 'react-router-dom'

import type { PageAction } from '@/app/navigation'
import { LAYOUT_SIZES } from '@/shared/constants'

/** 页面标题区组件入参。 */
export interface PageHeaderProps {
  title: string
  description: string
  actions?: PageAction[]
}

/** 渲染 UI 设计文档 3.5 的 72px 页面标题区。 */
export function PageHeader({ title, description, actions = [] }: PageHeaderProps) {
  const navigate = useNavigate()

  return (
    <section className="ops-page-header" style={{ height: LAYOUT_SIZES.pageHeaderHeight }}>
      <div>
        <h1 className="ops-page-header__title">{title}</h1>
        <div className="ops-page-header__description">{description}</div>
      </div>
      {actions.length > 0 && (
        <div className="ops-page-header__actions">
          {actions.map((action) => (
            <Button
              key={action.label}
              icon={<Plus size={16} />}
              type={action.primary ? 'primary' : 'default'}
              onClick={() => navigate(action.path)}
            >
              {action.label}
            </Button>
          ))}
        </div>
      )}
    </section>
  )
}
