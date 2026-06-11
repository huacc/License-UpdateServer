import { Button, Descriptions } from 'antd'
import { LockKeyhole } from 'lucide-react'

import { useAuthStore } from '@/shared/stores/authStore'

/** 管理员安全页，追溯 UI §3 系统模块的单管理员会话。 */
export function SecurityPage() {
  const adminName = useAuthStore((state) => state.adminName)

  return (
    <section className="ops-panel">
      <div className="ops-panel-header">
        <strong>管理员安全</strong>
        <Button icon={<LockKeyhole size={16} />} type="primary">
          修改密码
        </Button>
      </div>
      <div className="ops-panel-body">
        <Descriptions
          column={1}
          items={[
            { key: 'admin', label: '管理员', children: adminName || 'admin' },
            { key: 'mode', label: '权限模型', children: '单管理员' },
            { key: 'session', label: '会话状态', children: '已登录' },
          ]}
          size="small"
        />
      </div>
    </section>
  )
}
