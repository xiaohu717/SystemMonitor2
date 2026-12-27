import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import {
  Activity,
  ArrowRight,
  BellRing,
  Boxes,
  CheckCircle2,
  CircleX,
  Clock3,
  GitCompareArrows,
  RefreshCw,
  Server,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
} from 'lucide-react'
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api } from '../api/client'
import type { DashboardSummary } from '../types'
import { formatRelative, formatShortDate, shortHash } from '../utils/format'
import { alertStatusTone, Badge } from '../components/StatusBadge'
import { EmptyState } from '../components/EmptyState'
import { PageLoading } from '../components/LoadingState'
import { useToast } from '../components/Toast'

function StatCard({ label, value, hint, icon, tone, onClick }: {
  label: string
  value: number | string
  hint: string
  icon: React.ReactNode
  tone: string
  onClick?: () => void
}) {
  return (
    <button type="button" className={`stat-card stat-${tone}`} onClick={onClick}>
      <div className="stat-top">
        <span>{label}</span>
        <span className="stat-icon">{icon}</span>
      </div>
      <div className="stat-value">{value}</div>
      <div className="stat-hint">{hint}</div>
    </button>
  )
}

export function Dashboard() {
  const [data, setData] = useState<DashboardSummary | null>(null)
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [error, setError] = useState('')
  const [updatedAt, setUpdatedAt] = useState('')
  const navigate = useNavigate()
  const toast = useToast()

  const load = useCallback(async (showSpinner = false) => {
    if (showSpinner) setRefreshing(true)
    try {
      const result = await api.get<DashboardSummary>('/dashboard/summary')
      setData(result)
      setError('')
      setUpdatedAt(new Date().toISOString())
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setLoading(false)
      setRefreshing(false)
    }
  }, [])

  useEffect(() => {
    load()
    const timer = window.setInterval(() => load(), 60000)
    return () => window.clearInterval(timer)
  }, [load])

  const handleRefresh = async () => {
    await load(true)
    toast.push('监控总览已刷新', 'success')
  }

  if (loading) return <PageLoading label="正在加载监控态势…" />
  if (error && !data) {
    return (
      <div className="inline-alert inline-alert-danger">
        <CircleX size={18} />
        <span>{error}</span>
        <button type="button" className="btn btn-sm btn-ghost" onClick={() => load(true)}>重试</button>
      </div>
    )
  }
  if (!data) return null

  const { counts } = data
  const activeAlerts = data.recent_alerts.filter((item) => item.status !== 'resolved').slice(0, 5)
  const displayAlerts = activeAlerts.length > 0 ? activeAlerts : data.recent_alerts.slice(0, 5)

  return (
    <div className="page-stack">
      <section className="page-intro">
        <div>
          <div className="intro-kicker"><Sparkles size={14} /> 部署完整性实时态势</div>
          <h2>掌握每一台服务器上的文件变化</h2>
          <p>从检测代理上报、SHA256 基线比对到变更会话与未授权告警，全链路状态集中呈现。</p>
        </div>
        <div className="intro-actions">
          <div className="updated-note">最近刷新：{formatShortDate(updatedAt)}{updatedAt ? `:${String(new Date(updatedAt).getSeconds()).padStart(2, '0')}` : ''}</div>
          <button type="button" className="btn btn-secondary" onClick={handleRefresh} disabled={refreshing}>
            <RefreshCw size={16} className={refreshing ? 'spin' : ''} /> 刷新数据
          </button>
        </div>
      </section>

      {error && <div className="inline-alert inline-alert-warning"><ShieldAlert size={17} /><span>{error}</span></div>}

      <section className="stats-grid">
        <StatCard label="已登记系统" value={counts.total_systems} hint={`共 ${counts.total_servers} 台服务器`} icon={<Boxes size={20} />} tone="blue" onClick={() => navigate('/systems')} />
        <StatCard label="已启用监控" value={counts.enabled_systems} hint={`${counts.total_systems ? Math.round((counts.enabled_systems / counts.total_systems) * 100) : 0}% 系统纳入检测`} icon={<Activity size={20} />} tone="violet" onClick={() => navigate('/rules')} />
        <StatCard label="检测正常" value={counts.normal_systems} hint="最近检测成功且无未稳定变更" icon={<ShieldCheck size={20} />} tone="green" onClick={() => navigate('/systems')} />
        <StatCard label="发生文件变化" value={counts.changed_systems} hint="处于变更中或观察期的系统" icon={<GitCompareArrows size={20} />} tone="amber" onClick={() => navigate('/changes')} />
        <StatCard label="疑似未授权" value={counts.unauthorized_systems} hint={`${counts.open_alerts} 条未处理告警`} icon={<ShieldAlert size={20} />} tone="red" onClick={() => navigate('/alerts')} />
        <StatCard label="检测失败" value={counts.failed_systems} hint="目录不可访问或代理上报失败" icon={<CircleX size={20} />} tone="slate" onClick={() => navigate('/alerts?alert_type=detection_failed')} />
      </section>

      <section className="dashboard-grid">
        <div className="card chart-card">
          <div className="card-head">
            <div>
              <h3>近 14 天变更趋势</h3>
              <p>按变更会话首次发现日期统计，对比全部变更与未授权告警</p>
            </div>
            <div className="chart-legend">
              <span><i className="legend-dot blue" />变更会话</span>
              <span><i className="legend-dot red" />未授权告警</span>
            </div>
          </div>
          <div className="chart-wrap">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={data.trend} margin={{ top: 10, right: 8, left: -22, bottom: 0 }}>
                <defs>
                  <linearGradient id="changesFill" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="#2563eb" stopOpacity={0.28} />
                    <stop offset="100%" stopColor="#2563eb" stopOpacity={0.02} />
                  </linearGradient>
                  <linearGradient id="unauthorizedFill" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="#dc2626" stopOpacity={0.24} />
                    <stop offset="100%" stopColor="#dc2626" stopOpacity={0.02} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="4 4" vertical={false} stroke="#e8edf5" />
                <XAxis dataKey="date" tickFormatter={(value) => String(value).slice(5)} tick={{ fontSize: 11, fill: '#94a3b8' }} axisLine={false} tickLine={false} minTickGap={18} />
                <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: '#94a3b8' }} axisLine={false} tickLine={false} />
                <Tooltip
                  labelFormatter={(label) => `日期：${label}`}
                  contentStyle={{ borderRadius: 12, border: '1px solid #e2e8f0', boxShadow: '0 12px 30px rgba(15,23,42,.12)', fontSize: 12 }}
                />
                <Area type="monotone" dataKey="changes" name="变更会话" stroke="#2563eb" strokeWidth={2.4} fill="url(#changesFill)" activeDot={{ r: 4 }} />
                <Area type="monotone" dataKey="unauthorized" name="未授权告警" stroke="#dc2626" strokeWidth={2.2} fill="url(#unauthorizedFill)" activeDot={{ r: 4 }} />
              </AreaChart>
            </ResponsiveContainer>
          </div>
          <div className="chart-footer">
            <span><Clock3 size={14} /> 最近一次检测：{formatRelative(data.latest_scan_at)}</span>
            <span><GitCompareArrows size={14} /> 最近一次变更：{formatRelative(data.latest_change_at)}</span>
          </div>
        </div>

        <div className="card alerts-card">
          <div className="card-head">
            <div>
              <h3>{activeAlerts.length > 0 ? '待处理告警' : '最近告警记录'}</h3>
              <p>{activeAlerts.length > 0 ? `${counts.open_alerts} 条告警需要关注` : '当前没有待处理告警'}</p>
            </div>
            <Link to="/alerts" className="text-link">全部告警 <ArrowRight size={14} /></Link>
          </div>
          {displayAlerts.length === 0 ? (
            <EmptyState icon={<BellRing size={24} />} title="暂无告警" description="检测代理上报变更后，未授权或失败事件会出现在这里。" />
          ) : (
            <div className="alert-list">
              {displayAlerts.map((alert) => (
                <Link to="/alerts" className={`alert-row alert-${alert.severity}`} key={alert.id}>
                  <span className="alert-severity-dot" />
                  <div className="alert-row-main">
                    <div className="alert-row-title">{alert.title}</div>
                    <div className="alert-row-meta">
                      <span>{alert.alert_code}</span>
                      <span>{formatRelative(alert.created_at)}</span>
                    </div>
                  </div>
                  <Badge tone={alertStatusTone(alert.status)}>{alert.status_label}</Badge>
                </Link>
              ))}
            </div>
          )}
          <div className="channel-strip">
            <div className="channel-strip-title">通知通道</div>
            <Badge tone={data.channels.email.configured ? 'success' : 'neutral'} dot>
              Email {data.channels.email.configured ? '已配置' : '未配置'}
            </Badge>
            <Badge tone={data.channels.teams.configured ? 'success' : 'neutral'} dot>
              Teams {data.channels.teams.configured ? '已配置' : '未配置'}
            </Badge>
            <Link to="/notifications" className="text-link compact">管理 <ArrowRight size={13} /></Link>
          </div>
        </div>
      </section>

      <section className="card table-card">
        <div className="card-head">
          <div>
            <h3>业务系统监控状态</h3>
            <p>按风险优先级排序，快速定位异常系统与在线检测代理</p>
          </div>
          <Link to="/systems" className="btn btn-secondary btn-sm">管理业务系统 <ArrowRight size={14} /></Link>
        </div>
        {data.systems.length === 0 ? (
          <EmptyState
            icon={<Server size={26} />}
            title="还没有纳入监控的业务系统"
            description="先登记服务器与业务系统，再开启监控规则并部署检测代理。"
            action={<Link to="/systems" className="btn btn-primary">新增业务系统</Link>}
          />
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>业务系统</th>
                  <th>监控状态</th>
                  <th>部署服务器</th>
                  <th>负责人</th>
                  <th>部署路径</th>
                  <th>检测频率</th>
                  <th>最近检测</th>
                  <th>Agent</th>
                </tr>
              </thead>
              <tbody>
                {data.systems.map((system) => (
                  <tr key={system.id}>
                    <td>
                      <div className="cell-primary">
                        <Link to="/systems" className="table-link">{system.name}</Link>
                        <span className="cell-sub">{system.environment_label}</span>
                      </div>
                    </td>
                    <td><Badge tone={system.monitor_status.tone} dot>{system.monitor_status.label}</Badge></td>
                    <td>
                      <div className="cell-primary">
                        <span>{system.server?.name || '—'}</span>
                        <span className="cell-sub mono">{system.server?.ip_address || '—'}</span>
                      </div>
                    </td>
                    <td>{system.owner}</td>
                    <td><code className="path-code" title={system.deployment_path}>{system.deployment_path}</code></td>
                    <td>{system.rule?.enabled ? `${Math.round(system.rule.interval_seconds / 60) || 1} 分钟` : '未启用'}</td>
                    <td>
                      <div className="cell-primary">
                        <span>{formatRelative(system.last_scan_at)}</span>
                        <span className="cell-sub mono" title={system.latest_fingerprint || ''}>{shortHash(system.latest_fingerprint, 10)}</span>
                      </div>
                    </td>
                    <td>
                      {system.agent.installed ? (
                        <Badge tone={system.agent.online ? (system.agent.update_available ? 'warning' : 'success') : 'neutral'} dot>
                          {system.agent.online ? (system.agent.update_available ? `待升级 ${system.agent.version}` : `在线 ${system.agent.version}`) : '离线'}
                        </Badge>
                      ) : (
                        <Badge tone="neutral">未安装</Badge>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  )
}