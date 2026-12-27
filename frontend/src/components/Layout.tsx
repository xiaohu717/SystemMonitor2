import { useEffect, useState } from 'react'
import { NavLink, Outlet, useLocation } from 'react-router-dom'
import {
  Activity,
  BellRing,
  Boxes,
  ClipboardCheck,
  GitCompareArrows,
  LayoutDashboard,
  Menu,
  ScrollText,
  Send,
  Server,
  ShieldAlert,
  SlidersHorizontal,
  X,
} from 'lucide-react'
import { api } from '../api/client'
import { LanguageSwitcher } from './LanguageSwitcher'
import { useI18n } from '../i18n/I18nProvider'

const NAV_GROUPS = [
  {
    label: '资产与监控',
    items: [
      { to: '/', label: '监控总览', icon: LayoutDashboard, end: true },
      { to: '/systems', label: '业务系统', icon: Boxes },
      { to: '/servers', label: '服务器管理', icon: Server },
      { to: '/rules', label: '监控规则', icon: SlidersHorizontal },
    ],
  },
  {
    label: '变更与合规',
    items: [
      { to: '/changes', label: '变更历史', icon: GitCompareArrows },
      { to: '/approvals', label: '批准记录', icon: ClipboardCheck },
      { to: '/alerts', label: '告警中心', icon: ShieldAlert },
    ],
  },
  {
    label: '通知',
    items: [
      { to: '/notifications', label: '通知记录', icon: Send },
    ],
  },
  {
    label: '系统管理',
    items: [
      { to: '/logs', label: '日志管理', icon: ScrollText },
    ],
  },
]

const PAGE_META: Record<string, { title: string; eyebrow: string }> = {
  '/': { title: '监控总览', eyebrow: 'Dashboard' },
  '/systems': { title: '业务系统', eyebrow: 'Systems' },
  '/servers': { title: '服务器管理', eyebrow: 'Servers' },
  '/rules': { title: '监控规则', eyebrow: 'Monitor Rules' },
  '/changes': { title: '变更历史', eyebrow: 'Change Sessions' },
  '/approvals': { title: '批准记录', eyebrow: 'Approved Changes' },
  '/alerts': { title: '告警中心', eyebrow: 'Alerts & Response' },
  '/notifications': { title: '通知记录', eyebrow: 'Notification Logs' },
  '/logs': { title: '日志管理', eyebrow: 'Operation Logs' },
}

function resolveMeta(pathname: string) {
  if (PAGE_META[pathname]) return PAGE_META[pathname]
  const key = Object.keys(PAGE_META).find((item) => item !== '/' && pathname.startsWith(item))
  return key ? PAGE_META[key] : PAGE_META['/']
}

export function Layout() {
  const location = useLocation()
  const { locale } = useI18n()
  const [mobileOpen, setMobileOpen] = useState(false)
  const [online, setOnline] = useState<boolean | null>(null)
  const meta = resolveMeta(location.pathname)

  useEffect(() => {
    setMobileOpen(false)
  }, [location.pathname])

  useEffect(() => {
    let active = true
    const check = async () => {
      try {
        await api.get('/health')
        if (active) setOnline(true)
      } catch {
        if (active) setOnline(false)
      }
    }
    check()
    const timer = window.setInterval(check, 30000)
    return () => {
      active = false
      window.clearInterval(timer)
    }
  }, [])

  const dateLocale = locale === 'zh-CN' ? 'zh-CN' : locale === 'hi' ? 'hi-IN' : 'en-US'
  const today = new Intl.DateTimeFormat(dateLocale, {
    year: 'numeric',
    month: 'long',
    day: 'numeric',
    weekday: 'short',
  }).format(new Date())

  return (
    <div className="app-shell">
      {mobileOpen && <div className="sidebar-scrim" onClick={() => setMobileOpen(false)} />}
      <aside className={`sidebar ${mobileOpen ? 'sidebar-open' : ''}`}>
        <div className="brand">
          <div className="brand-mark"><Activity size={22} strokeWidth={2.4} /></div>
          <div>
            <strong>SystemMonitor</strong>
            <span>系统更新监控平台</span>
          </div>
          <button type="button" className="mobile-close" onClick={() => setMobileOpen(false)} aria-label="关闭导航">
            <X size={20} />
          </button>
        </div>

        <nav className="side-nav" aria-label="主导航">
          {NAV_GROUPS.map((group) => (
            <div className="nav-group" key={group.label}>
              <div className="nav-group-label">{group.label}</div>
              {group.items.map((item) => {
                const Icon = item.icon
                return (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    end={item.end}
                    className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`}
                  >
                    <Icon size={18} strokeWidth={1.9} />
                    <span>{item.label}</span>
                  </NavLink>
                )
              })}
            </div>
          ))}
        </nav>

        <div className="sidebar-footer">
          <div className="side-status-card">
            <div className="side-status-head">
              <span className={`service-dot ${online === false ? 'offline' : ''}`} />
              <strong>{online === false ? 'API 服务离线' : '监控服务运行中'}</strong>
            </div>
            <p>Agent 定时读取服务端规则，扫描结果写入 Greenplum。</p>
            <div className="side-version">v1.0.0 · 4 层检测链路</div>
          </div>
        </div>
      </aside>

      <div className="content-shell">
        <header className="topbar">
          <div className="topbar-left">
            <button type="button" className="menu-btn" onClick={() => setMobileOpen(true)} aria-label="打开导航">
              <Menu size={21} />
            </button>
            <div>
              <span className="topbar-eyebrow">{meta.eyebrow}</span>
              <h1>{meta.title}</h1>
            </div>
          </div>
          <div className="topbar-right">
            <LanguageSwitcher />
            <div className="topbar-date">{today}</div>
            <div className={`health-pill ${online === false ? 'offline' : ''}`}>
              <span className="pulse-dot" />
              {online === false ? '服务离线' : '实时监控'}
            </div>
          </div>
        </header>
        <main className="page-content">
          <Outlet />
        </main>
      </div>
    </div>
  )
}