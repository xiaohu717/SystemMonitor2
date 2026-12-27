import { useCallback, useEffect, useState } from 'react'
import { Code2, Copy, Eye, RefreshCw, ScrollText, Search, ShieldAlert, Trash2 } from 'lucide-react'
import { api } from '../api/client'
import { translateText } from '../i18n/runtime'
import type { OperationLog, PaginationMeta } from '../types'
import { copyText, formatDateTime } from '../utils/format'
import { Badge, type BadgeTone } from '../components/StatusBadge'
import { EmptyState } from '../components/EmptyState'
import { Modal } from '../components/Modal'
import { PageLoading } from '../components/LoadingState'
import { Pagination } from '../components/Pagination'
import { useToast } from '../components/Toast'

const MODULE_LABELS: Record<string, string> = {
  servers: '服务器管理',
  systems: '业务系统',
  rules: '监控规则',
  language_rules: '开发语言规则',
  agent: '检测代理',
  changes: '变更历史',
  approvals: '批准记录',
  alerts: '告警中心',
  notifications: '通知记录',
  dashboard: '监控总览',
  logs: '日志管理',
  health: '健康检查',
  constants: '系统常量',
  api: '系统接口',
  install: '一键安装',
}

function levelTone(level: string): BadgeTone {
  if (level === 'error') return 'danger'
  if (level === 'warning') return 'warning'
  return 'info'
}

function levelLabel(level: string): string {
  if (level === 'error') return 'ERROR'
  if (level === 'warning') return 'WARN'
  return 'INFO'
}

function statusTone(code: number): BadgeTone {
  if (code >= 500) return 'danger'
  if (code >= 400) return 'warning'
  return 'success'
}

function formatPayload(value?: string | null): string {
  if (!value) return '暂无内容'
  try {
    return JSON.stringify(JSON.parse(value), null, 2)
  } catch {
    return value
  }
}

