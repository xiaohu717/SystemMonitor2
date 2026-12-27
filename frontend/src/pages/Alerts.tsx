import { useCallback, useEffect, useState } from 'react'
import { BellRing, CheckCheck, Eye, RefreshCw, Send, ShieldAlert, XCircle } from 'lucide-react'
import { useSearchParams } from 'react-router-dom'
import { api } from '../api/client'
import type { Alert, MonitoredSystem, NotificationRecord, Paginated } from '../types'
import { formatDateTime, formatRelative } from '../utils/format'
import { alertStatusTone, Badge, notificationTone, severityTone } from '../components/StatusBadge'
import { EmptyState } from '../components/EmptyState'
import { Modal } from '../components/Modal'
import { PageLoading } from '../components/LoadingState'
import { Pagination } from '../components/Pagination'
import { useToast } from '../components/Toast'

interface HandleForm {
  mode: 'acknowledge' | 'resolve'
  alert: Alert
}

export function Alerts() {
  const [searchParams] = useSearchParams()
  const [items, setItems] = useState<Alert[]>([])
  const [meta, setMeta] = useState<Paginated<Alert>['meta'] | null>(null)
  const [systems, setSystems] = useState<MonitoredSystem[]>([])
  const [loading, setLoading] = useState(true)
  const [statusFilter, setStatusFilter] = useState('')
  const [typeFilter, setTypeFilter] = useState(searchParams.get('alert_type') || '')
  const [systemFilter, setSystemFilter] = useState('')
  const [page, setPage] = useState(1)
  const [detail, setDetail] = useState<Alert | null>(null)
  const [detailLoading, setDetailLoading] = useState(false)
  const [handling, setHandling] = useState<HandleForm | null>(null)
  const [handledBy, setHandledBy] = useState('')
  const [note, setNote] = useState('')
  const [handleBusy, setHandleBusy] = useState(false)
  const [notifyingId, setNotifyingId] = useState<number | null>(null)
  const toast = useToast()

  useEffect(() => {
    api.get<Paginated<MonitoredSystem>>('/systems', { per_page: 100 }).then((data) => setSystems(data.items)).catch(() => undefined)
  }, [])

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const data = await api.get<Paginated<Alert>>('/alerts', {
        status: statusFilter, alert_type: typeFilter, system_id: systemFilter, page, per_page: 15,
      })
      setItems(data.items)
      setMeta(data.meta)
    } catch (err) {
      toast.push((err as Error).message, 'error')
    } finally {
      setLoading(false)
    }
  }, [statusFilter, typeFilter, systemFilter, page, toast])

  useEffect(() => { load() }, [load])

  const openDetail = async (alert: Alert) => {
    setDetailLoading(true)
    try {
      const data = await api.get<{ alert: Alert }>(`/alerts/${alert.id}`)
      setDetail(data.alert)
    } catch (err) {
      toast.push((err as Error).message, 'error')
    } finally {
      setDetailLoading(false)
    }
  }

  const openHandle = (alert: Alert, mode: HandleForm['mode']) => {
    setHandling({ alert, mode })
    setHandledBy(alert.handled_by || '')
    setNote(alert.handle_note || '')
  }

  const submitHandle = async () => {
    if (!handling) return
    setHandleBusy(true)
    try {
      const result = await api.post<{ alert: Alert; message: string }>(`/alerts/${handling.alert.id}/${handling.mode}`, { handled_by: handledBy, note })
      toast.push(result.message, 'success')
      setHandling(null)
      await load()
    } catch (err) {
      toast.push((err as Error).message, 'error')
    } finally {
      setHandleBusy(false)
    }
  }

  const resend = async (alert: Alert) => {
    setNotifyingId(alert.id)
    try {
      const result = await api.post<{ notifications: NotificationRecord[]; message: string }>(`/alerts/${alert.id}/notify`)
      const sent = result.notifications.filter((item) => item.status === 'sent').length
      const failed = result.notifications.filter((item) => item.status === 'failed').length
      const skipped = result.notifications.filter((item) => item.status === 'skipped').length
      toast.push(`通知已执行：成功 ${sent}，失败 ${failed}，未配置 ${skipped}`, failed ? 'error' : skipped ? 'warning' : 'success')
      await load()
    } catch (err) {
      toast.push((err as Error).message, 'error')
    } finally {
      setNotifyingId(null)
    }
  }

  return (
    <div className="page-stack">
      <section className="page-intro">
        <div>
          <div className="intro-kicker"><ShieldAlert size={14} /> 第四层 · 异常响应</div>
          <h2>集中处理疑似未授权变更与检测失败告警</h2>
          <p>未匹配有效批准记录的变更自动生成高优先级告警；处理过程支持确认、解决并保留责任人与处理说明。</p>
        </div>
        <div className="intro-actions"><button type="button" className="btn btn-secondary" onClick={() => load()}><RefreshCw size={16} /> 刷新告警</button></div>
      </section>

      <section className="card filter-card">
        <div className="filter-row filter-row-wrap">
          <select value={statusFilter} onChange={(event) => { setStatusFilter(event.target.value); setPage(1) }}><option value="">全部处理状态</option><option value="open">待处理</option><option value="acknowledged">已确认</option><option value="resolved">已解决</option></select>
          <select value={typeFilter} onChange={(event) => { setTypeFilter(event.target.value); setPage(1) }}><option value="">全部告警类型</option><option value="unauthorized_change">疑似未经授权变更</option><option value="pending_confirmation">变更待确认</option><option value="detection_failed">检测失败</option></select>
          <select value={systemFilter} onChange={(event) => { setSystemFilter(event.target.value); setPage(1) }}><option value="">全部业务系统</option>{systems.map((system) => <option key={system.id} value={system.id}>{system.name}</option>)}</select>
        </div>
      </section>

      <section className="card table-card">
        {loading ? <PageLoading /> : items.length === 0 ? (
          <EmptyState icon={<BellRing size={26} />} title="没有符合条件的告警" description="系统运行平稳。检测到无法匹配批准记录的变更或目录扫描失败时，会自动在此生成告警。" />
        ) : (
          <>
            <div className="table-wrap">
              <table className="data-table">
                <thead><tr><th>告警编号</th><th>级别</th><th>告警类型</th><th>业务系统</th><th>告警内容</th><th>通知</th><th>处理状态</th><th>发现时间</th><th className="th-actions">操作</th></tr></thead>
                <tbody>
                  {items.map((alert) => (
                    <tr key={alert.id} className={alert.status === 'open' ? 'row-alert-open' : ''}>
                      <td><strong className="mono">{alert.alert_code}</strong>{alert.session_code && <div className="cell-sub mono">{alert.session_code}</div>}</td>
                      <td><Badge tone={severityTone(alert.severity)} dot>{alert.severity_label}</Badge></td>
                      <td>{alert.alert_type_label}</td>
                      <td><div className="cell-primary"><strong>{alert.system_name}</strong><span className="cell-sub">{alert.server_name || '—'}</span></div></td>
                      <td><div className="alert-message-cell" title={alert.message}>{alert.message}</div></td>
                      <td>{alert.notification_count} 条</td>
                      <td><Badge tone={alertStatusTone(alert.status)} dot>{alert.status_label}</Badge></td>
                      <td><div className="cell-primary"><span>{formatRelative(alert.created_at)}</span><span className="cell-sub">{formatDateTime(alert.created_at)}</span></div></td>
                      <td>
                        <div className="row-actions">
                          <button type="button" className="icon-btn" onClick={() => openDetail(alert)} title="查看详情"><Eye size={16} /></button>
                          {alert.status === 'open' && <button type="button" className="btn btn-sm btn-ghost" onClick={() => openHandle(alert, 'acknowledge')} title="确认告警"><CheckCheck size={15} /> 确认</button>}
                          {alert.status !== 'resolved' && <button type="button" className="btn btn-sm btn-ghost" onClick={() => openHandle(alert, 'resolve')} title="解决告警"><XCircle size={15} /> 解决</button>}
                          <button type="button" className="icon-btn" onClick={() => resend(alert)} disabled={notifyingId === alert.id} title="重新发送通知"><Send size={15} className={notifyingId === alert.id ? 'pulse' : ''} /></button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {meta && <Pagination meta={meta} onPage={setPage} />}
          </>
        )}
      </section>

      <Modal open={Boolean(handling)} onClose={() => setHandling(null)} title={handling?.mode === 'acknowledge' ? '确认告警' : '解决告警'} subtitle={handling ? `${handling.alert.alert_code} · ${handling.alert.title}` : undefined} size="md" footer={<><button type="button" className="btn btn-ghost" onClick={() => setHandling(null)}>取消</button><button type="button" className="btn btn-primary" onClick={submitHandle} disabled={handleBusy}>{handleBusy ? '提交中…' : handling?.mode === 'acknowledge' ? '确认已收到' : '标记为已解决'}</button></>}>
        <div className="form-stack">
          <div className="inline-alert inline-alert-warning"><ShieldAlert size={18} /><span>{handling?.alert.message}</span></div>
          <label className="field"><span>处理人</span><input value={handledBy} onChange={(event) => setHandledBy(event.target.value)} placeholder="例如 安全值班员 / 运维负责人" /></label>
          <label className="field"><span>处理说明</span><textarea rows={4} value={note} onChange={(event) => setNote(event.target.value)} placeholder={handling?.mode === 'acknowledge' ? '记录初步核查方向，例如：正在联系发布负责人确认' : '记录核查结论与修复措施'} /></label>
        </div>
      </Modal>

      <Modal open={Boolean(detail) || detailLoading} onClose={() => { setDetail(null); setDetailLoading(false) }} title={detail ? `${detail.alert_code} · 告警详情` : '告警详情'} subtitle={detail ? `${detail.system_name} · ${detail.alert_type_label}` : undefined} size="lg">
        {detailLoading || !detail ? <PageLoading /> : (
          <div className="detail-stack">
            <div className="session-banner">
              <div><span>处理状态</span><Badge tone={alertStatusTone(detail.status)} dot>{detail.status_label}</Badge></div>
              <div><span>告警级别</span><Badge tone={severityTone(detail.severity)}>{detail.severity_label}</Badge></div>
              <div><span>业务系统</span><strong>{detail.system_name}</strong></div>
              <div><span>关联会话</span><strong>{detail.session_code || '—'}</strong></div>
              <div><span>发现时间</span><strong>{formatDateTime(detail.created_at, true)}</strong></div>
              <div><span>处理人</span><strong>{detail.handled_by || '未分配'}</strong></div>
            </div>
            <div className="detail-section"><h3>告警说明</h3><p className="detail-paragraph">{detail.message}</p>{detail.handle_note && <div className="inline-alert inline-alert-info"><span>处理记录：{detail.handle_note}</span></div>}</div>
            <div className="detail-section">
              <div className="section-title-row"><h3>通知发送记录</h3><span className="muted">共 {detail.notifications?.length || 0} 条</span></div>
              {!detail.notifications?.length ? <p className="muted">尚未生成通知记录</p> : (
                <div className="notification-list">
                  {detail.notifications.map((record) => (
                    <div className="notification-row" key={record.id}>
                      <Badge tone={record.channel === 'email' ? 'info' : 'violet'}>{record.channel_label}</Badge>
                      <div className="notification-main"><strong>{record.recipient || '未配置收件人'}</strong><span>{record.subject}</span>{record.error_message && <span className="error-text">{record.error_message}</span>}</div>
                      <div className="notification-side"><Badge tone={notificationTone(record.status)}>{record.status_label}</Badge><span>{formatDateTime(record.created_at, true)}</span></div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}
      </Modal>
    </div>
  )
}