import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Alert, Button, Form, Input, List, Modal, Select, Space, Table, Tag, Typography, message } from 'antd'
import type { ColumnsType } from 'antd/es/table'
import { ArrowRight, Ban, Edit3, Plus, RefreshCw, Search } from 'lucide-react'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'

import {
  customersApi,
  instancesApi,
  productsApi,
  type CreateCustomerPayload,
  type CreateInstancePayload,
  type UpdateCustomerPayload,
  type UpdateInstancePayload,
} from '@/shared/api'
import { DangerConfirmDialog, LicenseStatusBadge } from '@/shared/components/professional'
import type { AdminPage } from '@/shared/types/api'
import type { CustomerRecord, CustomerType, InstanceRecord, ProductRecord } from '@/shared/types'
import { testOnlyModalMotionProps } from '@/shared/utils/modalMotion'
import { formatRelativeTime, isHeartbeatStale } from '@/shared/utils/time'
import './customers.css'

interface CustomerFormValues {
  name: string
  customerType: CustomerType
  parentCustomerId?: string
  contact?: string
  note?: string
}

interface InstanceFormValues {
  name: string
  productId: string
  environment: InstanceRecord['environment']
  contact?: string
  note?: string
}

type CustomerModalState = { mode: 'create' | 'edit'; customer?: CustomerRecord } | null
type InstanceModalState = { mode: 'create' | 'edit'; instance?: InstanceRecord } | null

const environmentText: Record<InstanceRecord['environment'], string> = {
  prod: '生产',
  staging: '预发',
  internal: '内部',
  dr: '灾备',
}

const customerTypeText: Record<CustomerType, string> = {
  end_customer: '最终客户',
  channel: '渠道',
  sales: '销售',
}

