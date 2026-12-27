import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import {
  Boxes,
  CheckCircle2,
  CircleX,
  Eye,
  KeyRound,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  ShieldAlert,
  Trash2,
  Wifi,
} from 'lucide-react'
import { api } from '../api/client'
import type { AgentSetup, MonitoredSystem, Paginated, Server } from '../types'
import { environmentLabel, environmentTone, formatDateTime, formatInterval, formatRelative, shortHash } from '../utils/format'
import { Badge, sessionTone } from '../components/StatusBadge'
import { EmptyState } from '../components/EmptyState'
import { Modal } from '../components/Modal'
import { PageLoading } from '../components/LoadingState'
import { AgentSetupModal } from '../components/AgentSetupModal'
import { useToast } from '../components/Toast'
import { translateText } from '../i18n/runtime'

interface SystemForm {
  name: string
  owner: string
  environment: string
  language: string
  server_id: string
  deployment_path: string
  description: string
}

interface PathFeedback {
  tone: 'success' | 'warning' | 'error'
  message: string
}

function changeBreakdownTitle(added: number, modified: number, deleted: number) {
  return `+ ${translateText('新增文件')}：${added} 个；~ ${translateText('修改文件')}：${modified} 个；- ${translateText('删除文件')}：${deleted} 个`
}

const EMPTY_FORM: SystemForm = {
  name: '',
  owner: '',
  environment: 'production',
  language: '',
  server_id: '',
  deployment_path: '',
  description: '',
}

