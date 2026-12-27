import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { ClipboardCheck, Pencil, Plus, RefreshCw, ShieldOff } from 'lucide-react'
import { api } from '../api/client'
import type { ApprovedChange, MonitoredSystem, Paginated } from '../types'
import { formatDateTime, localInputToIso, toLocalInput } from '../utils/format'
import { approvalTone, Badge } from '../components/StatusBadge'
import { EmptyState } from '../components/EmptyState'
import { Modal } from '../components/Modal'
import { PageLoading } from '../components/LoadingState'
import { Pagination } from '../components/Pagination'
import { useToast } from '../components/Toast'

interface ApprovalForm {
  system_id: string
  title: string
  ticket_no: string
  approved_by: string
  starts_at: string
  expires_at: string
  description: string
}

function defaultForm(systemId = ''): ApprovalForm {
  const start = new Date()
  const end = new Date(start.getTime() + 86400000)
  return {
    system_id: systemId,
    title: '',
    ticket_no: '',
    approved_by: '',
    starts_at: toLocalInput(start),
    expires_at: toLocalInput(end),
    description: '',
  }
}

export function Approvals() {
  const [items, setItems] = useState<ApprovedChange[]>([])
  const [meta, setMeta] = useState<Paginated<ApprovedChange>['meta'] | null>(null)
  const [systems, setSystems] = useState<MonitoredSystem[]>([])
  const [loading, setLoading] = useState(true)
  const [statusFilter, setStatusFilter] = useState('')
  const [systemFilter, setSystemFilter] = useState('')
  const [page, setPage] = useState(1)
  const [modalOpen, setModalOpen] = useState(false)
  const [editing, setEditing] = useState<ApprovedChange | null>(null)
  const [form, setForm] = useState<ApprovalForm>(defaultForm())
  const [saving, setSaving] = useState(false)
  const [revoking, setRevoking] = useState<ApprovedChange | null>(null)
  const [revokeBusy, setRevokeBusy] = useState(false)
  const toast = useToast()

  useEffect(() => {
    api.get<Paginated<MonitoredSystem>>('/systems', { per_page: 100 }).then((data) => setSystems(data.items)).catch(() => undefined)
  }, [])

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const data = await api.get<Paginated<ApprovedChange>>('/approvals', { status: statusFilter, system_id: systemFilter, page, per_page: 15 })
      setItems(data.items)
      setMeta(data.meta)
    } catch (err) {
      toast.push((err as Error).message, 'error')
    } finally {
      setLoading(false)
    }
  }, [statusFilter, systemFilter, page, toast])

  useEffect(() => { load() }, [load])

  const openCreate = () => {
    setEditing(null)
    setForm(defaultForm(systems[0] ? String(systems[0].id) : ''))
    setModalOpen(true)
  }

  const openEdit = (approval: ApprovedChange) => {
    setEditing(approval)
    setForm({
      system_id: String(approval.system_id),
      title: approval.title,
      ticket_no: approval.ticket_no,
      approved_by: approval.approved_by,
      starts_at: toLocalInput(approval.starts_at),
      expires_at: approval.expires_at ? toLocalInput(approval.expires_at) : '',
      description: approval.description || '',
    })
    setModalOpen(true)
  }

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setSaving(true)
    try {
      const payload = {
        system_id: Number(form.system_id), title: form.title, ticket_no: form.ticket_no, approved_by: form.approved_by,
        starts_at: localInputToIso(form.starts_at), expires_at: localInputToIso(form.expires_at),
        description: form.description, expected_changes: [],
      }
      const result = editing
        ? await api.put<{ approval: ApprovedChange; message: string; reassessed_sessions: number }>(`/approvals/${editing.id}`, payload)
        : await api.post<{ approval: ApprovedChange; message: string; reassessed_sessions: number }>('/approvals', payload)
      toast.push(result.message, 'success')
      setModalOpen(false)
      await load()
    } catch (err) {
      toast.push((err as Error).message, 'error')
    } finally {
      setSaving(false)
    }
  }

  const confirmRevoke = async () => {
    if (!revoking) return
    setRevokeBusy(true)
    try {
      const result = await api.delete<{ message: string }>(`/approvals/${revoking.id}`)
      toast.push(result.message, 'success')
      setRevoking(null)
      await load()
    } catch (err) {
      toast.push((err as Error).message, 'error')
    } finally {
      setRevokeBusy(false)
    }
  }

  const selectedSystem = systems.find((system) => String(system.id) === form.system_id)

  return (
    <div className="page-stack">
      <section className="page-intro">
        <div>
          <div className="intro-kicker"><ClipboardCheck size={14} /> 第四层 · 合规基线</div>
          <h2>按业务系统检测路径授权版本变更</h2>
          <p>批准记录直接使用业务系统配置的检测路径。生效窗口内，该路径下检测到的文件变更会匹配本批准记录并标记为已授权。</p>
        </div>
        <div className="intro-actions"><button type="button" className="btn btn-primary" onClick={openCreate} disabled={systems.length === 0}><Plus size={17} /> 新增批准记录</button></div>
      </section>

      <section className="card filter-card">
        <div className="filter-row">
          <select value={systemFilter} onChange={(event) => { setSystemFilter(event.target.value); setPage(1) }}><option value="">全部业务系统</option>{systems.map((system) => <option key={system.id} value={system.id}>{system.name}</option>)}</select>
          <select value={statusFilter} onChange={(event) => { setStatusFilter(event.target.value); setPage(1) }}><option value="">全部状态</option><option value="active">生效中</option><option value="expired">已过期</option><option value="revoked">已撤销</option></select>
          <button type="button" className="btn btn-ghost btn-icon" onClick={() => load()} aria-label="刷新"><RefreshCw size={16} /></button>
        </div>
      </section>

      <section className="card table-card">
        {loading ? <PageLoading /> : items.length === 0 ? (
          <EmptyState icon={<ClipboardCheck size={26} />} title="还没有批准记录" description="选择业务系统后自动带出其检测路径，系统会自动关联并重评估生效窗口内的待处理变更。" action={systems.length > 0 ? <button type="button" className="btn btn-primary" onClick={openCreate}><Plus size={16} /> 新增批准记录</button> : undefined} />
        ) : (
          <>
            <div className="table-wrap">
              <table className="data-table">
                <thead><tr><th>批准编号</th><th>业务系统</th><th>标题 / 工单</th><th>审批人</th><th>生效窗口</th><th>检测路径</th><th>状态</th><th className="th-actions">操作</th></tr></thead>
                <tbody>
                  {items.map((approval) => (
                    <tr key={approval.id}>
                      <td><strong className="mono">{approval.approval_code}</strong></td>
                      <td><strong>{approval.system_name}</strong></td>
                      <td><div className="cell-primary"><strong>{approval.title}</strong><span className="cell-sub mono">{approval.ticket_no}</span></div></td>
                      <td>{approval.approved_by}</td>
                      <td><div className="cell-primary"><span>{formatDateTime(approval.starts_at)}</span><span className="cell-sub">至 {formatDateTime(approval.expires_at)}</span></div></td>
                      <td><code className="path-code" title={approval.deployment_path || ''}>{approval.deployment_path || '—'}</code></td>
                      <td><Badge tone={approvalTone(approval.status)} dot>{approval.status === 'active' ? '生效中' : approval.status === 'expired' ? '已过期' : '已撤销'}</Badge></td>
                      <td><div className="row-actions"><button type="button" className="icon-btn" onClick={() => openEdit(approval)} title="编辑"><Pencil size={16} /></button>{approval.status !== 'revoked' && <button type="button" className="icon-btn danger" onClick={() => setRevoking(approval)} title="撤销"><ShieldOff size={16} /></button>}</div></td>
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
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title={editing ? `编辑批准记录 · ${editing.approval_code}` : '新增批准记录'}
        subtitle="选择业务系统后自动使用其检测路径；保存后会立即重新匹配生效窗口内的变更会话。"
        size="xl"
        footer={<><button type="button" className="btn btn-ghost" onClick={() => setModalOpen(false)}>取消</button><button type="submit" form="approval-form" className="btn btn-primary" disabled={saving}>{saving ? '保存中…' : '保存批准记录'}</button></>}
      >
        <form id="approval-form" className="form-grid" onSubmit={submit}>
          <label className="field"><span>业务系统 <em>*</em></span><select required value={form.system_id} onChange={(event) => setForm({ ...form, system_id: event.target.value })}><option value="">请选择系统</option>{systems.map((system) => <option key={system.id} value={system.id}>{system.name}</option>)}</select></label>
          <label className="field"><span>检测路径</span><input readOnly className="mono-input" value={selectedSystem?.deployment_path || ''} placeholder="选择业务系统后自动带出" /><small className="field-hint">自动读取业务系统当前配置的检测路径，无需手工填写相对路径。</small></label>
          <label className="field"><span>批准标题 <em>*</em></span><input required value={form.title} onChange={(event) => setForm({ ...form, title: event.target.value })} placeholder="例如 VEDA2 2.4.0 正式发布" /></label>
          <label className="field"><span>变更工单号 <em>*</em></span><input required value={form.ticket_no} onChange={(event) => setForm({ ...form, ticket_no: event.target.value })} placeholder="例如 CHG-2026-1201" /></label>
          <label className="field"><span>审批人 <em>*</em></span><input required value={form.approved_by} onChange={(event) => setForm({ ...form, approved_by: event.target.value })} placeholder="姓名或审批角色" /></label>
          <label className="field"><span>生效时间 <em>*</em></span><input type="datetime-local" required value={form.starts_at} onChange={(event) => setForm({ ...form, starts_at: event.target.value })} /></label>
          <label className="field"><span>失效时间（留空表示长期有效）</span><input type="datetime-local" value={form.expires_at} onChange={(event) => setForm({ ...form, expires_at: event.target.value })} /></label>
          <label className="field form-span-2"><span>批准说明</span><textarea rows={2} value={form.description} onChange={(event) => setForm({ ...form, description: event.target.value })} placeholder="发布范围、审批依据或补充说明" /></label>
        </form>
      </Modal>

      <Modal open={Boolean(revoking)} onClose={() => setRevoking(null)} title="撤销批准记录" subtitle="撤销仅影响后续匹配，不会删除已经产生的历史变更证据。" size="sm" footer={<><button type="button" className="btn btn-ghost" onClick={() => setRevoking(null)}>取消</button><button type="button" className="btn btn-danger" onClick={confirmRevoke} disabled={revokeBusy}>{revokeBusy ? '撤销中…' : '确认撤销'}</button></>}>
        <div className="confirm-content"><div className="confirm-icon"><ShieldOff size={22} /></div><p>确定撤销批准记录 <strong>{revoking?.approval_code}</strong>（{revoking?.ticket_no}）吗？</p></div>
      </Modal>
    </div>
  )
}