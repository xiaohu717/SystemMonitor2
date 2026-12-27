import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { CircleX, Download, ExternalLink, Eye, KeyRound, Pencil, Plus, RefreshCw, Search, Server as ServerIcon, ShieldCheck, Trash2, Wifi } from 'lucide-react'
import { api, apiUrl } from '../api/client'
import type { Paginated, Server } from '../types'
import { formatDateTime, formatRelative } from '../utils/format'
import { Badge, serverStatusMeta } from '../components/StatusBadge'
import { EmptyState } from '../components/EmptyState'
import { Modal } from '../components/Modal'
import { Pagination } from '../components/Pagination'
import { PageLoading } from '../components/LoadingState'
import { useToast } from '../components/Toast'
import { AgentSetupModal } from '../components/AgentSetupModal'

interface ServerForm {
  name: string
  ip_address: string
  os_type: 'windows' | 'linux'
  connection_type: 'ssh' | 'winrm' | 'rdp' | 'local' | 'agent'
  port: string
  username: string
  auth_type: 'password' | 'private_key' | 'none'
  password: string
  private_key: string
  passphrase: string
  description: string
}

const EMPTY_FORM: ServerForm = {
  name: '',
  ip_address: '',
  os_type: 'linux',
  connection_type: 'ssh',
  port: '22',
  username: '',
  auth_type: 'password',
  password: '',
  private_key: '',
  passphrase: '',
  description: '',
}

