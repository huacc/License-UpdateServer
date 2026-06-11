import './professional.css'

import { Alert, Input, Modal } from 'antd'
import { TriangleAlert } from 'lucide-react'
import { type ReactNode, useState } from 'react'

import { logInfo } from '@/shared/utils/logger'
import { testOnlyModalMotionProps } from '@/shared/utils/modalMotion'

/** 危险操作类型，覆盖 License、版本、客户与实例的高影响操作。 */
export type DangerAction =
  | 'revoke_license'
  | 'unpublish_version'
  | 'disable_instance'
  | 'deactivate_instance'
  | 'disable_customer'
  | 'disable_product'

/** 危险操作确认框入参。 */
export interface DangerConfirmDialogProps {
  open: boolean
  action: DangerAction
  title: string
  impactText?: string
  impactSummary?: string
  targetLabel?: string
  confirmKeyword: string
  confirmKeywordLabel?: string
  onConfirm: () => void | Promise<void>
  onCancel?: () => void
  children?: ReactNode
}

/** 危险确认框，要求精确输入确认词后才能提交。 */
export function DangerConfirmDialog({
  open,
  action,
  title,
  impactText,
  impactSummary,
  targetLabel,
  confirmKeyword,
  confirmKeywordLabel,
  onConfirm,
  onCancel,
  children,
}: DangerConfirmDialogProps) {
  const [inputValue, setInputValue] = useState('')
  const [confirming, setConfirming] = useState(false)
  const matched = inputValue === confirmKeyword

  /** 执行危险操作确认，只有确认词精确匹配时才调用外部回调。 */
  const handleConfirm = async () => {
    if (!matched) {
      return
    }
    logInfo('danger_confirm_submit', { intent: '提交危险操作确认', action })
    setConfirming(true)
    try {
      await onConfirm()
      setInputValue('')
    } finally {
      setConfirming(false)
    }
  }

  /** 关闭弹窗并清理确认词输入。 */
  const handleCancel = () => {
    logInfo('danger_confirm_cancel', { intent: '取消危险操作确认', action })
    setInputValue('')
    onCancel?.()
  }

  return (
    <Modal
      {...testOnlyModalMotionProps}
      cancelText="取消"
      destroyOnHidden
      okButtonProps={{ disabled: !matched }}
      okText="确认"
      onCancel={handleCancel}
      onOk={handleConfirm}
      open={open}
      title={title}
      confirmLoading={confirming}
      modalRender={(node) => (
        <div aria-label={title} role="alertdialog">
          {node}
        </div>
      )}
    >
      <div className="danger-confirm">
        <Alert
          description={impactText ?? impactSummary}
          icon={<TriangleAlert size={16} />}
          message={targetLabel ?? confirmKeywordLabel ?? '高影响操作'}
          showIcon
          type="error"
        />
        {children}
        <label className="danger-confirm__label" htmlFor="danger-confirm-keyword">
          {confirmKeywordLabel ?? `输入 ${confirmKeyword} 继续`}
        </label>
        <Input
          id="danger-confirm-keyword"
          onChange={(event) => setInputValue(event.target.value)}
          status={inputValue && !matched ? 'error' : undefined}
          value={inputValue}
        />
      </div>
    </Modal>
  )
}