/** 客户与实例台账页，追溯 UI 设计文档 4.2。 */
export function CustomersPage() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [searchParams, setSearchParams] = useSearchParams()
  const [messageApi, messageContextHolder] = message.useMessage()
  const [selectedCustomerId, setSelectedCustomerId] = useState<string>()
  const [customerKeyword, setCustomerKeyword] = useState('')
  const [instanceKeyword, setInstanceKeyword] = useState('')
  const [customerModal, setCustomerModal] = useState<CustomerModalState>(null)
  const [instanceModal, setInstanceModal] = useState<InstanceModalState>(null)
  const [disableCustomer, setDisableCustomer] = useState<CustomerRecord | null>(null)
  const [disableInstance, setDisableInstance] = useState<InstanceRecord | null>(null)
  const [customerForm] = Form.useForm<CustomerFormValues>()
  const [instanceForm] = Form.useForm<InstanceFormValues>()

  const customersQuery = useQuery({
    queryKey: ['customers-page', 'customers'],
    queryFn: () => customersApi.list({ pageSize: 100 }),
  })
  const productsQuery = useQuery({
    queryKey: ['customers-page', 'products'],
    queryFn: () => productsApi.list({ pageSize: 100, status: 'active' }),
  })

  const customerItems = customersQuery.data?.items
  const customers = useMemo(() => customerItems ?? [], [customerItems])
  const ownerCustomers = useMemo(
    () =>
      customers.filter(
        (item) => item.status === 'active' && (item.customerType === 'channel' || item.customerType === 'sales'),
      ),
    [customers],
  )
  const products = useMemo(() => productsQuery.data?.items ?? [], [productsQuery.data?.items])
  const selectedCustomer = useMemo(
    () => customers.find((item) => item.id === selectedCustomerId) ?? customers[0],
    [customers, selectedCustomerId],
  )

  const instancesQuery = useQuery({
    queryKey: ['customers-page', 'instances', selectedCustomer?.id],
    queryFn: () => instancesApi.list({ customerId: selectedCustomer?.id, pageSize: 100 }),
    enabled: Boolean(selectedCustomer?.id),
  })

  const instanceItems = instancesQuery.data?.items
  const selectedInstances = useMemo(() => instanceItems ?? [], [instanceItems])
  const shouldOpenCustomerCreateFromQuery = searchParams.get('action') === 'create'
  const activeCustomerModal = useMemo<CustomerModalState>(
    () => customerModal ?? (shouldOpenCustomerCreateFromQuery ? { mode: 'create' } : null),
    [customerModal, shouldOpenCustomerCreateFromQuery],
  )

  /** 关闭客户弹窗并同步清理标题区创建入口的查询参数。 */
  const closeCustomerModal = useCallback(() => {
    setCustomerModal(null)
    if (shouldOpenCustomerCreateFromQuery) {
      setSearchParams({}, { replace: true })
    }
  }, [setSearchParams, shouldOpenCustomerCreateFromQuery])

  /** 根据弹窗状态回填客户表单。 */
  useEffect(() => {
    if (!activeCustomerModal) {
      return
    }
    if (activeCustomerModal.mode === 'edit' && activeCustomerModal.customer) {
      customerForm.setFieldsValue(activeCustomerModal.customer)
    } else {
      customerForm.resetFields()
      customerForm.setFieldsValue({ customerType: 'end_customer' })
    }
  }, [activeCustomerModal, customerForm])

  /** 根据弹窗状态回填实例表单。 */
  useEffect(() => {
    if (!instanceModal) {
      return
    }
    if (instanceModal.mode === 'edit' && instanceModal.instance) {
      instanceForm.setFieldsValue(instanceModal.instance)
    } else {
      instanceForm.resetFields()
      instanceForm.setFieldsValue({ environment: 'prod', productId: products[0]?.id })
    }
  }, [instanceForm, instanceModal, products])

  const visibleCustomers = customers.filter(
    (item) =>
      !customerKeyword ||
      item.name.includes(customerKeyword) ||
      item.parentCustomerName?.includes(customerKeyword) ||
      item.contact?.includes(customerKeyword),
  )
  const visibleInstances = selectedInstances.filter(
    (item) =>
      !instanceKeyword ||
      item.name.includes(instanceKeyword) ||
      item.productName.includes(instanceKeyword) ||
      item.ownerCustomerName?.includes(instanceKeyword) ||
      item.currentVersion?.includes(instanceKeyword) ||
      item.license?.licenseId.includes(instanceKeyword),
  )

  const summary = useMemo(
    () => ({
      valid: selectedInstances.filter((item) => item.license?.state === 'valid').length,
      expiring: selectedInstances.filter((item) => item.license?.state === 'expiring_soon').length,
      revoked: selectedInstances.filter((item) => item.license?.state === 'revoked').length,
      inactive: selectedInstances.filter((item) => !item.license).length,
    }),
    [selectedInstances],
  )

  const createCustomerMutation = useMutation({
    mutationFn: (payload: CreateCustomerPayload) => customersApi.create(payload),
    onSuccess: async (customer) => {
      queryClient.setQueryData<AdminPage<CustomerRecord>>(['customers-page', 'customers'], (old) =>
        old ? { ...old, items: [customer, ...old.items], total: old.total + 1 } : old,
      )
      messageApi.success('客户已创建')
      closeCustomerModal()
      setSelectedCustomerId(customer.id)
      await queryClient.invalidateQueries({ queryKey: ['customers-page'] })
    },
  })

  const updateCustomerMutation = useMutation({
    mutationFn: ({ customerId, payload }: { customerId: string; payload: UpdateCustomerPayload }) =>
      customersApi.update(customerId, payload),
    onSuccess: async () => {
      messageApi.success('客户已更新')
      closeCustomerModal()
      await queryClient.invalidateQueries({ queryKey: ['customers-page'] })
    },
  })

  const disableCustomerMutation = useMutation({
    mutationFn: (customerId: string) => customersApi.disable(customerId),
    onSuccess: async () => {
      messageApi.success('客户已停用')
      setDisableCustomer(null)
      await queryClient.invalidateQueries({ queryKey: ['customers-page'] })
    },
  })

  const createInstanceMutation = useMutation({
    mutationFn: (payload: CreateInstancePayload) => instancesApi.create(payload),
    onSuccess: async (instance) => {
      queryClient.setQueryData<AdminPage<InstanceRecord>>(
        ['customers-page', 'instances', selectedCustomer?.id],
        (old) => (old ? { ...old, items: [instance, ...old.items], total: old.total + 1 } : old),
      )
      messageApi.success('实例已创建')
      setInstanceModal(null)
      await queryClient.invalidateQueries({ queryKey: ['customers-page'] })
    },
  })

  const updateInstanceMutation = useMutation({
    mutationFn: ({ instanceId, payload }: { instanceId: string; payload: UpdateInstancePayload }) =>
      instancesApi.update(instanceId, payload),
    onSuccess: async () => {
      messageApi.success('实例已更新')
      setInstanceModal(null)
      await queryClient.invalidateQueries({ queryKey: ['customers-page'] })
    },
  })

  const disableInstanceMutation = useMutation({
    mutationFn: (instanceId: string) => instancesApi.disable(instanceId),
    onSuccess: async () => {
      messageApi.success('实例已停用')
      setDisableInstance(null)
      await queryClient.invalidateQueries({ queryKey: ['customers-page'] })
    },
  })

  /** 提交客户创建或编辑。 */
  const handleCustomerFinish = (values: CustomerFormValues) => {
    if (activeCustomerModal?.mode === 'edit' && activeCustomerModal.customer) {
      updateCustomerMutation.mutate({ customerId: activeCustomerModal.customer.id, payload: values })
      return
    }
    createCustomerMutation.mutate(values)
  }

  /** 提交实例创建或编辑。 */
  const handleInstanceFinish = (values: InstanceFormValues) => {
    if (!selectedCustomer) {
      return
    }
    if (instanceModal?.mode === 'edit' && instanceModal.instance) {
      updateInstanceMutation.mutate({ instanceId: instanceModal.instance.id, payload: values })
      return
    }
    createInstanceMutation.mutate({ ...values, customerId: selectedCustomer.id })
  }

  const columns: ColumnsType<InstanceRecord> = [
    {
      title: '实例名',
      dataIndex: 'name',
      render: (value: string, row) => (
        <button className="link-button" type="button" onClick={() => navigate(`/instances/${row.id}`)}>
          {value}
        </button>
      ),
    },
    {
      title: '产品',
      dataIndex: 'productName',
      width: 120,
      render: (value: string, row) => <Tag color="blue">{value || row.productId}</Tag>,
    },
    {
      title: '归属',
      dataIndex: 'ownerCustomerName',
      width: 120,
      render: (value?: string) => value ?? '直销',
    },
    {
      title: '环境',
      dataIndex: 'environment',
      render: (value: InstanceRecord['environment']) => <Tag>{environmentText[value]}</Tag>,
    },
    { title: '当前版本', dataIndex: 'currentVersion', render: (value?: string) => value ?? '-' },
    {
      title: '授权状态',
      dataIndex: 'license',
      render: (license: InstanceRecord['license']) =>
        license ? (
          <LicenseStatusBadge daysRemaining={license.daysRemaining} state={license.state} size="sm" />
        ) : (
          <LicenseStatusBadge state="inactive" size="sm" />
        ),
    },
    {
      title: '最近心跳',
      dataIndex: 'lastHeartbeatAt',
      render: (value?: string) => (
        <span className={isHeartbeatStale(value) ? 'heartbeat heartbeat--stale' : 'heartbeat'}>
          {formatRelativeTime(value)}
        </span>
      ),
    },
    {
      title: '操作',
      key: 'action',
      width: 220,
      render: (_, row) => (
        <Space size={4}>
          <Button
            icon={<ArrowRight size={14} />}
            size="small"
            type="link"
            onClick={() => navigate(`/instances/${row.id}`)}
          >
            详情
          </Button>
          <Button
            disabled={selectedCustomer?.status === 'disabled' || row.status === 'disabled'}
            size="small"
            type="link"
            onClick={() => navigate('/licenses/issue')}
          >
            签发
          </Button>
          <Button
            icon={<Edit3 size={14} />}
            size="small"
            type="link"
            onClick={() => setInstanceModal({ mode: 'edit', instance: row })}
          >
            编辑
          </Button>
          <Button
            danger
            disabled={row.status === 'disabled'}
            size="small"
            type="link"
            onClick={() => setDisableInstance(row)}
          >
            停用
          </Button>
        </Space>
      ),
    },
  ]

  return (
    <div className="customer-instance-page">
      {messageContextHolder}
      <section className="ops-panel customer-list-panel">
        <div className="ops-panel-header">
          <strong>客户列表</strong>
          <Button
            icon={<Plus size={16} />}
            size="small"
            type="primary"
            onClick={() => setCustomerModal({ mode: 'create' })}
          >
            创建客户
          </Button>
        </div>
        <div className="ops-panel-body">
          <Input
            allowClear
            prefix={<Search size={16} />}
            placeholder="搜索客户或联系人"
            value={customerKeyword}
            onChange={(event) => setCustomerKeyword(event.target.value)}
          />
          <List
            className="customer-list"
            dataSource={visibleCustomers}
            loading={customersQuery.isLoading}
            renderItem={(item) => (
              <List.Item
                className={`customer-list__item${item.id === selectedCustomer?.id ? ' customer-list__item--active' : ''}`}
                onClick={() => setSelectedCustomerId(item.id)}
              >
                <List.Item.Meta
                  description={`${customerTypeText[item.customerType]} / ${item.parentCustomerName ?? '直销'} / ${item.productCount} 个产品 / ${item.instanceCount} 个实例`}
                  title={
                    <span>
                      {item.name}
                      <Tag>{customerTypeText[item.customerType]}</Tag>
                      {item.status === 'disabled' && <Tag color="red">已停用</Tag>}
                    </span>
                  }
                />
              </List.Item>
            )}
          />
        </div>
      </section>

      <section className="ops-panel instance-table-panel">
        <div className="ops-panel-header">
          <div>
            <strong>{selectedCustomer?.name ?? '未选择客户'}</strong>
            <Typography.Text type="secondary">
              {' '}
              {selectedCustomer
                ? `${customerTypeText[selectedCustomer.customerType]} / ${selectedCustomer.parentCustomerName ?? '直销'}`
                : ''}
            </Typography.Text>
          </div>
          <Space>
            <Button icon={<RefreshCw size={16} />} size="small" onClick={() => void instancesQuery.refetch()} />
            <Button
              icon={<Edit3 size={16} />}
              size="small"
              disabled={!selectedCustomer}
              onClick={() => setCustomerModal({ mode: 'edit', customer: selectedCustomer })}
            >
              编辑客户
            </Button>
            <Button
              danger
              icon={<Ban size={16} />}
              size="small"
              disabled={!selectedCustomer || selectedCustomer.status === 'disabled'}
              onClick={() => selectedCustomer && setDisableCustomer(selectedCustomer)}
            >
              停用客户
            </Button>
            <Button
              icon={<Plus size={16} />}
              size="small"
              type="primary"
              disabled={
                !selectedCustomer ||
                selectedCustomer.status === 'disabled' ||
                selectedCustomer.customerType !== 'end_customer'
              }
              onClick={() => setInstanceModal({ mode: 'create' })}
            >
              创建实例
            </Button>
          </Space>
        </div>
        <div className="ops-panel-body">
          {selectedCustomer?.status === 'disabled' && (
            <Alert
              className="customer-disable-alert"
              message="客户已停用，关联实例不可激活或续租。"
              showIcon
              type="warning"
            />
          )}
          <div className="instance-summary">
            <span>有效 {summary.valid}</span>
            <span>即将到期 {summary.expiring}</span>
            <span>已吊销 {summary.revoked}</span>
            <span>未激活 {summary.inactive}</span>
          </div>
          <Input
            allowClear
            className="instance-search"
            prefix={<Search size={16} />}
            placeholder="搜索实例、版本或 License"
            value={instanceKeyword}
            onChange={(event) => setInstanceKeyword(event.target.value)}
          />
          <Table<InstanceRecord>
            columns={columns}
            dataSource={visibleInstances}
            loading={instancesQuery.isLoading}
            pagination={false}
            rowKey="id"
            size="middle"
          />
        </div>
      </section>

      <Modal
        {...testOnlyModalMotionProps}
        cancelText="取消"
        confirmLoading={createCustomerMutation.isPending || updateCustomerMutation.isPending}
        destroyOnHidden
        okText="保存"
        onCancel={closeCustomerModal}
        onOk={() => customerForm.submit()}
        open={Boolean(activeCustomerModal)}
        title={activeCustomerModal?.mode === 'edit' ? '编辑客户' : '创建客户'}
      >
        <Form<CustomerFormValues> form={customerForm} layout="vertical" onFinish={handleCustomerFinish}>
          <Form.Item label="客户名称" name="name" rules={[{ required: true, message: '请输入客户名称' }]}>
            <Input />
          </Form.Item>
          <Form.Item label="客户角色" name="customerType" rules={[{ required: true, message: '请选择客户角色' }]}>
            <Select
              options={[
                { label: '最终客户', value: 'end_customer' },
                { label: '渠道', value: 'channel' },
                { label: '销售', value: 'sales' },
              ]}
              onChange={(value) => {
                if (value !== 'end_customer') {
                  customerForm.setFieldValue('parentCustomerId', undefined)
                }
              }}
            />
          </Form.Item>
          <Form.Item noStyle shouldUpdate={(prev, next) => prev.customerType !== next.customerType}>
            {({ getFieldValue }) =>
              getFieldValue('customerType') === 'end_customer' ? (
                <Form.Item label="归属渠道/销售" name="parentCustomerId">
                  <Select
                    allowClear
                    options={ownerCustomers
                      .filter((item) => item.id !== activeCustomerModal?.customer?.id)
                      .map((item) => ({
                        label: `${item.name} / ${customerTypeText[item.customerType]}`,
                        value: item.id,
                      }))}
                    placeholder="未选择时按直销处理"
                  />
                </Form.Item>
              ) : null
            }
          </Form.Item>
          <Form.Item label="联系人" name="contact">
            <Input />
          </Form.Item>
          <Form.Item label="备注" name="note">
            <Input.TextArea rows={3} />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        {...testOnlyModalMotionProps}
        cancelText="取消"
        confirmLoading={createInstanceMutation.isPending || updateInstanceMutation.isPending}
        destroyOnHidden
        okText="保存"
        onCancel={() => setInstanceModal(null)}
        onOk={() => instanceForm.submit()}
        open={Boolean(instanceModal)}
        title={instanceModal?.mode === 'edit' ? '编辑实例' : '创建实例'}
      >
        <Form<InstanceFormValues> form={instanceForm} layout="vertical" onFinish={handleInstanceFinish}>
          <Form.Item label="实例名称" name="name" rules={[{ required: true, message: '请输入实例名称' }]}>
            <Input />
          </Form.Item>
          <Form.Item label="产品" name="productId" rules={[{ required: true, message: '请选择产品' }]}>
            <Select
              loading={productsQuery.isLoading}
              options={products.map((item: ProductRecord) => ({
                label: `${item.name} / ${item.code}`,
                value: item.id,
              }))}
            />
          </Form.Item>
          <Form.Item label="运行环境" name="environment" rules={[{ required: true, message: '请选择运行环境' }]}>
            <Select
              options={[
                { label: '生产', value: 'prod' },
                { label: '预发', value: 'staging' },
                { label: '内部', value: 'internal' },
                { label: '灾备', value: 'dr' },
              ]}
            />
          </Form.Item>
          <Form.Item label="联系人" name="contact">
            <Input />
          </Form.Item>
          <Form.Item label="备注" name="note">
            <Input.TextArea rows={3} />
          </Form.Item>
        </Form>
      </Modal>

      <DangerConfirmDialog
        action="disable_customer"
        confirmKeyword={disableCustomer?.name ?? ''}
        impactText="停用客户后，关联实例不可激活或续租；历史 License 与审计记录仍保留。"
        onCancel={() => setDisableCustomer(null)}
        onConfirm={() =>
          disableCustomer ? disableCustomerMutation.mutateAsync(disableCustomer.id).then(() => undefined) : undefined
        }
        open={Boolean(disableCustomer)}
        targetLabel={disableCustomer?.name}
        title="停用客户"
      />

      <DangerConfirmDialog
        action="disable_instance"
        confirmKeyword={disableInstance?.name ?? ''}
        impactText="停用实例后，实例不可继续激活或续租；历史审计记录仍保留。"
        onCancel={() => setDisableInstance(null)}
        onConfirm={() =>
          disableInstance ? disableInstanceMutation.mutateAsync(disableInstance.id).then(() => undefined) : undefined
        }
        open={Boolean(disableInstance)}
        targetLabel={disableInstance?.name}
        title="停用实例"
      />
    </div>
  )
}