export function Servers() {
  const [items, setItems] = useState<Server[]>([])
  const [meta, setMeta] = useState<Paginated<Server>['meta'] | null>(null)
  const [loading, setLoading] = useState(true)
  const [search, setSearch] = useState('')
  const [osFilter, setOsFilter] = useState('')
  const [statusFilter, setStatusFilter] = useState('')
  const [page, setPage] = useState(1)
  const [modalOpen, setModalOpen] = useState(false)
  const [editing, setEditing] = useState<Server | null>(null)
  const [form, setForm] = useState<ServerForm>(EMPTY_FORM)
  const [saving, setSaving] = useState(false)
  const [testingId, setTestingId] = useState<number | null>(null)
  const [openingRdpId, setOpeningRdpId] = useState<number | null>(null)
  const [deleting, setDeleting] = useState<Server | null>(null)
  const [deleteBusy, setDeleteBusy] = useState(false)
  const [setupServer, setSetupServer] = useState<{ id: number; name: string } | null>(null)
  const [detailServer, setDetailServer] = useState<Server | null>(null)
  const toast = useToast()

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const data = await api.get<Paginated<Server>>('/servers', {
        search: search.trim(),
        os_type: osFilter,
        status: statusFilter,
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
  }, [search, osFilter, statusFilter, page, toast])

  useEffect(() => {
    const timer = window.setTimeout(load, 220)
    return () => window.clearTimeout(timer)
  }, [load])

  const openCreate = () => {
    setEditing(null)
    setForm(EMPTY_FORM)
    setModalOpen(true)
  }

  const openEdit = (server: Server) => {
    setEditing(server)
    setForm({
      name: server.name,
      ip_address: server.ip_address,
      os_type: server.os_type,
      connection_type: server.connection_type,
      port: server.port ? String(server.port) : '',
      username: server.username || '',
      auth_type: server.auth_type,
      password: '',
      private_key: '',
      passphrase: '',
      description: server.description || '',
    })
    setModalOpen(true)
  }

  const changeConnection = (value: ServerForm['connection_type']) => {
    setForm((prev) => ({
      ...prev,
      connection_type: value,
      os_type: value === 'rdp' ? 'windows' : prev.os_type,
      ip_address: value === 'local' ? '127.0.0.1' : prev.ip_address,
      auth_type: value === 'agent' || value === 'local' ? 'none' : 'password',
      port: value === 'ssh' ? '22' : value === 'winrm' ? '5985' : value === 'rdp' ? '3389' : '',
    }))
  }

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setSaving(true)
    try {
      const payload: Record<string, unknown> = {
        name: form.name,
        ip_address: form.ip_address,
        os_type: form.os_type,
        connection_type: form.connection_type,
        description: form.description,
      }
      if (form.connection_type !== 'agent') {
        payload.port = form.port ? Number(form.port) : null
        payload.username = form.username
        payload.auth_type = form.auth_type
        if (form.auth_type === 'private_key') {
          if (form.private_key) {
            payload.private_key = form.private_key
            payload.passphrase = form.passphrase
          }
        } else if (form.password) {
          payload.password = form.password
        } else if (editing) {
          payload.password = ''
        }
      }
      const result = editing
        ? await api.put<{ server: Server; message: string }>(`/servers/${editing.id}`, payload)
        : await api.post<{ server: Server; message: string }>('/servers', payload)
      toast.push(result.message, 'success')
      setModalOpen(false)
      await load()
    } catch (err) {
      toast.push((err as Error).message, 'error')
    } finally {
      setSaving(false)
    }
  }

  const testConnection = async (server: Server) => {
    setTestingId(server.id)
    try {
      const result = await api.post<{ result: { success: boolean; message: string; latency_ms: number }; server: Server }>(`/servers/${server.id}/test`)
      setItems((current) => current.map((item) => item.id === server.id ? result.server : item))
      toast.push(result.result.success ? `${result.result.message}（${result.result.latency_ms} ms）` : result.result.message, result.result.success ? 'success' : 'error')
    } catch (err) {
      toast.push((err as Error).message, 'error')
    } finally {
      setTestingId(null)
    }
  }

  const openDetail = async (server: Server) => {
    setDetailServer(server)
    try {
      const data = await api.get<{ server: Server }>(`/servers/${server.id}`)
      setDetailServer(data.server)
    } catch (err) {
      toast.push((err as Error).message, 'error')
    }
  }

  const openRdp = async (server: Server) => {
    setOpeningRdpId(server.id)
    try {
      const result = await api.post<{ message: string }>(`/servers/${server.id}/open-rdp`)
      toast.push(result.message, 'success')
    } catch (err) {
      toast.push((err as Error).message, 'error')
    } finally {
      setOpeningRdpId(null)
    }
  }

  const confirmDelete = async () => {
    if (!deleting) return
    setDeleteBusy(true)
    try {
      const result = await api.delete<{ message: string }>(`/servers/${deleting.id}`)
      toast.push(result.message, 'success')
      setDeleting(null)
      await load()
    } catch (err) {
      toast.push((err as Error).message, 'error')
    } finally {
      setDeleteBusy(false)
    }
  }

  return (
    <div className="page-stack">
      <section className="page-intro">
        <div>
          <div className="intro-kicker"><ServerIcon size={14} /> 第一层 · 基础连接凭证</div>
          <h2>统一维护服务器与远程连接方式</h2>
          <p>支持 SSH、WinRM、Windows RDP 与 Agent 连接。远程密码和私钥均加密保存，接口不会返回明文。</p>
        </div>
        <div className="intro-actions">
          <button type="button" className="btn btn-primary" onClick={openCreate}><Plus size={17} /> 新增服务器</button>
        </div>
      </section>

      <section className="card filter-card">
        <div className="filter-row">
          <div className="search-field">
            <Search size={16} />
            <input value={search} onChange={(event) => { setSearch(event.target.value); setPage(1) }} placeholder="搜索服务器名称或 IP 地址" />
          </div>
          <select value={osFilter} onChange={(event) => { setOsFilter(event.target.value); setPage(1) }}>
            <option value="">全部操作系统</option>
            <option value="windows">Windows</option>
            <option value="linux">Linux</option>
          </select>
          <select value={statusFilter} onChange={(event) => { setStatusFilter(event.target.value); setPage(1) }}>
            <option value="">全部连接状态</option>
            <option value="online">连接正常</option>
            <option value="agent_online">Agent 在线</option>
            <option value="local_online">本机可用</option>
            <option value="offline">连接异常</option>
            <option value="unchecked">待检测</option>
          </select>
          <button type="button" className="btn btn-ghost btn-icon" onClick={() => load()} aria-label="刷新"><RefreshCw size={16} /></button>
        </div>
      </section>

      <section className="card table-card">
        {loading ? (
          <PageLoading />
        ) : items.length === 0 ? (
          <EmptyState
            icon={<ServerIcon size={26} />}
            title="还没有服务器"
            description="登记一台 Windows 或 Linux 服务器，配置连接方式后即可关联业务系统。"
            action={<button type="button" className="btn btn-primary" onClick={openCreate}><Plus size={16} /> 新增服务器</button>}
          />
        ) : (
          <>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>服务器</th>
                    <th>IP 地址</th>
                    <th>操作系统</th>
                    <th>连接方式</th>
                    <th>认证信息</th>
                    <th>连接状态</th>
                    <th>关联系统</th>
                    <th>检测代理</th>
                    <th>最近检测</th>
                    <th className="th-actions">操作</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((server) => {
                    const status = serverStatusMeta(server.status)
                    return (
                      <tr key={server.id}>
                        <td>
                          <div className="cell-primary">
                            <strong>{server.name}</strong>
                            {server.description && <span className="cell-sub cell-description">{server.description}</span>}
                          </div>
                        </td>
                        <td><span className="mono">{server.ip_address}</span></td>
                        <td><Badge tone={server.os_type === 'windows' ? 'info' : 'violet'}>{server.os_label}</Badge></td>
                        <td>
                          <div className="cell-primary">
                            <span>{server.connection_label}</span>
                            {server.connection_type !== 'agent' && server.connection_type !== 'local' && <span className="cell-sub">{server.username}@{server.port || '—'}</span>}
                          </div>
                        </td>
                        <td>
                          {server.connection_type === 'agent' ? (
                            <span className="muted">代理令牌认证</span>
                          ) : server.connection_type === 'local' ? (
                            <span className="muted">本机模式无需远程凭证</span>
                          ) : (
                            <div className="cell-primary">
                              <span>{server.auth_label}</span>
                              <span className="cell-sub">{server.credential_hint || (server.has_credentials ? '已加密保存' : '未配置')}</span>
                            </div>
                          )}
                        </td>
                        <td>
                          <div className="cell-primary">
                            <Badge tone={status.tone} dot>{status.label}</Badge>
                            {server.last_error && <span className="cell-sub error-text" title={server.last_error}>{server.last_error}</span>}
                          </div>
                        </td>
                        <td>{server.systems_count} 个</td>
                        <td>
                          <div className="cell-primary agent-cell">
                            {server.agent?.installed ? (
                              <Badge tone={server.agent.online ? (server.agent.update_available ? 'warning' : 'success') : 'neutral'} dot>
                                {server.agent.online ? `在线 v${server.agent.version}` : `离线 v${server.agent.version}`}
                              </Badge>
                            ) : (
                              <Badge tone="neutral">未安装</Badge>
                            )}
                            <span className="cell-sub">{server.systems_count > 0 ? `${server.systems_count} 个系统共用一个检测程序` : '尚未关联业务系统'}</span>
                            <button type="button" className="btn btn-sm btn-ghost agent-install-btn" onClick={() => setSetupServer({ id: server.id, name: server.name })}>
                              <KeyRound size={14} /> {server.agent?.installed ? '重新安装 / 管理' : '部署检测程序'}
                            </button>
                          </div>
                        </td>
                        <td>{formatRelative(server.last_checked_at)}</td>
                        <td>
                          <div className="row-actions">
                            <button type="button" className="icon-btn" onClick={() => openDetail(server)} title="查看详情" aria-label="查看详情"><Eye size={16} /></button>
                            <button type="button" className="btn btn-sm btn-ghost" onClick={() => testConnection(server)} disabled={testingId === server.id} title="测试连接">
                              <Wifi size={15} className={testingId === server.id ? 'pulse' : ''} />
                              {testingId === server.id ? '测试中' : '测试'}
                            </button>
                            <button type="button" className="icon-btn" onClick={() => openEdit(server)} title="编辑"><Pencil size={16} /></button>
                            <button type="button" className="icon-btn danger" onClick={() => setDeleting(server)} title="删除"><Trash2 size={16} /></button>
                          </div>
                        </td>
                      </tr>
                    )
                  })}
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
        title={editing ? '编辑服务器' : '新增服务器'}
        subtitle="连接凭证使用 Fernet 对称加密后写入数据库，列表与详情接口只返回脱敏标识。"
        size="lg"
        footer={(
          <>
            <button type="button" className="btn btn-ghost" onClick={() => setModalOpen(false)}>取消</button>
            <button type="submit" form="server-form" className="btn btn-primary" disabled={saving}>{saving ? '保存中…' : '保存服务器'}</button>
          </>
        )}
      >
        <form id="server-form" className="form-grid" onSubmit={submit}>
          <label className="field">
            <span>服务器名称 <em>*</em></span>
            <input required value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} placeholder="例如 SERVER01" />
          </label>
          <label className="field">
            <span>IP 地址 <em>*</em></span>
            <input required value={form.ip_address} onChange={(event) => setForm({ ...form, ip_address: event.target.value })} placeholder={form.connection_type === 'local' ? '127.0.0.1' : '例如 10.20.1.10'} disabled={form.connection_type === 'local'} />
          </label>
          <label className="field">
            <span>操作系统 <em>*</em></span>
            <select disabled={form.connection_type === 'rdp'} value={form.os_type} onChange={(event) => setForm({ ...form, os_type: event.target.value as ServerForm['os_type'] })}>
              <option value="linux">Linux</option>
              <option value="windows">Windows</option>
            </select>
          </label>
          <label className="field">
            <span>连接方式 <em>*</em></span>
            <select value={form.connection_type} onChange={(event) => changeConnection(event.target.value as ServerForm['connection_type'])}>
              <option value="ssh">SSH（Windows / Linux）</option>
              <option value="winrm">WinRM（Windows）</option>
              <option value="rdp">RDP（Windows 远程桌面）</option>
              <option value="local">本机简单模式（Local）</option>
              <option value="agent">检测代理 Agent</option>
            </select>
          </label>

          {(form.connection_type === 'agent' || form.connection_type === 'local') ? (
            <div className="form-span-2 inline-alert inline-alert-info">
              <ShieldCheck size={18} />
              <span>{form.connection_type === 'local' ? '本机模式直接在当前平台所在电脑安装检测程序，无需 SSH/WinRM 和远程密码，适合 Windows 本地测试。' : 'Agent 模式无需在服务端保存远程密码。关联业务系统后，在前端生成安装命令并部署检测程序，由代理令牌完成身份认证。'}</span>
            </div>
          ) : (
            <>
              {form.connection_type === 'rdp' && (
                <div className="form-span-2 inline-alert inline-alert-warning">
                  <ShieldCheck size={18} />
                  <span>RDP 模式用于保存 Windows 域账号或本地账号凭证并测试 3389 端口连通性。RDP 不能由服务端自动执行远程命令，安装检测程序时请先通过 RDP 登录目标服务器，再执行安装命令或运行安装包。</span>
                </div>
              )}
              <label className="field">
                <span>端口 <em>*</em></span>
                <input type="number" min={1} max={65535} required value={form.port} onChange={(event) => setForm({ ...form, port: event.target.value })} />
              </label>
              <label className="field">
                <span>登录用户名 <em>*</em></span>
                <input required value={form.username} onChange={(event) => setForm({ ...form, username: event.target.value })} placeholder={form.connection_type === 'rdp' ? '例如 Administrator 或 DOMAIN\\monitor' : '例如 monitor'} autoComplete="off" />
              </label>
              {form.connection_type === 'ssh' && (
                <label className="field">
                  <span>认证方式 <em>*</em></span>
                  <select value={form.auth_type} onChange={(event) => setForm({ ...form, auth_type: event.target.value as ServerForm['auth_type'], password: '', private_key: '' })}>
                    <option value="password">密码认证</option>
                    <option value="private_key">SSH 私钥</option>
                  </select>
                </label>
              )}
              <div className="form-span-2">
                {form.auth_type === 'private_key' && form.connection_type === 'ssh' ? (
                  <div className="form-grid">
                    <label className="field form-span-2">
                      <span>SSH 私钥 {!editing && <em>*</em>}</span>
                      <textarea rows={5} value={form.private_key} onChange={(event) => setForm({ ...form, private_key: event.target.value })} placeholder={editing && editing.has_credentials ? '留空则保持原私钥不变' : '-----BEGIN OPENSSH PRIVATE KEY-----'} className="mono-input" />
                    </label>
                    <label className="field">
                      <span>私钥口令（可选）</span>
                      <input type="password" value={form.passphrase} onChange={(event) => setForm({ ...form, passphrase: event.target.value })} placeholder="留空则保持原口令" autoComplete="new-password" />
                    </label>
                  </div>
                ) : (
                  <label className="field">
                    <span>{form.connection_type === 'rdp' ? 'RDP 登录密码' : '远程密码'} {!editing && <em>*</em>}</span>
                    <input type="password" required={!editing} value={form.password} onChange={(event) => setForm({ ...form, password: event.target.value })} placeholder={editing && editing.has_credentials ? '留空则保持原凭证不变' : form.connection_type === 'rdp' ? '请输入 Windows 登录密码' : '请输入远程连接密码'} autoComplete="new-password" />
                    <small className="field-hint">{form.connection_type === 'rdp' ? 'RDP 登录密码加密保存，接口不会返回明文；服务端只能检测 RDP 端口连通性，不能代替 Windows 桌面完成认证。' : '密码仅用于服务端连接测试和路径验证，加密后存储，永不通过接口返回。'}</small>
                  </label>
                )}
              </div>
            </>
          )}

          <label className="field form-span-2">
            <span>说明</span>
            <textarea rows={2} value={form.description} onChange={(event) => setForm({ ...form, description: event.target.value })} placeholder="例如：核心业务服务器、所在机房或用途" />
          </label>
        </form>
      </Modal>

      <Modal
        open={Boolean(detailServer)}
        onClose={() => setDetailServer(null)}
        title={detailServer ? `服务器详情 · ${detailServer.name}` : '服务器详情'}
        subtitle={detailServer ? `${detailServer.os_label} · ${detailServer.connection_label}` : undefined}
        size="lg"
        footer={<button type="button" className="btn btn-ghost" onClick={() => setDetailServer(null)}>关闭</button>}
      >
        {detailServer && (
          <div className="detail-stack">
            <div className="detail-grid">
              <div className="detail-item"><span>服务器名称</span><strong>{detailServer.name}</strong></div>
              <div className="detail-item"><span>IP 地址</span><code>{detailServer.ip_address}</code></div>
              <div className="detail-item"><span>操作系统</span><Badge tone={detailServer.os_type === 'windows' ? 'info' : 'violet'}>{detailServer.os_label}</Badge></div>
              <div className="detail-item"><span>连接方式</span><strong>{detailServer.connection_label}</strong></div>
              <div className="detail-item"><span>端口 / 账号</span><strong>{detailServer.connection_type === 'agent' || detailServer.connection_type === 'local' ? '—' : `${detailServer.port || '—'} / ${detailServer.username || '—'}`}</strong></div>
              <div className="detail-item"><span>认证信息</span><span>{detailServer.connection_type === 'agent' ? '代理令牌认证' : detailServer.connection_type === 'local' ? '本机模式无需远程凭证' : `${detailServer.auth_label} · ${detailServer.credential_hint || (detailServer.has_credentials ? '已加密保存' : '未配置')}`}</span></div>
              <div className="detail-item"><span>连接状态</span><Badge tone={serverStatusMeta(detailServer.status).tone} dot>{serverStatusMeta(detailServer.status).label}</Badge></div>
              <div className="detail-item"><span>最近检测</span><strong>{formatDateTime(detailServer.last_checked_at, true)}</strong></div>
              <div className="detail-item"><span>关联业务系统</span><strong>{detailServer.systems_count} 个</strong></div>
              <div className="detail-item"><span>检测代理</span><strong>{detailServer.agent?.installed ? `${detailServer.agent.online ? '在线' : '离线'} v${detailServer.agent.version}` : '未安装'}</strong></div>
              {detailServer.description && <div className="detail-item form-span-2"><span>说明</span><span>{detailServer.description}</span></div>}
              {detailServer.last_error && <div className="detail-item form-span-2"><span>最近错误</span><span className="error-text">{detailServer.last_error}</span></div>}
            </div>

            {detailServer.connection_type === 'rdp' && (
              <div className="detail-section">
                <div className="section-title-row">
                  <div>
                    <h3>RDP 远程桌面</h3>
                    <p className="muted">打开真实 Windows 远程桌面会话，或下载预配置目标地址和用户名的 RDP 文件。</p>
                  </div>
                </div>
                <div className="rdp-detail-actions">
                  <button type="button" className="btn btn-primary" onClick={() => openRdp(detailServer)} disabled={openingRdpId === detailServer.id}>
                    <ExternalLink size={16} className={openingRdpId === detailServer.id ? 'pulse' : ''} />
                    {openingRdpId === detailServer.id ? '正在打开…' : '打开 RDP 远程桌面'}
                  </button>
                  <a className="btn btn-secondary" href={apiUrl(`/servers/${detailServer.id}/rdp-file`)} download>
                    <Download size={16} /> 下载 RDP 文件
                  </a>
                </div>
              </div>
            )}

            {detailServer.systems && detailServer.systems.length > 0 && (
              <div className="detail-section">
                <h3>关联业务系统</h3>
                <div className="table-wrap compact-table">
                  <table className="data-table">
                    <thead><tr><th>业务系统</th><th>部署路径</th><th>环境</th></tr></thead>
                    <tbody>
                      {detailServer.systems.map((system) => (
                        <tr key={system.id}>
                          <td><strong>{system.name}</strong></td>
                          <td><code className="path-code" title={system.deployment_path}>{system.deployment_path}</code></td>
                          <td>{system.environment}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </div>
        )}
      </Modal>

      <Modal
        open={Boolean(deleting)}
        onClose={() => setDeleting(null)}
        title="删除服务器"
        subtitle="仅未被业务系统关联的服务器可以删除。"
        size="sm"
        footer={(
          <>
            <button type="button" className="btn btn-ghost" onClick={() => setDeleting(null)}>取消</button>
            <button type="button" className="btn btn-danger" onClick={confirmDelete} disabled={deleteBusy}>{deleteBusy ? '删除中…' : '确认删除'}</button>
          </>
        )}
      >
        <div className="confirm-content">
          <div className="confirm-icon"><CircleX size={22} /></div>
          <p>确定删除服务器 <strong>{deleting?.name}</strong>（{deleting?.ip_address}）吗？此操作不可恢复。</p>
        </div>
      </Modal>

      <AgentSetupModal
        open={Boolean(setupServer)}
        serverId={setupServer?.id || null}
        serverName={setupServer?.name}
        onClose={() => setSetupServer(null)}
        onRotated={load}
        onDeployed={load}
      />
    </div>
  )
}