export function Systems() {
  const [systems, setSystems] = useState<MonitoredSystem[]>([])
  const [servers, setServers] = useState<Server[]>([])
  const [loading, setLoading] = useState(true)
  const [search, setSearch] = useState('')
  const [envFilter, setEnvFilter] = useState('')
  const [modalOpen, setModalOpen] = useState(false)
  const [editing, setEditing] = useState<MonitoredSystem | null>(null)
  const [form, setForm] = useState<SystemForm>(EMPTY_FORM)
  const [saving, setSaving] = useState(false)
  const [checkingPath, setCheckingPath] = useState(false)
  const [pathFeedback, setPathFeedback] = useState<PathFeedback | null>(null)
  const [validatedPath, setValidatedPath] = useState<{ serverId: number; path: string } | null>(null)
  const [setupTarget, setSetupTarget] = useState<{ id: number; name: string } | null>(null)
  const [detail, setDetail] = useState<MonitoredSystem | null>(null)
  const [detailLoading, setDetailLoading] = useState(false)
  const [deleting, setDeleting] = useState<MonitoredSystem | null>(null)
  const [deleteBusy, setDeleteBusy] = useState(false)
  const toast = useToast()

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const [systemData, serverData] = await Promise.all([
        api.get<Paginated<MonitoredSystem>>('/systems', { search: search.trim(), environment: envFilter, per_page: 100 }),
        api.get<Paginated<Server>>('/servers', { per_page: 100 }),
      ])
      setSystems(systemData.items)
      setServers(serverData.items)
    } catch (err) {
      toast.push((err as Error).message, 'error')
    } finally {
      setLoading(false)
    }
  }, [search, envFilter, toast])

  useEffect(() => {
    const timer = window.setTimeout(load, 220)
    return () => window.clearTimeout(timer)
  }, [load])

  const openCreate = () => {
    setEditing(null)
    setPathFeedback(null)
    setValidatedPath(null)
    setForm({ ...EMPTY_FORM, server_id: servers[0] ? String(servers[0].id) : '' })
    setModalOpen(true)
  }

  const openEdit = (system: MonitoredSystem) => {
    setEditing(system)
    setPathFeedback(system.path_validation_message ? {
      tone: system.path_valid === true ? 'success' : system.path_valid === false ? 'error' : 'warning',
      message: system.path_validation_message,
    } : null)
    setValidatedPath(null)
    setForm({
      name: system.name,
      owner: system.owner,
      environment: system.environment,
      language: system.language,
      server_id: String(system.server_id),
      deployment_path: system.deployment_path,
      description: system.description || '',
    })
    setModalOpen(true)
  }

  const openDetail = async (system: MonitoredSystem) => {
    setDetailLoading(true)
    try {
      const data = await api.get<{ system: MonitoredSystem }>(`/systems/${system.id}`)
      setDetail(data.system)
    } catch (err) {
      toast.push((err as Error).message, 'error')
    } finally {
      setDetailLoading(false)
    }
  }

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setSaving(true)
    try {
      const serverId = Number(form.server_id)
      const deploymentPath = form.deployment_path.trim()
      const pathWasValidated = Boolean(
        validatedPath
        && validatedPath.serverId === serverId
        && validatedPath.path === deploymentPath
      )
      const payload = {
        name: form.name,
        owner: form.owner,
        environment: form.environment,
        language: form.language,
        server_id: serverId,
        deployment_path: deploymentPath,
        description: form.description,
        path_validation: pathWasValidated ? {
          valid: true,
          server_id: serverId,
          path: deploymentPath,
        } : undefined,
      }
      if (editing) {
        const result = await api.put<{ system: MonitoredSystem; message: string }>(`/systems/${editing.id}`, payload)
        toast.push(result.message, 'success')
        setModalOpen(false)
      } else {
        const result = await api.post<{ system: MonitoredSystem; agent_setup: AgentSetup; message: string }>('/systems', payload)
        toast.push(result.message, 'success')
        setModalOpen(false)
        setSetupTarget({ id: result.system.id, name: result.system.name })
      }
      await load()
    } catch (err) {
      toast.push((err as Error).message, 'error')
    } finally {
      setSaving(false)
    }
  }

  const validatePath = async () => {
    const serverId = Number(form.server_id)
    const deploymentPath = form.deployment_path.trim()
    if (!serverId) {
      setPathFeedback({ tone: 'warning', message: '请选择所属服务器' })
      return
    }
    if (!deploymentPath) {
      setPathFeedback({ tone: 'warning', message: '请输入部署路径' })
      return
    }
    const selected = servers.find((item) => item.id === serverId)
    if (selected?.connection_type === 'agent') {
      setPathFeedback({ tone: 'warning', message: 'Agent 模式会在首次扫描时自动验证路径是否存在。' })
      return
    }
    setCheckingPath(true)
    setPathFeedback(null)
    try {
      const result = await api.post<{ message: string }>('/systems/validate-path', {
        server_id: serverId,
        deployment_path: deploymentPath,
      })
      setPathFeedback({ tone: 'success', message: result.message })
      setValidatedPath({ serverId, path: deploymentPath })
      toast.push(result.message, 'success')
    } catch (err) {
      const message = (err as Error).message
      setPathFeedback({ tone: 'error', message })
      setValidatedPath(null)
      toast.push(message, 'error')
    } finally {
      setCheckingPath(false)
    }
  }

  const confirmDelete = async () => {
    if (!deleting) return
    setDeleteBusy(true)
    try {
      const result = await api.delete<{ message: string }>(`/systems/${deleting.id}`)
      toast.push(result.message, 'success')
      setDeleting(null)
      await load()
    } catch (err) {
      toast.push((err as Error).message, 'error')
    } finally {
      setDeleteBusy(false)
    }
  }

  const selectedServer = servers.find((item) => String(item.id) === form.server_id)

  return (
    <div className="page-stack">
      <section className="page-intro">
        <div>
          <div className="intro-kicker"><Boxes size={14} /> 第一层 · 监控对象管理</div>
          <h2>登记业务系统、部署路径与检测代理</h2>
          <p>系统是检测规则、文件快照、变更会话和批准记录的归属主体。新增系统后可立即获取 Agent 安装命令。</p>
        </div>
        <div className="intro-actions">
          <button type="button" className="btn btn-primary" onClick={openCreate} disabled={servers.length === 0}><Plus size={17} /> 新增业务系统</button>
        </div>
      </section>

      {servers.length === 0 && !loading && (
        <div className="inline-alert inline-alert-warning">
          <ShieldAlert size={18} />
          <span>还没有可关联的服务器，请先前往“服务器管理”登记服务器。</span>
        </div>
      )}

      <section className="card filter-card">
        <div className="filter-row">
          <div className="search-field">
            <Search size={16} />
            <input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="搜索系统名称、负责人或部署路径" />
          </div>
          <select value={envFilter} onChange={(event) => setEnvFilter(event.target.value)}>
            <option value="">全部环境</option>
            <option value="production">生产环境</option>
            <option value="staging">预发布环境</option>
            <option value="testing">测试环境</option>
            <option value="development">开发环境</option>
          </select>
          <button type="button" className="btn btn-ghost btn-icon" onClick={() => load()} aria-label="刷新"><RefreshCw size={16} /></button>
        </div>
      </section>

      <section className="card table-card">
        {loading ? (
          <PageLoading />
        ) : systems.length === 0 ? (
          <EmptyState
            icon={<Boxes size={26} />}
            title="还没有业务系统"
            description="将需要监控部署内容的业务系统登记进来，并关联所在服务器与部署目录。"
            action={servers.length > 0 ? <button type="button" className="btn btn-primary" onClick={openCreate}><Plus size={16} /> 新增业务系统</button> : undefined}
          />
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>业务系统</th>
                  <th>所属服务器</th>
                  <th>部署路径</th>
                  <th>开发语言</th>
                  <th>监控规则</th>
                  <th>监控状态</th>
                  <th>检测代理</th>
                  <th className="th-actions">操作</th>
                </tr>
              </thead>
              <tbody>
                {systems.map((system) => (
                  <tr key={system.id}>
                    <td>
                      <div className="cell-primary">
                        <strong>{system.name}</strong>
                        <div className="inline-badges">
                          <Badge tone={environmentTone(system.environment)}>{environmentLabel(system.environment)}</Badge>
                          <span className="cell-sub">负责人：{system.owner}</span>
                        </div>
                      </div>
                    </td>
                    <td>
                      <div className="cell-primary">
                        <span>{system.server?.name || '—'}</span>
                        <span className="cell-sub mono">{system.server?.ip_address || '—'} · {system.server?.connection_type.toUpperCase() || '—'}</span>
                      </div>
                    </td>
                    <td>
                      <div className="cell-primary">
                        <code className="path-code" title={system.deployment_path}>{system.deployment_path}</code>
                        {system.path_valid === true && <span className="cell-sub success-text"><CheckCircle2 size={12} /> 路径已验证</span>}
                        {system.path_valid === false && <span className="cell-sub error-text" title={system.path_validation_message || ''}>路径不可用</span>}
                        {system.path_valid === null && <span className="cell-sub">尚未验证</span>}
                      </div>
                    </td>
                    <td>{system.language}</td>
                    <td>
                      {system.rule?.enabled ? (
                        <div className="cell-primary">
                          <Badge tone="success" dot>已启用 · {formatInterval(system.rule.interval_seconds)}</Badge>
                          <span className="cell-sub">连续 {system.rule.stable_checks} 次无变化判定稳定</span>
                        </div>
                      ) : (
                        <Badge tone="neutral">未启用</Badge>
                      )}
                    </td>
                    <td>
                      <div className="cell-primary">
                        <Badge tone={system.monitor_status.tone} dot>{system.monitor_status.label}</Badge>
                        {system.last_scan_at && <span className="cell-sub">{formatRelative(system.last_scan_at)}</span>}
                      </div>
                    </td>
                    <td>
                      {system.agent.installed ? (
                        <div className="cell-primary">
                          <Badge tone={system.agent.online ? (system.agent.update_available ? 'warning' : 'success') : 'neutral'} dot>
                            {system.agent.online ? '在线' : '离线'} · v{system.agent.version}
                          </Badge>
                          {system.agent.update_available && <span className="cell-sub warning-text">可升级至 v{system.agent.latest_version}</span>}
                        </div>
                      ) : (
                        <Badge tone="neutral">未安装</Badge>
                      )}
                    </td>
                    <td>
                      <div className="row-actions">
                        <button type="button" className="icon-btn" onClick={() => openDetail(system)} title="查看详情"><Eye size={16} /></button>
                        <button type="button" className="icon-btn" onClick={() => setSetupTarget({ id: system.id, name: system.name })} title="部署检测程序"><KeyRound size={16} /></button>
                        <button type="button" className="icon-btn" onClick={() => openEdit(system)} title="编辑"><Pencil size={16} /></button>
                        <button type="button" className="icon-btn danger" onClick={() => setDeleting(system)} title="删除"><Trash2 size={16} /></button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <Modal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title={editing ? '编辑业务系统' : '新增业务系统'}
        subtitle="部署路径是文件变化检测的根目录，系统只能关联一台服务器。"
        size="lg"
        footer={(
          <>
            <span className="footer-spacer" />
            <button type="button" className="btn btn-ghost" onClick={() => setModalOpen(false)}>取消</button>
            <button type="submit" form="system-form" className="btn btn-primary" disabled={saving}>{saving ? '保存中…' : '保存业务系统'}</button>
          </>
        )}
      >
        <form id="system-form" className="form-grid" onSubmit={submit}>
          <label className="field">
            <span>系统名称 <em>*</em></span>
            <input required value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} placeholder="例如 VEDA2" />
          </label>
          <label className="field">
            <span>系统负责人 <em>*</em></span>
            <input required value={form.owner} onChange={(event) => setForm({ ...form, owner: event.target.value })} placeholder="姓名或团队" />
          </label>
          <label className="field">
            <span>所属环境 <em>*</em></span>
            <select value={form.environment} onChange={(event) => setForm({ ...form, environment: event.target.value })}>
              <option value="production">生产环境</option>
              <option value="staging">预发布环境</option>
              <option value="testing">测试环境</option>
              <option value="development">开发环境</option>
            </select>
          </label>
          <label className="field">
            <span>开发语言 <em>*</em></span>
            <input required list="language-options" value={form.language} onChange={(event) => setForm({ ...form, language: event.target.value })} placeholder="例如 Java / Python / C# / Go" />
            <datalist id="language-options">
              <option value="C# / .NET" />
              <option value="Java" />
              <option value="Python" />
              <option value="Go" />
              <option value="Node.js" />
              <option value="C" />
              <option value="C++" />
            </datalist>
          </label>
          <label className="field">
            <span>所属服务器 <em>*</em></span>
            <select required value={form.server_id} onChange={(event) => {
              setForm({ ...form, server_id: event.target.value })
              setPathFeedback(null)
              setValidatedPath(null)
            }}>
              <option value="">请选择服务器</option>
              {servers.map((server) => (
                <option key={server.id} value={server.id}>{server.name} · {server.ip_address} · {server.os_label}</option>
              ))}
            </select>
            {selectedServer && <small className="field-hint">连接方式：{selectedServer.connection_label}，{selectedServer.os_label}</small>}
          </label>
          <div className="field">
            <label htmlFor="system-deployment-path">部署路径（检测根目录） <em>*</em></label>
            <div className="path-input-group">
              <input
                id="system-deployment-path"
                required
                value={form.deployment_path}
                onChange={(event) => {
                  setForm({ ...form, deployment_path: event.target.value })
                  setPathFeedback(null)
                  setValidatedPath(null)
                }}
                placeholder={selectedServer?.os_type === 'windows' ? '例如 D:\\VEDA2' : '例如 /opt/backend'}
                className="mono-input"
              />
              <button
                type="button"
                className="path-validate-btn"
                onClick={validatePath}
                disabled={checkingPath || !form.server_id || !form.deployment_path.trim() || selectedServer?.connection_type === 'agent' || selectedServer?.connection_type === 'rdp'}
                title={selectedServer?.connection_type === 'agent' ? 'Agent 模式会在首次扫描时自动验证路径是否存在。' : selectedServer?.connection_type === 'rdp' ? 'RDP 模式无法由服务端直接验证路径，请安装检测代理后由首次扫描验证。' : '验证部署路径'}
              >
                <Wifi size={14} className={checkingPath ? 'pulse' : ''} />
                {checkingPath ? '验证中…' : '验证部署路径'}
              </button>
            </div>
            <small className="field-hint">
              {selectedServer?.connection_type === 'agent'
                ? 'Agent 模式会在首次扫描时自动验证路径是否存在。'
                : selectedServer?.connection_type === 'rdp'
                  ? 'RDP 模式无法由服务端直接验证远程路径，请通过 RDP 登录目标服务器安装检测程序，由首次扫描自动验证。'
                  : '输入完成后可点击输入框右侧“验证部署路径”立即检查目录是否可访问。'}
            </small>
            {pathFeedback && (
              <div
                className={`inline-alert ${pathFeedback.tone === 'success' ? 'inline-alert-success' : pathFeedback.tone === 'error' ? 'inline-alert-danger' : 'inline-alert-warning'}`}
                role="status"
                aria-live="polite"
              >
                {pathFeedback.tone === 'success' ? <CheckCircle2 size={17} /> : <ShieldAlert size={17} />}
                <span>{pathFeedback.message}</span>
              </div>
            )}
          </div>
          <label className="field form-span-2">
            <span>系统说明</span>
            <textarea rows={2} value={form.description} onChange={(event) => setForm({ ...form, description: event.target.value })} placeholder="系统用途、发布窗口或其他备注" />
          </label>
        </form>
      </Modal>

      <AgentSetupModal
        open={Boolean(setupTarget)}
        systemId={setupTarget?.id || null}
        systemName={setupTarget?.name}
        onClose={() => setSetupTarget(null)}
        onRotated={load}
        onDeployed={load}
      />

      <Modal
        open={Boolean(detail) || detailLoading}
        onClose={() => { setDetail(null); setDetailLoading(false) }}
        title={detail ? `${detail.name} · 系统详情` : '系统详情'}
        subtitle={detail ? `${detail.environment_label} · 负责人 ${detail.owner} · ${detail.language}` : undefined}
        size="xl"
      >
        {detailLoading || !detail ? <PageLoading /> : (
          <div className="detail-stack">
            <div className="detail-grid">
              <div className="detail-item"><span>监控状态</span><Badge tone={detail.monitor_status.tone} dot>{detail.monitor_status.label}</Badge></div>
              <div className="detail-item"><span>所属服务器</span><strong>{detail.server?.name} · {detail.server?.ip_address}</strong></div>
              <div className="detail-item"><span>部署路径</span><code>{detail.deployment_path}</code></div>
              <div className="detail-item"><span>当前部署指纹</span><code title={detail.latest_fingerprint || ''}>{detail.latest_fingerprint || '尚未生成基线'}</code></div>
              <div className="detail-item"><span>检测间隔</span><strong>{detail.rule ? formatInterval(detail.rule.interval_seconds) : '—'}</strong></div>
              <div className="detail-item"><span>稳定判定</span><strong>连续 {detail.rule?.stable_checks || 3} 次无变化</strong></div>
              <div className="detail-item"><span>Agent 版本</span><strong>{detail.agent.installed ? `v${detail.agent.version}（最新 v${detail.agent.latest_version}）` : '未安装'}</strong></div>
              <div className="detail-item"><span>Agent 最后心跳</span><strong>{formatDateTime(detail.agent.last_seen_at, true)}</strong></div>
              <div className="detail-item form-span-2">
                <span>检测程序位置</span>
                <code>{detail.agent.agent_path || detail.agent.install_dir || '等待 Agent 上报'}</code>
                <small className="field-hint">
                  {detail.agent.location_reported ? '由 Agent 心跳上报的实际安装位置' : '默认安装位置，新版 Agent 心跳后会更新为实际路径'}
                </small>
                {detail.agent.config_path && <small className="field-hint">配置文件：{detail.agent.config_path}</small>}
                {detail.agent.log_path && <small className="field-hint">运行日志：{detail.agent.log_path}</small>}
                {detail.agent.source_path && <small className="field-hint">平台程序文件：{detail.agent.source_path}</small>}
              </div>
            </div>

            <div className="detail-section">
              <h3>最近检测记录</h3>
              {!detail.recent_scans?.length ? <p className="muted">尚无检测记录</p> : (
                <div className="table-wrap compact-table">
                  <table className="data-table">
                    <thead><tr><th>完成时间</th><th>状态</th><th>文件数</th><th>变化</th><th>指纹</th><th>耗时</th><th>说明</th></tr></thead>
                    <tbody>
                      {detail.recent_scans.map((scan) => (
                        <tr key={scan.id}>
                          <td>{formatDateTime(scan.completed_at, true)}</td>
                          <td><Badge tone={scan.status === 'success' ? 'success' : 'danger'}>{scan.status === 'success' ? '成功' : '失败'}</Badge></td>
                          <td>{scan.file_count}</td>
                          <td>
                            {scan.status === 'success' ? (
                              scan.change_count ? (
                                <span className="change-count-hint" title={changeBreakdownTitle(scan.added_count, scan.modified_count, scan.deleted_count)}>
                                  +{scan.added_count} / ~{scan.modified_count} / -{scan.deleted_count}
                                </span>
                              ) : (scan.is_baseline ? '建立基线' : '无变化')
                            ) : '—'}
                          </td>
                          <td><code className="hash-code" title={scan.fingerprint || ''}>{shortHash(scan.fingerprint)}</code></td>
                          <td>{scan.duration_ms !== null ? `${scan.duration_ms} ms` : '—'}</td>
                          <td className="error-text">{scan.error_message || '—'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>

            <div className="detail-section">
              <h3>最近变更会话</h3>
              {!detail.recent_sessions?.length ? <p className="muted">尚无文件变更</p> : (
                <div className="table-wrap compact-table">
                  <table className="data-table">
                    <thead><tr><th>编号</th><th>状态</th><th>授权状态</th><th>涉及文件</th><th>首次发现</th><th>稳定进度</th></tr></thead>
                    <tbody>
                      {detail.recent_sessions.map((session) => (
                        <tr key={session.id}>
                          <td><strong>{session.session_code}</strong></td>
                          <td><Badge tone={sessionTone(session.status)}>{session.status_label}</Badge></td>
                          <td><Badge tone={session.authorization_status === 'authorized' ? 'success' : session.authorization_status === 'unauthorized' ? 'danger' : 'warning'}>{session.authorization_label}</Badge></td>
                          <td>
                            <Link
                              to={`/changes?system_id=${detail.id}&session_id=${session.id}`}
                              className="change-session-link"
                              onClick={() => setDetail(null)}
                              title="在变更历史中查看该会话"
                            >
                              {session.change_count} 个
                              <span className="change-count-hint" title={changeBreakdownTitle(session.added_count, session.modified_count, session.deleted_count)}>
                                （+{session.added_count} / ~{session.modified_count} / -{session.deleted_count}）
                              </span>
                            </Link>
                          </td>
                          <td>{formatDateTime(session.started_at)}</td>
                          <td>{session.stable_run_count} / {detail.rule?.stable_checks || 3} 次无变化</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </div>
        )}
      </Modal>

      <Modal
        open={Boolean(deleting)}
        onClose={() => setDeleting(null)}
        title="删除业务系统"
        subtitle="系统关联的检测记录、变更历史、批准记录与告警将一并删除。"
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
          <p>确定删除业务系统 <strong>{deleting?.name}</strong>（{deleting?.deployment_path}）吗？历史基线也会被移除。</p>
        </div>
      </Modal>
    </div>
  )
}