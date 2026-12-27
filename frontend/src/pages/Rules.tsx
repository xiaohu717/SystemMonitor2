import { useCallback, useEffect, useState, type FormEvent } from 'react'
import {
  AlertTriangle,
  Clock3,
  Code2,
  FileCode2,
  FolderX,
  KeyRound,
  Languages,
  Pencil,
  Plus,
  RefreshCw,
  ShieldCheck,
  SlidersHorizontal,
  Trash2,
} from 'lucide-react'
import { api } from '../api/client'
import type { LanguageRule, MonitorRule, MonitoredSystem, Paginated } from '../types'
import { formatInterval, formatRelative } from '../utils/format'
import { translateText } from '../i18n/runtime'
import { Badge } from '../components/StatusBadge'
import { EmptyState } from '../components/EmptyState'
import { Modal } from '../components/Modal'
import { PageLoading } from '../components/LoadingState'
import { AgentSetupModal } from '../components/AgentSetupModal'
import { useToast } from '../components/Toast'

interface RuleForm {
  include_patterns: string
  exclude_patterns: string
  interval_seconds: string
  stable_checks: string
  session_window_minutes: string
  enabled: boolean
}

interface LanguageRuleForm {
  name: string
  language_key: string
  description: string
  include_patterns: string
  exclude_patterns: string
  interval_seconds: string
  stable_checks: string
  session_window_minutes: string
  apply_to_systems: boolean
}

const EMPTY_LANGUAGE_FORM: LanguageRuleForm = {
  name: '',
  language_key: '',
  description: '',
  include_patterns: '*.py\n*.json\n*.yaml',
  exclude_patterns: 'logs/**\ntemp/**\ncache/**',
  interval_seconds: '300',
  stable_checks: '3',
  session_window_minutes: '30',
  apply_to_systems: true,
}