export function Logs() {
  const [items, setItems] = useState<OperationLog[]>([])
  const [meta, setMeta] = useState<PaginationMeta | null>(null)
  const [modules, setModules] = useState<string[]>([])
  const [loading, setLoading] = useState(true)
  const [search, setSearch] = useState('')
  const [level, setLevel] = useState('')
  const [method, setMethod] = useState('')
  const [module, setModule] = useState('')
  const [statusGroup, setStatusGroup] = useState('')
  const [includeReads, setIncludeReads] = useState(false)
  const [page, setPage] = useState(1)
  const [detail, setDetail] = useState<OperationLog | null>(null)
  const [detailLoading, setDetailLoading] = useState(false)
  const [copied, setCopied] = useState(false)
  const [deletingId, setDeletingId] = useState<number | null>(null)
  const [clearBusy, setClearBusy] = useState(false)
  const toast = useToast()

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const data = await api.get<{ items: OperationLog[]; meta: PaginationMeta; modules: string[] }>('/logs', {
        page,
        per_page: 20,
        search: search.trim(),
        level,
        method,
        module,
        status_group: statusGroup,
        include_reads: includeReads ? '1' : '',
      })
      setItems(data.items)
      setMeta(data.meta)
      setModules(data.modules || [])
    } catch (err) {
      toast.push((err as Error).message, 'error')
    } finally {
      setLoading(false)
    }
  }, [page, search, level, method, module, statusGroup, includeReads, toast])

  useEffect(() => {
    const timer = window.setTimeout(load, 220)
    return () => window.clearTimeout(timer)
  }, [load])

  const openDetail = async (log: OperationLog) => {
    setDetailLoading(true)
    setDetail(null)
    try {
      const data = await api.get<{ log: OperationLog }>(`/logs/${log.id}`)
      setDetail(data.log)
    } catch (err) {
      toast.push((err as Error).message, 'error')
    } finally {
      setDetailLoading(false)
    }
  }

  const copyLocation = async () => {
    if (!detail?.code_location) return
    const text = detail.code_function
      ? `${detail.code_location} (${detail.code_function})`
      : detail.code_location
    const ok = await copyText(text)
    if (ok) {
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1800)
      toast.push('已复制代码位置', 'success')
    } else {
      toast.push('复制失败，请手动选择文本复制', 'error')
    }
  }

  const deleteLog = async (log: OperationLog) => {
    if (!window.confirm(translateText('确定删除这条操作日志吗？'))) return
    setDeletingId(log.id)
    try {
      const result = await api.delete<{ message: string }>(`/logs/${log.id}`)
      toast.push(result.message, 'success')
      if (detail?.id === log.id) {
        setDetail(null)
        setDetailLoading(false)
      }
      if (items.length === 1 && page > 1) {
        setPage(page - 1)
      } else {
        await load()
      }
    } catch (err) {
      toast.push((err as Error).message, 'error')
    } finally {
      setDeletingId(null)
    }
  }

  const clearLogs = async () => {
    if (!window.confirm(translateText('确定清空全部操作日志吗？此操作不可恢复。'))) return
    setClearBusy(true)
    try {
      const result = await api.delete<{ message: string; count: number }>('/logs')
      toast.push(result.message, 'success')
      setDetail(null)
      setDetailLoading(false)
      if (page === 1) {
        await load()
      } else {
        setPage(1)
      }
    } catch (err) {
      toast.push((err as Error).message, 'error')
    } finally {
      setClearBusy(false)
    }
  }

  return (
    <div className="page-stack">
      <section className="page-intro">
        <div>
          <div className="intro-kicker"><ScrollText size={14} /> 系统管理 · 操作审计</div>
          <h2>操作日志与代码定位</h2>
          <p>记录系统中的每一个 API 操作、执行结果、请求参数以及对应的代码文件、函数和行号。</p>
        </div>
        <div className="intro-actions">
          <button type="button" className="btn btn-danger" onClick={clearLogs} disabled={clearBusy}>
            <Trash2 size={16} /> {clearBusy ? '清空中…' : '清空日志'}
          </button>
          <button type="button" className="btn btn-secondary" onClick={() => load()}>
            <RefreshCw size={16} /> 刷新日志
          </button>
        </div>
      </section>

      <section className="card filter-card">
        <div className="filter-row">
          <div className="search-field">
            <Search size={16} />
            <input
              value={search}
              onChange={(event) => { setSearch(event.target.value); setPage(1) }}
              placeholder="搜索操作、路径、请求 ID 或代码文件"
            />
          </div>
          <select value={level} onChange={(event) => { setLevel(event.target.value); setPage(1) }}>
            <option value="">全部级别</option>
            <option value="info">INFO</option>
            <option value="warning">WARN</option>
            <option value="error">ERROR</option>
          </select>
          <select value={method} onChange={(event) => {
            const next = event.target.value
            setMethod(next)
            if (next === 'GET') setIncludeReads(true)
            setPage(1)
          }}>
            <option value="">全部方法</option>
            <option value="GET">GET</option>
            <option value="POST">POST</option>
            <option value="PUT">PUT</option>
            <option value="DELETE">DELETE</option>
          </select>
          <select value={module} onChange={(event) => { setModule(event.target.value); setPage(1) }}>
            <option value="">全部模块</option>
            {modules.map((item) => (
              <option key={item} value={item}>{MODULE_LABELS[item] || item}</option>
            ))}
          </select>
          <select value={statusGroup} onChange={(event) => { setStatusGroup(event.target.value); setPage(1) }}>
            <option value="">全部状态</option>
            <option value="success">成功（2xx/3xx）</option>
            <option value="client_error">客户端错误（4xx）</option>
            <option value="server_error">服务端错误（5xx）</option>
          </select>
          <label className="logs-read-toggle">
            <input
              type="checkbox"
              checked={includeReads}
              onChange={(event) => { setIncludeReads(event.target.checked); setPage(1) }}
            />
            <span>显示查询日志</span>
          </label>
        </div>
      </section>

      <section className="card table-card">
        {loading ? (
          <PageLoading />
        ) : items.length === 0 ? (
          <EmptyState
            icon={<ScrollText size={26} />}
            title="当前没有操作日志"
            description="执行任意新增、修改、删除或查询操作后，这里会自动记录操作内容和代码位置。"
          />
        ) : (
          <>
            <div className="table-wrap">
              <table className="data-table logs-table">
                <thead>
                  <tr>
                    <th>时间</th>
                    <th>级别</th>
                    <th>操作</th>
                    <th>状态</th>
                    <th>代码位置</th>
                    <th>来源 IP</th>
                    <th className="th-actions">操作</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((log) => (
                    <tr key={log.id}>
                      <td>
                        <div className="cell-primary">
                          <span>{formatDateTime(log.created_at, true)}</span>
                          <span className="cell-sub mono">{log.request_id.slice(0, 12)}</span>
                        </div>
                      </td>
                      <td><Badge tone={levelTone(log.level)} dot>{levelLabel(log.level)}</Badge></td>
                      <td>
                        <div className="cell-primary">
                          <code className="log-action-code">{log.action}</code>
                          <span className="cell-sub mono">{log.method} {log.path}</span>
                          {log.module === 'install' && log.message && (
                            <span className="cell-sub log-message" title={log.message}>{log.message}</span>
                          )}
                          {log.error_message && <span className="cell-sub error-text">{log.error_message}</span>}
                        </div>
                      </td>
                      <td>
                        <div className="cell-primary">
                          <span className="inline-badges">
                            <Badge tone={statusTone(log.status_code)}>{log.status_code}</Badge>
                            {log.duration_ms !== null && <span className="cell-sub">{log.duration_ms} ms</span>}
                          </span>
                        </div>
                      </td>
                      <td>
                        {log.code_location ? (
                          <div className="cell-primary">
                            <code className="log-code-location" title={log.code_location}>{log.code_location}</code>
                            <span className="cell-sub mono">{log.code_function}()</span>
                          </div>
                        ) : (
                          <span className="muted">未记录代码位置</span>
                        )}
                      </td>
                      <td><span className="mono">{log.client_ip || '—'}</span></td>
                      <td>
                        <div className="row-actions">
                          <button type="button" className="icon-btn" onClick={() => openDetail(log)} title="查看日志详情">
                            <Eye size={16} />
                          </button>
                          <button
                            type="button"
                            className="icon-btn danger"
                            onClick={() => deleteLog(log)}
                            disabled={deletingId === log.id}
                            title="删除日志"
                          >
                            <Trash2 size={16} />
                          </button>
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
        title={detail ? `日志详情 · ${detail.action}` : '日志详情'}
        subtitle={detail ? `${detail.method} ${detail.path} · ${formatDateTime(detail.created_at, true)}` : undefined}
        size="xl"
        footer={detail ? (
          <>
            <button type="button" className="btn btn-danger" onClick={() => deleteLog(detail)} disabled={deletingId === detail.id}>
              <Trash2 size={15} /> {deletingId === detail.id ? '删除中…' : '删除日志'}
            </button>
            <span className="footer-spacer" />
            <button type="button" className="btn btn-secondary" onClick={() => { setDetail(null); setDetailLoading(false) }}>关闭</button>
          </>
        ) : undefined}
      >
        {detailLoading || !detail ? <PageLoading /> : (
          <div className="detail-stack">
            <div className="detail-grid">
              <div className="detail-item"><span>日志级别</span><Badge tone={levelTone(detail.level)} dot>{levelLabel(detail.level)}</Badge></div>
              <div className="detail-item"><span>业务模块</span><strong>{MODULE_LABELS[detail.module] || detail.module}</strong></div>
              <div className="detail-item"><span>请求方法</span><code>{detail.method}</code></div>
              <div className="detail-item"><span>HTTP 状态码</span><Badge tone={statusTone(detail.status_code)}>{detail.status_code}</Badge></div>
              <div className="detail-item"><span>执行耗时</span><strong>{detail.duration_ms !== null ? `${detail.duration_ms} ms` : '—'}</strong></div>
              <div className="detail-item"><span>来源 IP</span><code>{detail.client_ip || '—'}</code></div>
              <div className="detail-item"><span>请求 ID</span><code>{detail.request_id}</code></div>
              <div className="detail-item"><span>关联对象 ID</span><strong>{detail.entity_id ?? '—'}</strong></div>
              <div className="detail-item"><span>请求路径</span><code>{detail.path}</code></div>
              <div className="detail-item"><span>接口标识</span><code>{detail.endpoint || '—'}</code></div>
            </div>

            {detail.code_location ? (
              <div className="inline-alert inline-alert-info log-location-banner">
                <Code2 size={18} />
                <div className="log-location-copy">
                  <strong>代码位置</strong>
                  <code>{detail.code_location}</code>
                  <span>函数：{detail.code_function || '—'}</span>
                </div>
                <button type="button" className="btn btn-sm btn-secondary" onClick={copyLocation}>
                  {copied ? <><Copy size={14} /> 已复制</> : <><Copy size={14} /> 复制代码位置</>}
                </button>
              </div>
            ) : (
              <div className="inline-alert inline-alert-warning">
                <ShieldAlert size={18} /><span>该操作没有绑定到具体的路由处理函数，可能是不存在的接口。</span>
              </div>
            )}

            {detail.operation_trace && detail.operation_trace.length > 0 && (
              <div className="detail-section">
                <div className="section-title-row">
                  <h3>执行过程</h3>
                  <span className="muted">共 {detail.operation_trace.length} 步</span>
                </div>
                <div className="operation-timeline">
                  {detail.operation_trace.map((step) => (
                    <div className="operation-step" key={`${step.sequence}-${step.action}`}>
                      <div className="operation-step-head">
                        <Badge tone={levelTone(step.level)}>{step.sequence}</Badge>
                        <code>{step.action}</code>
                        <Badge tone={statusTone(step.status_code)}>{step.status_code}</Badge>
                        {step.duration_ms !== null && step.duration_ms !== undefined && <span className="muted">{step.duration_ms} ms</span>}
                        <span className="muted operation-step-time">{formatDateTime(step.time, true)}</span>
                      </div>
                      <p className="operation-step-message">{step.message}</p>
                      {step.code_location && (
                        <code className="operation-step-code">
                          {step.code_location} · {step.code_function || '—'}()
                        </code>
                      )}
                      {step.request !== null && step.request !== undefined && (
                        <div className="operation-step-block">
                          <span>请求/参数</span>
                          <pre className="body-preview">{JSON.stringify(step.request, null, 2)}</pre>
                        </div>
                      )}
                      {step.response !== null && step.response !== undefined && (
                        <div className="operation-step-block">
                          <span>结果/输出</span>
                          <pre className="body-preview">{JSON.stringify(step.response, null, 2)}</pre>
                        </div>
                      )}
                      {step.error_message && (
                        <div className="inline-alert inline-alert-danger">
                          <ShieldAlert size={17} /><span>{step.error_message}</span>
                        </div>
                      )}
                      {step.traceback && (
                        <details className="operation-step-traceback">
                          <summary>异常堆栈</summary>
                          <pre className="body-preview log-traceback">{step.traceback}</pre>
                        </details>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            )}

            <div className="detail-section">
              <h3>操作说明</h3>
              <p className="detail-paragraph">{detail.message || '暂无内容'}</p>
            </div>

            {detail.error_message && (
              <div className="inline-alert inline-alert-danger">
                <ShieldAlert size={18} /><span>{detail.error_message}</span>
              </div>
            )}

            <div className="detail-section">
              <h3>请求参数</h3>
              <pre className="body-preview">{formatPayload(detail.request_payload)}</pre>
            </div>
            <div className="detail-section">
              <h3>响应结果</h3>
              <pre className="body-preview">{formatPayload(detail.response_payload)}</pre>
            </div>
            {detail.traceback && (
              <div className="detail-section">
                <h3>异常堆栈</h3>
                <pre className="body-preview log-traceback">{detail.traceback}</pre>
              </div>
            )}
          </div>
        )}
      </Modal>
    </div>
  )
}
