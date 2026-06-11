import type { ReactNode } from 'react'
import {
  Activity,
  ClipboardList,
  FileKey2,
  HeartPulse,
  KeyRound,
  LayoutDashboard,
  Package,
  PackageOpen,
  Settings,
  ShieldCheck,
  Users,
} from 'lucide-react'

/** 左侧导航项定义。 */
export interface OpsMenuItem {
  key: string
  label: string
  icon: ReactNode
  path?: string
  children?: OpsMenuItem[]
}

/** 页面标题区主操作按钮定义。 */
export interface PageAction {
  label: string
  path: string
  primary?: boolean
}

/** 路由元信息，用于面包屑、标题区和导航高亮。 */
export interface RouteMeta {
  path: string
  navKey: string
  title: string
  description: string
  breadcrumbs: Array<{ label: string; path?: string }>
  actions?: PageAction[]
}

/** OPS 单管理员后台的信息架构，追溯 UI 设计文档 3.1。 */
export const navItems: OpsMenuItem[] = [
  { key: 'overview', label: '运营总览', icon: <LayoutDashboard size={20} />, path: '/overview' },
  { key: 'products', label: '产品管理', icon: <Package size={20} />, path: '/products' },
  {
    key: 'customers',
    label: '客户实例',
    icon: <Users size={20} />,
    path: '/customers',
    children: [
      { key: 'customers.list', label: '客户列表', icon: <Users size={18} />, path: '/customers' },
      { key: 'instances.detail', label: '实例详情', icon: <Activity size={18} />, path: '/instances/inst_cmb_prod' },
    ],
  },
  {
    key: 'licenses',
    label: 'License',
    icon: <KeyRound size={20} />,
    path: '/licenses',
    children: [
      { key: 'licenses.list', label: 'License 列表', icon: <FileKey2 size={18} />, path: '/licenses' },
      { key: 'licenses.issue', label: '在线签发', icon: <ShieldCheck size={18} />, path: '/licenses/issue' },
      { key: 'licenses.offline', label: '离线签发', icon: <FileKey2 size={18} />, path: '/licenses/offline-issue' },
    ],
  },
  {
    key: 'versions',
    label: '版本发布',
    icon: <PackageOpen size={20} />,
    path: '/versions',
    children: [
      { key: 'versions.list', label: '版本列表', icon: <PackageOpen size={18} />, path: '/versions' },
      { key: 'versions.create', label: '创建版本', icon: <PackageOpen size={18} />, path: '/versions/create' },
    ],
  },
  { key: 'audits', label: '审计日志', icon: <ClipboardList size={20} />, path: '/audits' },
  {
    key: 'system',
    label: '系统',
    icon: <Settings size={20} />,
    path: '/health',
    children: [
      { key: 'system.health', label: '服务健康', icon: <HeartPulse size={18} />, path: '/health' },
      { key: 'system.security', label: '管理员安全', icon: <ShieldCheck size={18} />, path: '/security' },
    ],
  },
]

/** 页面标题元信息，覆盖 P10-P13 路由占位页。 */
export const routeMetas: RouteMeta[] = [
  {
    path: '/overview',
    navKey: 'overview',
    title: '运营总览',
    description: '服务健康、授权状态、待处理事项与近期审计的统一概览',
    breadcrumbs: [{ label: 'OPS 控制台', path: '/overview' }, { label: '运营总览' }],
    actions: [{ label: '签发 License', path: '/licenses/issue', primary: true }],
  },
  {
    path: '/customers',
    navKey: 'customers.list',
    title: '客户与实例',
    description: '维护客户与部署实例台账，支撑 License 签发与升级资格判断',
    breadcrumbs: [{ label: 'OPS 控制台', path: '/overview' }, { label: '客户实例' }],
    actions: [{ label: '创建客户', path: '/customers?action=create', primary: true }],
  },
  {
    path: '/products',
    navKey: 'products',
    title: '产品管理',
    description: '维护产品主数据，作为客户实例、License 签发与版本发布的隔离维度',
    breadcrumbs: [{ label: 'OPS 控制台', path: '/overview' }, { label: '产品管理' }],
    actions: [{ label: '创建产品', path: '/products?action=create', primary: true }],
  },
  {
    path: '/instances/:instanceId',
    navKey: 'instances.detail',
    title: '实例详情',
    description: '查看实例心跳、机器指纹摘要、当前 License、租约与凭据状态',
    breadcrumbs: [
      { label: 'OPS 控制台', path: '/overview' },
      { label: '客户实例', path: '/customers' },
      { label: '实例详情' },
    ],
    actions: [{ label: '签发 License', path: '/licenses/issue', primary: true }],
  },
  {
    path: '/licenses',
    navKey: 'licenses.list',
    title: 'License 管理',
    description: '管理已签发 License 的状态、租约与吊销操作',
    breadcrumbs: [{ label: 'OPS 控制台', path: '/overview' }, { label: 'License 管理' }],
    actions: [
      { label: '在线签发', path: '/licenses/issue', primary: true },
      { label: '离线签发', path: '/licenses/offline-issue' },
    ],
  },
  {
    path: '/licenses/issue',
    navKey: 'licenses.issue',
    title: '在线签发',
    description: '为已登记且联网的客户实例签发 License',
    breadcrumbs: [
      { label: 'OPS 控制台', path: '/overview' },
      { label: 'License 管理', path: '/licenses' },
      { label: '在线签发' },
    ],
  },
  {
    path: '/licenses/offline-issue',
    navKey: 'licenses.offline',
    title: '离线签发',
    description: '导入机器码并生成可离线交付的签名 License 文件',
    breadcrumbs: [
      { label: 'OPS 控制台', path: '/overview' },
      { label: 'License 管理', path: '/licenses' },
      { label: '离线签发' },
    ],
  },
  {
    path: '/versions',
    navKey: 'versions.list',
    title: '版本发布',
    description: '管理 MerqFin 发布版本与升级包，生成可信升级元数据',
    breadcrumbs: [{ label: 'OPS 控制台', path: '/overview' }, { label: '版本发布' }],
    actions: [{ label: '创建版本', path: '/versions/create', primary: true }],
  },
  {
    path: '/versions/create',
    navKey: 'versions.create',
    title: '创建版本',
    description: '登记版本号、兼容范围与升级资格后上传升级包',
    breadcrumbs: [
      { label: 'OPS 控制台', path: '/overview' },
      { label: '版本发布', path: '/versions' },
      { label: '创建版本' },
    ],
  },
  {
    path: '/audits',
    navKey: 'audits',
    title: '审计日志',
    description: '按客户、实例、操作类型和结果检索只读审计记录',
    breadcrumbs: [{ label: 'OPS 控制台', path: '/overview' }, { label: '审计日志' }],
  },
  {
    path: '/health',
    navKey: 'system.health',
    title: '服务健康',
    description: '查看数据库、存储、KeyStore 与近期失败审计状态',
    breadcrumbs: [{ label: 'OPS 控制台', path: '/overview' }, { label: '系统' }, { label: '服务健康' }],
  },
  {
    path: '/security',
    navKey: 'system.security',
    title: '管理员安全',
    description: '管理单管理员密码与当前会话状态',
    breadcrumbs: [{ label: 'OPS 控制台', path: '/overview' }, { label: '系统' }, { label: '管理员安全' }],
  },
]
