import { useCallback, useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { Eye, FilterX, GitCompareArrows, RefreshCw, ShieldCheck, Trash2, XCircle } from 'lucide-react'
import { api } from '../api/client'
import type { ChangeSession, MonitoredSystem, Paginated } from '../types'
import { formatDateTime, formatRelative, localInputToIso, shortHash } from '../utils/format'
import { authTone, Badge, changeTypeTone, sessionTone } from '../components/StatusBadge'
import { EmptyState } from '../components/EmptyState'
import { Modal } from '../components/Modal'
import { PageLoading } from '../components/LoadingState'
import { Pagination } from '../components/Pagination'
import { useToast } from '../components/Toast'

export function Changes() {
  const [searchParams] = useSearchParams()
  const requestedSystemId = searchParams.get('system_id') || ''
  const requestedSessionId = searchParams.get('session_id') || ''
  const [items, setItems] = useState<ChangeSession[]>([])
  const [meta, setMeta] = useState<Paginated<ChangeSession>['meta'] | null>(null)
  const [systems, setSystems] = useState<MonitoredSystem[]>([])
  const [loading, setLoading] = useState(true)
  const [systemId, setSystemId] = useState(requestedSystemId)
  const [status, setStatus] = useState('')
  const [authStatus, setAuthStatus] = useState('')
  const [fromDate, setFromDate] = useState('')
  const [toDate, setToDate] = useState('')
  const [page, setPage] = useState(1)
  const [detail, setDetail] = useState<ChangeSession | null>(null)
  const [detailLoading, setDetailLoading] = useState(Boolean(requestedSessionId))
  const [deleting, setDeleting] = useState<ChangeSession | null>(null)
  const [deleteBusy, setDeleteBusy] = useState(false)
  const toast = useToast()

  useEffect(() => {
    api.get<Paginated<MonitoredSystem>>('/systems', { per_page: 100 })
      .then((data) => setSystems(data.items))
      .catch(() => undefined)
  }, [])

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const fromIso = fromDate ? new Date(`${fromDate}T00:00:00`).toISOString() : ''
      const toIso = toDate ? new Date(`${toDate}T23:59:59`).toISOString() : ''
      const data = await api.get<Paginated<ChangeSession>>('/change-sessions', {
        system_id: systemId,
        status,
        authorization_status: authStatus,
        from: fromIso,
        to: toIso,
        page,
        per_page: 15,
      })
      setItems(data.items)
      setMeta(data.meta)
    } catch (err) {
      toast.push((err as Error).message, 'error')
    } finally {
      setLoading(false)
    }
  }, [systemId, status, authStatus, fromDate, toDate, page, toast])

  useEffect(() => { load() }, [load])

  const loadDetailById = useCallback(async (sessionId: number) => {
    if (!Number.isFinite(sessionId)) return
    setDetailLoading(true)
    try {
      const data = await api.get<{ session: ChangeSession }>(`/change-sessions/${sessionId}`)
      setDetail(data.session)
    } catch (err) {
      toast.push((err as Error).message, 'error')
    } finally {
      setDetailLoading(false)
    }
  }, [toast])

  useEffect(() => {
    if (requestedSessionId) {
      void loadDetailById(Number(requestedSessionId))
    }
  }, [requestedSessionId, loadDetailById])

  const openDetail = (session: ChangeSession) => {
    void loadDetailById(session.id)
  }

  const resetFilters = () => {
    setSystemId(''); setStatus(''); setAuthStatus(''); setFromDate(''); setToDate(''); setPage(1)
  }

  const confirmDelete = async () => {
    if (!deleting) return
    setDeleteBusy(true)
    try {
      const result = await api.delete<{ message: string }>(`/change-sessions/${deleting.id}`)
      toast.push(result.message, 'success')
      if (detail?.id === deleting.id) setDetail(null)
      setDeleting(null)
      await load()
    } catch (err) {
      toast.push((err as Error).message, 'error')
    } finally {
      setDeleteBusy(false)
    }
  }

  const detailSystem = detail ? systems.find((item) => item.id === detail.system_id) : null
  const stableChecks = detailSystem?.rule?.stable_checks || 3

  return (
    <div className="page-stack">
      <section className="page-intro">
        <div>
          <div className="intro-kicker"><GitCompareArrows size={14} /> 第三层 · 变更分析</div>
          <h2>将连续文件变化整理为可追溯的变更会话</h2>
          <p>新增、修改、删除均以 SHA256 基线为准；连续多次检测无变化后自动标记“已稳定”，并保留完整前后 Hash。</p>
        </div>
        <div className="intro-actions"><button type="button" className="btn btn-secondary" onClick={() => load()}><RefreshCw size={16} /> 刷新历史</button></div>
      </section>

      <section className="card filter-card">
        <div className="filter-row filter-row-wrap">
          <select value={systemId} onChange={(event) => { setSystemId(event.target.value); setPage(1) }}>
            <option value="">全部业务系统</option>
            {systems.map((system) => <option key={system.id} value={system.id}>{system.name}</option>)}
          </select>
          <select value={authStatus} onChange={(event) => { setAuthStatus(event.target.value); setPage(1) }}>
            <option value="">全部授权状态</option>
            <option value="authorized">已授权</option>
            <option value="unauthorized">疑似未经授权</option>
            <option value="pending">待确认</option>
          </select>
          <select value={status} onChange={(event) => { setStatus(event.target.value); setPage(1) }}>
            <option value="">全部会话状态</option>
            <option value="active">变更中</option>
            <option value="stabilizing">观察中</option>
            <option value="stable">已稳定</option>
          </select>
          <label className="date-field"><span>从</span><input type="date" value={fromDate} onChange={(event) => { setFromDate(event.target.value); setPage(1) }} /></label>
          <label className="date-field"><span>至</span><input type="date" value={toDate} onChange={(event) => { setToDate(event.target.value); setPage(1) }} /></label>
          <button type="button" className="btn btn-ghost btn-sm" onClick={resetFilters}><FilterX size={15} /> 重置</button>
        </div>
      </section>

      <section className="card table-card">
        {loading ? <PageLoading /> : items.length === 0 ? (
          <EmptyState icon={<GitCompareArrows size={26} />} title="暂无符合条件的变更会话" description="检测代理上报与基线不同的文件快照后，会自动生成变更会话并记录每个文件的前后 Hash。" />
        ) : (
          <>
            <div className="table-wrap">
              <table className="data-table">
                <thead><tr><th>变更编号</th><th>业务系统</th><th>服务器</th><th>文件变化</th><th>授权判定</th><th>会话状态</th><th>首次发现</th><th>最后变化</th><th className="th-actions">操作</th></tr></thead>
                <tbody>
                  {items.map((session) => (
                    <tr key={session.id}>
                      <td><strong className="mono">{session.session_code}</strong></td>
                      <td><strong>{session.system_name}</strong></td>
                      <td>{session.server_name || '—'}</td>
                      <td>
                        <div className="change-count-cell">
                          <span className="change-total">{session.change_count} 个文件</span>
                          <span className="mini-count add">+{session.added_count}</span>
                          <span className="mini-count mod">~{session.modified_count}</span>
                          <span className="mini-count del">-{session.deleted_count}</span>
                        </div>
                      </td>
                      <td><Badge tone={authTone(session.authorization_status)} dot>{session.authorization_label}</Badge></td>
                      <td>
                        <div className="cell-primary">
                          <Badge tone={sessionTone(session.status)}>{session.status_label}</Badge>
                          <span className="cell-sub">已连续 {session.stable_run_count} 次无变化</span>
                        </div>
                      </td>
                      <td><div className="cell-primary"><span>{formatRelative(session.started_at)}</span><span className="cell-sub">{formatDateTime(session.started_at)}</span></div></td>
                      <td>{formatDateTime(session.last_change_at)}</td>
                      <td>
                        <div className="row-actions">
                          <button type="button" className="btn btn-sm btn-secondary" onClick={() => openDetail(session)}><Eye size={15} /> 查看明细</button>
                          <button type="button" className="icon-btn danger" onClick={() => setDeleting(session)} title="删除变更历史"><Trash2 size={16} /></button>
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

      <Modal
        open={Boolean(detail) || detailLoading}
        onClose={() => { setDetail(null); setDetailLoading(false) }}
        title={detail ? `变更明细 · ${detail.session_code}` : '变更明细'}
        subtitle={detail ? `${detail.system_name} · ${detail.server_name || '—'}` : undefined}
        size="xl"
      >
        {detailLoading || !detail ? <PageLoading /> : (
          <div className="detail-stack">
            <div className="session-banner">
              <div><span>授权判定</span><Badge tone={authTone(detail.authorization_status)} dot>{detail.authorization_label}</Badge></div>
              <div><span>会话状态</span><Badge tone={sessionTone(detail.status)}>{detail.status_label}</Badge></div>
              <div><span>涉及文件</span><strong>{detail.change_count} 个</strong></div>
              <div><span>稳定进度</span><strong>{detail.stable_run_count} / {stableChecks} 次无变化</strong></div>
              <div><span>首次发现</span><strong>{formatDateTime(detail.started_at, true)}</strong></div>
              <div><span>最后变化</span><strong>{formatDateTime(detail.last_change_at, true)}</strong></div>
            </div>

            <div className="detail-grid">
              <div className="detail-item"><span>新增文件</span><strong className="success-text">+{detail.added_count}</strong></div>
              <div className="detail-item"><span>修改文件</span><strong className="warning-text">~{detail.modified_count}</strong></div>
              <div className="detail-item"><span>删除文件</span><strong className="error-text">-{detail.deleted_count}</strong></div>
              <div className="detail-item"><span>涉及检测批次</span><strong>{detail.scan_count} 次</strong></div>
            </div>

            <div className="detail-section">
              <div className="section-title-row">
                <h3>涉及文件清单</h3>
                <span className="muted">共 {detail.events?.length || 0} 条变化事件</span>
              </div>
              <div className="table-wrap compact-table">
                <table className="data-table event-table">
                  <thead><tr><th>类型</th><th>文件相对路径</th><th>变更前 Hash</th><th>变更后 Hash</th><th>授权判定</th><th>发现时间</th></tr></thead>
                  <tbody>
                    {(detail.events || []).map((event) => (
                      <tr key={event.id}>
                        <td><Badge tone={changeTypeTone(event.change_type)}>{event.change_type_label}</Badge></td>
                        <td><code className="path-code" title={event.relative_path}>{event.relative_path}</code></td>
                        <td><code className="hash-code" title={event.before_sha256 || ''}>{shortHash(event.before_sha256, 14)}</code></td>
                        <td><code className="hash-code" title={event.after_sha256 || ''}>{shortHash(event.after_sha256, 14)}</code></td>
                        <td>
                          <div className="cell-primary">
                            <Badge tone={authTone(event.authorization_status)}>{event.authorization_label}</Badge>
                            {event.approved_change_code && <span className="cell-sub">批准记录：{event.approved_change_code}</span>}
                            {event.authorization_note && <span className="cell-sub cell-note" title={event.authorization_note}>{event.authorization_note}</span>}
                          </div>
                        </td>
                        <td>{formatDateTime(event.detected_at, true)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            {detail.alerts && detail.alerts.length > 0 && (
              <div className="detail-section">
                <h3>关联告警</h3>
                <div className="related-alerts">
                  {detail.alerts.map((alert) => (
                    <div className="related-alert" key={alert.id}>
                      {alert.status === 'resolved' ? <ShieldCheck size={18} className="success-text" /> : <XCircle size={18} className="error-text" />}
                      <div><strong>{alert.alert_code} · {alert.title}</strong><p>{alert.message}</p></div>
                      <Badge tone={alert.status === 'resolved' ? 'success' : alert.status === 'acknowledged' ? 'warning' : 'danger'}>{alert.status_label}</Badge>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </Modal>

      <Modal
        open={Boolean(deleting)}
        onClose={() => setDeleting(null)}
        title="删除变更历史"
        subtitle="删除后不可恢复。"
        size="sm"
        footer={<><button type="button" className="btn btn-ghost" onClick={() => setDeleting(null)}>取消</button><button type="button" className="btn btn-danger" onClick={confirmDelete} disabled={deleteBusy}>{deleteBusy ? '删除中…' : '确认删除'}</button></>}
      >
        <div className="confirm-content">
          <div className="confirm-icon"><Trash2 size={22} /></div>
          <div>
            <p>确定删除变更会话 <strong>{deleting?.session_code}</strong> 吗？</p>
            <p>该变更会话的文件变更事件、关联告警和通知记录会一并删除；扫描快照仍会保留。</p>
          </div>
        </div>
      </Modal>
    </div>
  )
}