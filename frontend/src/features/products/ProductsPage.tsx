import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Button, Form, Input, Modal, Select, Space, Table, Tag, Typography, message } from 'antd'
import type { ColumnsType } from 'antd/es/table'
import { Ban, Edit3, PackagePlus, RefreshCw, RotateCcw, Search } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'

import { productsApi, type CreateProductPayload, type UpdateProductPayload } from '@/shared/api'
import { DangerConfirmDialog } from '@/shared/components/professional'
import type { ProductRecord, ProductStatus } from '@/shared/types'
import { testOnlyModalMotionProps } from '@/shared/utils/modalMotion'
import './products.css'

interface ProductFormValues {
  code: string
  name: string
  description?: string
}

type ProductModalState = { mode: 'create' | 'edit'; product?: ProductRecord } | null

const productStatusText: Record<ProductStatus, string> = {
  active: '启用',
  disabled: '停用',
}

/** 产品管理页，负责维护多产品授权、实例和版本发布的主数据维度。 */
export function ProductsPage() {
  const queryClient = useQueryClient()
  const [searchParams, setSearchParams] = useSearchParams()
  const [messageApi, messageContextHolder] = message.useMessage()
  const [keyword, setKeyword] = useState('')
  const [status, setStatus] = useState<ProductStatus>()
  const [productModal, setProductModal] = useState<ProductModalState>(null)
  const [disableTarget, setDisableTarget] = useState<ProductRecord | null>(null)
  const [form] = Form.useForm<ProductFormValues>()
  const shouldOpenCreateFromQuery = searchParams.get('action') === 'create'
  const activeProductModal = useMemo<ProductModalState>(
    () => productModal ?? (shouldOpenCreateFromQuery ? { mode: 'create' } : null),
    [productModal, shouldOpenCreateFromQuery],
  )

  const productsQuery = useQuery({
    queryKey: ['products-page', keyword, status],
    queryFn: () => productsApi.list({ keyword: keyword || undefined, status, pageSize: 200 }),
  })

  const products = useMemo(() => productsQuery.data?.items ?? [], [productsQuery.data?.items])

  /** 关闭产品弹窗并清理标题区创建入口产生的查询参数。 */
  const closeProductModal = () => {
    setProductModal(null)
    if (shouldOpenCreateFromQuery) {
      setSearchParams({}, { replace: true })
    }
  }

  /** 根据弹窗状态回填产品表单，支持标题区 query 入口打开创建弹窗。 */
  useEffect(() => {
    if (!activeProductModal) {
      return
    }
    form.resetFields()
    if (activeProductModal.mode === 'edit' && activeProductModal.product) {
      form.setFieldsValue(activeProductModal.product)
    }
  }, [activeProductModal, form])

  const createMutation = useMutation({
    mutationFn: (payload: CreateProductPayload) => productsApi.create(payload),
    onSuccess: async () => {
      messageApi.success('产品已创建')
      closeProductModal()
      await queryClient.invalidateQueries({ queryKey: ['products-page'] })
    },
  })

  const updateMutation = useMutation({
    mutationFn: ({ productId, payload }: { productId: string; payload: UpdateProductPayload }) =>
      productsApi.update(productId, payload),
    onSuccess: async () => {
      messageApi.success('产品已更新')
      closeProductModal()
      await queryClient.invalidateQueries({ queryKey: ['products-page'] })
    },
  })

  const disableMutation = useMutation({
    mutationFn: (productId: string) => productsApi.disable(productId),
    onSuccess: async () => {
      messageApi.success('产品已停用')
      setDisableTarget(null)
      await queryClient.invalidateQueries({ queryKey: ['products-page'] })
    },
  })

  const enableMutation = useMutation({
    mutationFn: (productId: string) => productsApi.enable(productId),
    onSuccess: async () => {
      messageApi.success('产品已启用')
      await queryClient.invalidateQueries({ queryKey: ['products-page'] })
    },
  })

  /** 打开产品弹窗并按创建或编辑场景回填表单。 */
  const openProductModal = (state: ProductModalState) => {
    setProductModal(state)
  }

  /** 提交产品创建或编辑。 */
  const handleFinish = (values: ProductFormValues) => {
    if (activeProductModal?.mode === 'edit' && activeProductModal.product) {
      updateMutation.mutate({ productId: activeProductModal.product.id, payload: values })
      return
    }
    createMutation.mutate(values)
  }

  const columns: ColumnsType<ProductRecord> = [
    {
      title: '产品',
      dataIndex: 'name',
      width: 220,
      render: (value: string, row) => (
        <div className="product-name-cell">
          <strong>{value}</strong>
          <Typography.Text code>{row.code}</Typography.Text>
        </div>
      ),
    },
    {
      title: '状态',
      dataIndex: 'status',
      width: 100,
      render: (value: ProductStatus) =>
        value === 'active' ? (
          <Tag color="green">{productStatusText[value]}</Tag>
        ) : (
          <Tag>{productStatusText[value]}</Tag>
        ),
    },
    { title: '说明', dataIndex: 'description', render: (value?: string) => value || '-' },
    {
      title: '创建时间',
      dataIndex: 'createdAt',
      width: 150,
      render: (value: string) => (value ? value.slice(0, 10) : '-'),
    },
    {
      title: '追溯入口',
      key: 'trace',
      width: 210,
      render: (_, row) => (
        <Space size={4}>
          <Button size="small" type="link">
            <Link to={`/versions?productId=${row.id}`}>版本</Link>
          </Button>
          <Button size="small" type="link">
            <Link to={`/licenses?productId=${row.id}`}>License</Link>
          </Button>
        </Space>
      ),
    },
    {
      title: '操作',
      key: 'action',
      width: 220,
      render: (_, row) => (
        <Space size={4}>
          <Button
            icon={<Edit3 size={14} />}
            size="small"
            type="link"
            onClick={() => openProductModal({ mode: 'edit', product: row })}
          >
            编辑
          </Button>
          {row.status === 'disabled' ? (
            <Button
              icon={<RotateCcw size={14} />}
              loading={enableMutation.isPending}
              size="small"
              type="link"
              onClick={() => enableMutation.mutate(row.id)}
            >
              启用
            </Button>
          ) : (
            <Button danger icon={<Ban size={14} />} size="small" type="link" onClick={() => setDisableTarget(row)}>
              停用
            </Button>
          )}
        </Space>
      ),
    },
  ]

  return (
    <section className="ops-panel products-page">
      {messageContextHolder}
      <div className="ops-panel-header">
        <strong>产品管理</strong>
        <Space>
          <Button icon={<RefreshCw size={16} />} size="small" onClick={() => void productsQuery.refetch()} />
          <Button icon={<PackagePlus size={16} />} type="primary" onClick={() => openProductModal({ mode: 'create' })}>
            创建产品
          </Button>
        </Space>
      </div>
      <div className="ops-panel-body">
        <div className="product-filter-row">
          <Input
            allowClear
            aria-label="搜索产品"
            prefix={<Search size={16} />}
            placeholder="搜索产品名或编码"
            value={keyword}
            onChange={(event) => setKeyword(event.target.value)}
          />
          <Select
            allowClear
            aria-label="产品状态筛选"
            options={[
              { label: '启用', value: 'active' },
              { label: '停用', value: 'disabled' },
            ]}
            placeholder="状态"
            value={status}
            onChange={setStatus}
          />
        </div>
        <Table<ProductRecord>
          columns={columns}
          dataSource={products}
          loading={productsQuery.isLoading}
          pagination={{ pageSize: 20, showSizeChanger: false }}
          rowKey="id"
          scroll={{ x: 980 }}
          size="middle"
        />
      </div>

      <Modal
        {...testOnlyModalMotionProps}
        cancelText="取消"
        confirmLoading={createMutation.isPending || updateMutation.isPending}
        destroyOnHidden
        okText="保存"
        onOk={() => form.submit()}
        onCancel={closeProductModal}
        open={Boolean(activeProductModal)}
        title={activeProductModal?.mode === 'edit' ? '编辑产品' : '创建产品'}
      >
        <Form<ProductFormValues> form={form} layout="vertical" onFinish={handleFinish}>
          <Form.Item label="产品编码" name="code" rules={[{ required: true, message: '请输入产品编码' }]}>
            <Input placeholder="例如 merqfin" />
          </Form.Item>
          <Form.Item label="产品名称" name="name" rules={[{ required: true, message: '请输入产品名称' }]}>
            <Input />
          </Form.Item>
          <Form.Item label="说明" name="description">
            <Input.TextArea rows={3} />
          </Form.Item>
        </Form>
      </Modal>

      <DangerConfirmDialog
        action="disable_product"
        confirmKeyword={disableTarget?.name ?? ''}
        impactText="停用产品后，该产品不能继续创建实例、签发 License 或发布新版本；历史数据和审计链仍保留。"
        onCancel={() => setDisableTarget(null)}
        onConfirm={() =>
          disableTarget ? disableMutation.mutateAsync(disableTarget.id).then(() => undefined) : undefined
        }
        open={Boolean(disableTarget)}
        targetLabel={disableTarget?.name}
        title="停用产品"
      />
    </section>
  )
}