export function Rules() {
  const [rules, setRules] = useState<MonitorRule[]>([])
  const [systems, setSystems] = useState<MonitoredSystem[]>([])
  const [languageRules, setLanguageRules] = useState<LanguageRule[]>([])
  const [view, setView] = useState<'systems' | 'languages'>('systems')
  const [loading, setLoading] = useState(true)
  const [editing, setEditing] = useState<MonitorRule | null>(null)
  const [form, setForm] = useState<RuleForm | null>(null)
  const [saving, setSaving] = useState(false)
  const [togglingId, setTogglingId] = useState<number | null>(null)
  const [setupTarget, setSetupTarget] = useState<{ id: number; name: string } | null>(null)
  const [languageModalOpen, setLanguageModalOpen] = useState(false)
  const [editingLanguage, setEditingLanguage] = useState<LanguageRule | null>(null)
  const [languageForm, setLanguageForm] = useState<LanguageRuleForm>(EMPTY_LANGUAGE_FORM)
  const [savingLanguage, setSavingLanguage] = useState(false)
  const toast = useToast()

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const [ruleData, systemData, languageData] = await Promise.all([
        api.get<Paginated<MonitorRule>>('/rules', { per_page: 100 }),
        api.get<Paginated<MonitoredSystem>>('/systems', { per_page: 100 }),
        api.get<Paginated<LanguageRule>>('/language-rules', { per_page: 100 }),
      ])
      setRules(ruleData.items)
      setSystems(systemData.items)
      setLanguageRules(languageData.items)
    } catch (err) {
      toast.push((err as Error).message, 'error')
    } finally {
      setLoading(false)
    }
  }, [toast])

  useEffect(() => { load() }, [load])

  const lines = (text: string) => text.split(/\r?\n|,/).map((item) => item.trim()).filter(Boolean)

  const openEdit = (rule: MonitorRule) => {
    setEditing(rule)
    setForm({
      include_patterns: rule.include_patterns.join('\n'),
      exclude_patterns: rule.exclude_patterns.join('\n'),
      interval_seconds: String(rule.interval_seconds),
      stable_checks: String(rule.stable_checks),
      session_window_minutes: String(rule.session_window_minutes),
      enabled: rule.enabled,
    })
  }

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    if (!editing || !form) return
    setSaving(true)
    try {
      const result = await api.put<{ rule: MonitorRule; message: string; agent_install_required: boolean; agent_update_required: boolean }>(`/rules/${editing.id}`, {
        include_patterns: lines(form.include_patterns),
        exclude_patterns: lines(form.exclude_patterns),
        interval_seconds: Number(form.interval_seconds),
        stable_checks: Number(form.stable_checks),
        session_window_minutes: Number(form.session_window_minutes),
        enabled: form.enabled,
      })
      const system = systems.find((item) => item.id === result.rule.system_id)
      toast.push(result.message, result.agent_install_required ? 'warning' : 'success')
      setEditing(null)
      setForm(null)
      await load()
      if (result.agent_install_required || result.agent_update_required) {
        setSetupTarget({ id: result.rule.system_id, name: system?.name || '' })
      }
    } catch (err) {
      toast.push((err as Error).message, 'error')
    } finally {
      setSaving(false)
    }
  }

  const toggle = async (rule: MonitorRule) => {
    setTogglingId(rule.id)
    try {
      const result = await api.put<{ rule: MonitorRule; message: string; agent_install_required: boolean; agent_update_required: boolean }>(`/rules/${rule.id}`, { enabled: !rule.enabled })
      setRules((current) => current.map((item) => item.id === rule.id ? result.rule : item))
      toast.push(result.message, result.agent_install_required ? 'warning' : 'success')
      if (result.agent_install_required || result.agent_update_required) {
        setSetupTarget({ id: rule.system_id, name: rule.system_name || '' })
      }
    } catch (err) {
      toast.push((err as Error).message, 'error')
    } finally {
      setTogglingId(null)
    }
  }

  const openLanguageCreate = () => {
    setEditingLanguage(null)
    setLanguageForm(EMPTY_LANGUAGE_FORM)
    setLanguageModalOpen(true)
  }

  const openLanguageEdit = (rule: LanguageRule) => {
    setEditingLanguage(rule)
    setLanguageForm({
      name: rule.name,
      language_key: rule.language_key,
      description: rule.description || '',
      include_patterns: rule.include_patterns.join('\n'),
      exclude_patterns: rule.exclude_patterns.join('\n'),
      interval_seconds: String(rule.interval_seconds),
      stable_checks: String(rule.stable_checks),
      session_window_minutes: String(rule.session_window_minutes),
      apply_to_systems: rule.systems_count > 0,
    })
    setLanguageModalOpen(true)
  }

  const submitLanguage = async (event: FormEvent) => {
    event.preventDefault()
    setSavingLanguage(true)
    try {
      const payload = {
        name: languageForm.name,
        language_key: languageForm.language_key,
        description: languageForm.description,
        include_patterns: lines(languageForm.include_patterns),
        exclude_patterns: lines(languageForm.exclude_patterns),
        interval_seconds: Number(languageForm.interval_seconds),
        stable_checks: Number(languageForm.stable_checks),
        session_window_minutes: Number(languageForm.session_window_minutes),
        apply_to_systems: languageForm.apply_to_systems,
      }
      const result = editingLanguage
        ? await api.put<{ rule: LanguageRule; message: string; applied_systems: number }>(`/language-rules/${editingLanguage.id}`, payload)
        : await api.post<{ rule: LanguageRule; message: string; applied_systems: number }>('/language-rules', payload)
      toast.push(result.message, 'success')
      setLanguageModalOpen(false)
      setEditingLanguage(null)
      await load()
    } catch (err) {
      toast.push((err as Error).message, 'error')
    } finally {
      setSavingLanguage(false)
    }
  }

  const deleteLanguage = async (rule: LanguageRule) => {
    if (rule.builtin) return
    if (!window.confirm(translateText(`确定删除开发语言规则“${rule.name}”吗？`))) return
    try {
      const result = await api.delete<{ message: string }>(`/language-rules/${rule.id}`)
      toast.push(result.message, 'success')
      await load()
    } catch (err) {
      toast.push((err as Error).message, 'error')
    }
  }

  return (
    <div className="page-stack">
      <section className="page-intro">
        <div>
          <div className="intro-kicker"><SlidersHorizontal size={14} /> 第一层 · 自动检测策略</div>
          <h2>配置业务系统与开发语言默认监控规则</h2>
          <p>每个开发语言都有独立默认规则；新增系统自动套用对应语言规则，修改语言规则时可同步更新现有系统。</p>
        </div>
        <div className="intro-actions">
          {view === 'languages' && (
            <button type="button" className="btn btn-primary" onClick={openLanguageCreate}><Plus size={16} /> 新增语言规则</button>
          )}
          <button type="button" className="btn btn-secondary" onClick={() => load()}><RefreshCw size={16} /> 刷新规则</button>
        </div>
      </section>

      <div className="segmented-tabs">
        <button type="button" className={view === 'systems' ? 'active' : ''} onClick={() => setView('systems')}>
          <SlidersHorizontal size={15} /> 业务系统规则 <span>{rules.length}</span>
        </button>
        <button type="button" className={view === 'languages' ? 'active' : ''} onClick={() => setView('languages')}>
          <Languages size={15} /> 开发语言默认规则 <span>{languageRules.length}</span>
        </button>
      </div>

      {loading ? <div className="card"><PageLoading /></div> : view === 'systems' ? (
        rules.length === 0 ? (
          <div className="card"><EmptyState icon={<SlidersHorizontal size={26} />} title="暂无监控规则" description="新增业务系统后会自动生成默认规则。" /></div>
        ) : (
          <div className="rule-grid">
            {rules.map((rule) => {
              const system = systems.find((item) => item.id === rule.system_id)
              const hasAgentIssue = rule.enabled && (!system?.agent.installed || system.agent.update_available)
              return (
                <article className={`card rule-card ${rule.enabled ? '' : 'rule-disabled'}`} key={rule.id}>
                  <div className="rule-card-head">
                    <div className="rule-title-wrap">
                      <div className="rule-icon"><SlidersHorizontal size={18} /></div>
                      <div>
                        <h3>{rule.system_name}</h3>
                        <p>{system ? `${system.owner} · ${system.language} · ${system.server?.name} · ${system.deployment_path}` : `业务系统 #${rule.system_id}`}</p>
                      </div>
                    </div>
                    <button type="button" className={`switch ${rule.enabled ? 'switch-on' : ''}`} onClick={() => toggle(rule)} disabled={togglingId === rule.id} aria-label={rule.enabled ? '停用监控' : '启用监控'} aria-pressed={rule.enabled}><span /></button>
                  </div>
                  <div className="rule-status-line">
                    <Badge tone={rule.enabled ? 'success' : 'neutral'} dot>{rule.enabled ? '监控已启用' : '监控已停用'}</Badge>
                    <span>上次执行：{formatRelative(rule.last_run_at)}</span>
                  </div>
                  {hasAgentIssue && (
                    <button type="button" className="agent-warning" onClick={() => setSetupTarget({ id: rule.system_id, name: rule.system_name || '' })}>
                      <AlertTriangle size={16} />
                      <span>{!system?.agent.installed ? '检测代理尚未安装，点击查看部署命令' : `检测代理 v${system?.agent.version} 与最新 v${system?.agent.latest_version} 不一致，点击更新`}</span>
                      <KeyRound size={15} />
                    </button>
                  )}
                  <div className="rule-metrics">
                    <div><Clock3 size={15} /><span>检测间隔</span><strong>{formatInterval(rule.interval_seconds)}</strong></div>
                    <div><ShieldCheck size={15} /><span>稳定判定</span><strong>{rule.stable_checks} 次无变化</strong></div>
                    <div><FolderX size={15} /><span>会话窗口</span><strong>{rule.session_window_minutes} 分钟</strong></div>
                  </div>
                  <div className="pattern-section">
                    <div className="pattern-group"><div className="pattern-label"><FileCode2 size={14} /> 监控文件类型</div><div className="pattern-list">{rule.include_patterns.map((pattern) => <code className="pattern-chip include" key={pattern}>{pattern}</code>)}</div></div>
                    <div className="pattern-group"><div className="pattern-label"><FolderX size={14} /> 排除目录 / 路径</div><div className="pattern-list">{rule.exclude_patterns.length ? rule.exclude_patterns.map((pattern) => <code className="pattern-chip exclude" key={pattern}>{pattern}</code>) : <span className="muted">不排除任何目录</span>}</div></div>
                  </div>
                  <div className="rule-card-footer">
                    <span className="muted">代理在目标服务器本地计算 SHA256 后上报</span>
                    <button type="button" className="btn btn-secondary btn-sm" onClick={() => openEdit(rule)}><Pencil size={14} /> 编辑规则</button>
                  </div>
                </article>
              )
            })}
          </div>
        )
      ) : (
        languageRules.length === 0 ? (
          <div className="card"><EmptyState icon={<Languages size={26} />} title="暂无开发语言默认规则" description="点击新增语言规则，为不同开发语言配置默认监控文件类型和排除目录。" action={<button type="button" className="btn btn-primary" onClick={openLanguageCreate}><Plus size={16} /> 新增语言规则</button>} /></div>
        ) : (
          <div className="rule-grid language-rule-grid">
            {languageRules.map((rule) => (
              <article className="card rule-card language-rule-card" key={rule.id}>
                <div className="rule-card-head">
                  <div className="rule-title-wrap">
                    <div className="rule-icon language-rule-icon"><Code2 size={18} /></div>
                    <div>
                      <h3>{rule.name} <Badge tone={rule.builtin ? 'info' : 'violet'}>{rule.builtin ? '系统内置' : '自定义'}</Badge></h3>
                      <p>{rule.language_key} · {rule.description || '开发语言默认监控规则'}</p>
                    </div>
                  </div>
                </div>
                <div className="rule-status-line">
                  <Badge tone={rule.systems_count > 0 ? 'success' : 'neutral'} dot>{rule.systems_count} 个系统</Badge>
                  <span>{rule.system_names.length ? rule.system_names.slice(0, 3).join('、') : '当前没有使用该语言的系统'}</span>
                </div>
                <div className="rule-metrics">
                  <div><Clock3 size={15} /><span>检测间隔</span><strong>{formatInterval(rule.interval_seconds)}</strong></div>
                  <div><ShieldCheck size={15} /><span>稳定判定</span><strong>{rule.stable_checks} 次无变化</strong></div>
                  <div><FolderX size={15} /><span>会话窗口</span><strong>{rule.session_window_minutes} 分钟</strong></div>
                </div>
                <div className="pattern-section">
                  <div className="pattern-group"><div className="pattern-label"><FileCode2 size={14} /> 监控文件类型</div><div className="pattern-list">{rule.include_patterns.map((pattern) => <code className="pattern-chip include" key={pattern}>{pattern}</code>)}</div></div>
                  <div className="pattern-group"><div className="pattern-label"><FolderX size={14} /> 排除目录 / 路径</div><div className="pattern-list">{rule.exclude_patterns.length ? rule.exclude_patterns.map((pattern) => <code className="pattern-chip exclude" key={pattern}>{pattern}</code>) : <span className="muted">不排除任何目录</span>}</div></div>
                </div>
                <div className="rule-card-footer">
                  <span className="muted">新增 {rule.name} 系统时自动套用此规则</span>
                  <div className="row-actions">
                    {!rule.builtin && <button type="button" className="icon-btn danger" onClick={() => deleteLanguage(rule)} title="删除开发语言规则"><Trash2 size={16} /></button>}
                    <button type="button" className="btn btn-secondary btn-sm" onClick={() => openLanguageEdit(rule)}><Pencil size={14} /> 编辑规则</button>
                  </div>
                </div>
              </article>
            ))}
          </div>
        )
      )}

      <Modal
        open={Boolean(editing && form)}
        onClose={() => { setEditing(null); setForm(null) }}
        title={editing ? `编辑监控规则 · ${editing.system_name}` : '编辑监控规则'}
        subtitle="包含规则支持通配符；排除规则匹配相对部署目录的路径。"
        size="lg"
        footer={<><button type="button" className="btn btn-ghost" onClick={() => { setEditing(null); setForm(null) }}>取消</button><button type="submit" form="rule-form" className="btn btn-primary" disabled={saving}>{saving ? '保存中…' : '保存规则'}</button></>}
      >
        {form && (
          <form id="rule-form" className="form-grid" onSubmit={submit}>
            <label className="field"><span>检测间隔（秒） <em>*</em></span><input type="number" min={10} max={86400} required value={form.interval_seconds} onChange={(event) => setForm({ ...form, interval_seconds: event.target.value })} /><small className="field-hint">300 秒 = 5 分钟，建议结合目录规模配置。</small></label>
            <label className="field"><span>连续无变化次数 <em>*</em></span><input type="number" min={1} max={20} required value={form.stable_checks} onChange={(event) => setForm({ ...form, stable_checks: event.target.value })} /><small className="field-hint">满足后变更会话标记为“已稳定”。</small></label>
            <label className="field"><span>会话合并窗口（分钟） <em>*</em></span><input type="number" min={1} max={1440} required value={form.session_window_minutes} onChange={(event) => setForm({ ...form, session_window_minutes: event.target.value })} /><small className="field-hint">窗口内连续变化合并为一次变更会话。</small></label>
            <div className="field field-switch"><span>启用自动检测</span><button type="button" className={`switch ${form.enabled ? 'switch-on' : ''}`} onClick={() => setForm({ ...form, enabled: !form.enabled })} aria-pressed={form.enabled}><span /></button><small className="field-hint">开启后检测代理按间隔自动扫描。</small></div>
            <label className="field form-span-2"><span>需要监控的文件类型 <em>*</em></span><textarea rows={4} required value={form.include_patterns} onChange={(event) => setForm({ ...form, include_patterns: event.target.value })} placeholder={'*.exe\n*.dll\n*.py\n*.jar\n*.so'} className="mono-input" /><small className="field-hint">每行一个通配符；无斜杠的规则匹配文件名。</small></label>
            <label className="field form-span-2"><span>排除目录 / 路径</span><textarea rows={4} value={form.exclude_patterns} onChange={(event) => setForm({ ...form, exclude_patterns: event.target.value })} placeholder={'logs/**\ntemp/**\ncache/**\n__pycache__/**'} className="mono-input" /><small className="field-hint">被排除目录下的文件不参与文件清单与部署指纹计算。</small></label>
          </form>
        )}
      </Modal>

      <Modal
        open={languageModalOpen}
        onClose={() => { setLanguageModalOpen(false); setEditingLanguage(null) }}
        title={editingLanguage ? `编辑开发语言规则 · ${editingLanguage.name}` : '新增开发语言规则'}
        subtitle="每个开发语言维护自己的默认文件类型、排除目录、检测间隔和稳定判定。"
        size="lg"
        footer={<><button type="button" className="btn btn-ghost" onClick={() => { setLanguageModalOpen(false); setEditingLanguage(null) }}>取消</button><button type="submit" form="language-rule-form" className="btn btn-primary" disabled={savingLanguage}>{savingLanguage ? '保存中…' : '保存语言规则'}</button></>}
      >
        <form id="language-rule-form" className="form-grid" onSubmit={submitLanguage}>
          <label className="field">
            <span>开发语言名称 <em>*</em></span>
            <input required value={languageForm.name} onChange={(event) => setLanguageForm({ ...languageForm, name: event.target.value })} placeholder="例如 Java / Python / Rust" />
          </label>
          <label className="field">
            <span>开发语言标识</span>
            <input value={languageForm.language_key} disabled={Boolean(editingLanguage)} onChange={(event) => setLanguageForm({ ...languageForm, language_key: event.target.value })} placeholder="留空自动生成，例如 python" className="mono-input" />
            <small className="field-hint">用于匹配业务系统中的开发语言，创建后不可修改。</small>
          </label>
          <label className="field form-span-2">
            <span>规则说明</span>
            <input value={languageForm.description} onChange={(event) => setLanguageForm({ ...languageForm, description: event.target.value })} placeholder="说明此开发语言默认监控哪些文件和目录" />
          </label>
          <label className="field"><span>检测间隔（秒） <em>*</em></span><input type="number" min={10} max={86400} required value={languageForm.interval_seconds} onChange={(event) => setLanguageForm({ ...languageForm, interval_seconds: event.target.value })} /></label>
          <label className="field"><span>连续无变化次数 <em>*</em></span><input type="number" min={1} max={20} required value={languageForm.stable_checks} onChange={(event) => setLanguageForm({ ...languageForm, stable_checks: event.target.value })} /></label>
          <label className="field"><span>会话合并窗口（分钟） <em>*</em></span><input type="number" min={1} max={1440} required value={languageForm.session_window_minutes} onChange={(event) => setLanguageForm({ ...languageForm, session_window_minutes: event.target.value })} /></label>
          <div className="field checkbox-field">
            <span>应用到现有系统</span>
            <label className="checkbox-row">
              <input type="checkbox" checked={languageForm.apply_to_systems} onChange={(event) => setLanguageForm({ ...languageForm, apply_to_systems: event.target.checked })} />
              <span>保存后同步应用到现有同语言业务系统</span>
              <Badge tone="info">{editingLanguage?.systems_count || 0}</Badge>
            </label>
          </div>
          <label className="field form-span-2"><span>默认监控文件类型 <em>*</em></span><textarea rows={4} required value={languageForm.include_patterns} onChange={(event) => setLanguageForm({ ...languageForm, include_patterns: event.target.value })} placeholder={'*.py\n*.json\n*.yaml'} className="mono-input" /></label>
          <label className="field form-span-2"><span>默认排除目录 / 路径</span><textarea rows={4} value={languageForm.exclude_patterns} onChange={(event) => setLanguageForm({ ...languageForm, exclude_patterns: event.target.value })} placeholder={'logs/**\ntemp/**\ncache/**'} className="mono-input" /></label>
        </form>
      </Modal>

      <AgentSetupModal open={Boolean(setupTarget)} systemId={setupTarget?.id || null} systemName={setupTarget?.name} onClose={() => setSetupTarget(null)} onRotated={load} onDeployed={load} />
    </div>
  )
}