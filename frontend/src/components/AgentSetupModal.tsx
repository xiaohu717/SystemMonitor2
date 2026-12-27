import { useCallback, useEffect, useState } from 'react'
import { AlertTriangle, Check, CheckCircle2, Copy, Download, Monitor, RefreshCw, ShieldCheck, Terminal } from 'lucide-react'
import { api, apiUrl } from '../api/client'
import type { AgentSetup } from '../types'
import { copyText } from '../utils/format'
import { translateText } from '../i18n/runtime'
import { Modal } from './Modal'
import { Badge } from './StatusBadge'
import { useToast } from './Toast'

interface AgentSetupModalProps {
  open: boolean
  systemId?: number | null
  systemName?: string
  serverId?: number | null
  serverName?: string
  onClose: () => void
  onRotated?: () => void
  onDeployed?: () => void
}

interface AgentSetupResponse {
  agent_setup: AgentSetup
  agent?: { installed: boolean; online: boolean }
  can_remote_install?: boolean
  server_name?: string | null
  server_ip?: string | null
  server_os_type?: string | null
  connection_type?: string | null
  connection_label?: string | null
  has_remote_credentials?: boolean
  shared_agent?: boolean
  systems_count?: number
  enabled_systems_count?: number
}

type TabKey = 'linux' | 'windows'

interface InstallProgressStep {
  sequence: number
  time: string
  level: 'info' | 'warning' | 'error'
  action: string
  message: string
  status_code: number
  duration_ms?: number | null
  request?: unknown
  response?: unknown
  error_message?: string | null
  code_location?: string | null
}

interface InstallOperation {
  request_id: string
  status: 'pending' | 'in_progress' | 'completed' | 'failed'
  level: 'info' | 'warning' | 'error'
  message: string
  duration_ms: number | null
  steps: InstallProgressStep[]
}

function createOperationId() {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID().replace(/-/g, '')
  }
  return `op${Date.now()}${Math.random().toString(16).slice(2)}`.replace(/[^A-Za-z0-9]/g, '')
}

function objectText(value: unknown, key: string) {
  if (!value || typeof value !== 'object') return null
  const field = (value as Record<string, unknown>)[key]
  return typeof field === 'string' && field.trim() ? field : null
}

function operationStatusLabel(status: InstallOperation['status']) {
  if (status === 'completed') return '已完成'
  if (status === 'failed') return '执行失败'
  if (status === 'in_progress') return '执行中'
  return '准备中'
}

export function AgentSetupModal({ open, systemId, systemName, serverId, serverName, onClose, onRotated, onDeployed }: AgentSetupModalProps) {
  const [setup, setSetup] = useState<AgentSetup | null>(null)
  const [loading, setLoading] = useState(false)
  const [rotating, setRotating] = useState(false)
  const [deploying, setDeploying] = useState(false)
  const [tab, setTab] = useState<TabKey>('linux')
  const [copied, setCopied] = useState('')
  const [error, setError] = useState('')
  const [canRemoteInstall, setCanRemoteInstall] = useState(false)
  const [agentInstalled, setAgentInstalled] = useState(false)
  const [remoteServerName, setRemoteServerName] = useState('')
  const [remoteServerIp, setRemoteServerIp] = useState('')
  const [remoteConnectionLabel, setRemoteConnectionLabel] = useState('')
  const [remoteConnectionType, setRemoteConnectionType] = useState('')
  const [sharedAgent, setSharedAgent] = useState(false)
  const [systemsCount, setSystemsCount] = useState(0)
  const targetBase = serverId ? `/servers/${serverId}` : systemId ? `/systems/${systemId}` : ''
  const [deployMessage, setDeployMessage] = useState('')
  const [deployError, setDeployError] = useState('')
  const [installOperation, setInstallOperation] = useState<InstallOperation | null>(null)
  const toast = useToast()

  const loadSetup = useCallback(async (initial = false) => {
    if (!targetBase) return
    if (initial) setLoading(true)
    try {
      const data = await api.get<AgentSetupResponse>(`${targetBase}/agent-setup`)
      setSetup(data.agent_setup)
      setCanRemoteInstall(Boolean(data.can_remote_install))
      setAgentInstalled(Boolean(data.agent?.installed))
      setRemoteServerName(data.server_name || '')
      setRemoteServerIp(data.server_ip || '')
      setRemoteConnectionLabel(data.connection_label || '')
      setRemoteConnectionType(data.connection_type || '')
      setSharedAgent(Boolean(data.shared_agent))
      setSystemsCount(Number(data.systems_count || 0))
      setError('')
      if (initial) setTab(data.server_os_type === 'windows' ? 'windows' : 'linux')
    } catch (err) {
      setError((err as Error).message)
    } finally {
      if (initial) setLoading(false)
    }
  }, [targetBase])

  useEffect(() => {
    if (!open || !targetBase) return
    setSetup(null)
    setError('')
    setDeployMessage('')
    setDeployError('')
    setInstallOperation(null)
    setCanRemoteInstall(false)
    setAgentInstalled(false)
    setRemoteServerName('')
    setRemoteServerIp('')
    setRemoteConnectionLabel('')
    setRemoteConnectionType('')
    setSharedAgent(false)
    setSystemsCount(0)
    loadSetup(true)
  }, [open, targetBase, loadSetup])

  const handleCopy = async (key: string, value: string) => {
    const success = await copyText(value)
    if (success) {
      setCopied(key)
      window.setTimeout(() => setCopied(''), 1800)
      toast.push('已复制到剪贴板', 'success')
    } else {
      toast.push('复制失败，请手动选择文本复制', 'error')
    }
  }

  const rotate = async () => {
    if (!targetBase) return
    if (!window.confirm(translateText('轮换令牌后，已安装的检测代理将无法继续上报，必须使用新令牌重新部署。确定继续？'))) return
    setRotating(true)
    try {
      const data = await api.post<{ agent_setup: AgentSetup; message: string }>(`${targetBase}/rotate-agent-token`)
      setSetup(data.agent_setup)
      setAgentInstalled(false)
      setDeployMessage('')
      toast.push(data.message, 'success')
      onRotated?.()
    } catch (err) {
      toast.push((err as Error).message, 'error')
    } finally {
      setRotating(false)
    }
  }

  const remoteInstall = async () => {
    if (!targetBase) return
    const operationId = createOperationId()
    setDeploying(true)
    setDeployMessage('')
    setDeployError('')
    setInstallOperation({
      request_id: operationId,
      status: 'in_progress',
      level: 'info',
      message: '正在提交安装任务…',
      duration_ms: null,
      steps: [],
    })
    const refreshProgress = async () => {
      try {
        const progress = await api.get<{ operation: InstallOperation }>(`/logs/operation/${operationId}`)
        if (!progress.operation) return
        setInstallOperation((current) => {
          if (!current || current.request_id !== operationId) return progress.operation
          const rank: Record<InstallOperation['status'], number> = { pending: 0, in_progress: 1, completed: 2, failed: 2 }
          if (rank[progress.operation.status] < rank[current.status]) return current
          if (progress.operation.steps.length < current.steps.length) return current
          return progress.operation
        })
      } catch {
        // Keep the current progress visible; the install request itself reports fatal errors.
      }
    }
    await refreshProgress()
    const timer = window.setInterval(refreshProgress, 400)
    try {
      const data = await api.post<{ message: string }>(
        `${targetBase}/deploy-agent`,
        undefined,
        { headers: { 'X-Operation-ID': operationId } },
      )
      await refreshProgress()
      setDeployMessage(data.message)
      toast.push(data.message, 'success')
      await loadSetup(false)
      onDeployed?.()
    } catch (err) {
      const message = (err as Error).message
      setDeployError(message)
      toast.push(message, 'error')
    } finally {
      window.clearInterval(timer)
      await refreshProgress()
      setDeploying(false)
    }
  }

  const isLocalMode = remoteConnectionType === 'local'
  const command = setup ? (tab === 'windows' ? setup.windows_command : setup.linux_command) : ''
  const configText = setup ? JSON.stringify({ server_url: setup.server_url, token: setup.token }, null, 2) : ''
  const completeTokenInText = (value: string | null) => value && setup ? value.replaceAll('smk_***', setup.token) : value

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="部署检测程序"
      subtitle={serverId ? `为服务器 ${serverName || ''} 部署检测程序` : systemName ? `为 ${systemName} 所在服务器部署检测程序` : '安装读取服务端配置的检测代理'}
      size="lg"
    >
      {loading && <div className="loading-state"><span className="spinner" /><span>正在生成安装命令…</span></div>}
      {error && <div className="inline-alert inline-alert-danger"><AlertTriangle size={18} /><span>{error}</span></div>}
      {setup && (
        <div className="setup-flow">
          {sharedAgent && systemsCount > 0 && (
            <div className="inline-alert inline-alert-info">
              <ShieldCheck size={18} />
              <span>该服务器上的多个业务系统共用一个检测程序，安装一次后分别读取各系统配置并按各自规则检测。</span>
              <Badge tone="info">{systemsCount} 个系统</Badge>
            </div>
          )}

          {canRemoteInstall ? (
            <div className="remote-install-card">
              <div className="remote-install-icon"><Download size={22} /></div>
              <div className="remote-install-copy">
                <strong>{agentInstalled ? '重新安装并重置监测数据' : isLocalMode ? '一键安装到本机' : sharedAgent ? '一键安装到服务器（多系统共用）' : '一键安装到目标服务器'}</strong>
                <span className="remote-install-meta">目标服务器：{remoteServerName || '—'} · {remoteServerIp || '—'} · {remoteConnectionLabel || '—'}</span>
                <p>{agentInstalled ? '重新安装将轮换服务器令牌、清空该服务器下所有系统的检测历史并重新建立最新基线。' : isLocalMode ? '将在当前电脑安装一次检测程序，并分别检测该服务器下的所有业务系统。' : sharedAgent ? '将通过服务器连接凭证自动下载并安装一次检测程序，该服务器上的所有业务系统将分别按各自规则检测。' : '将通过服务器连接凭证自动下载并安装检测程序，完成后自动上报首次心跳。'}</p>
                {deployMessage && <span className="remote-install-success"><CheckCircle2 size={15} /> {deployMessage}</span>}
                {deployError && <span className="remote-install-error"><AlertTriangle size={15} /> {deployError}</span>}
              </div>
              <button type="button" className="btn btn-primary" onClick={remoteInstall} disabled={deploying}>
                <Download size={16} className={deploying ? 'pulse' : ''} />
                {deploying ? '正在连接服务器并安装…' : agentInstalled ? '重新安装并重置' : isLocalMode ? '一键安装到本机' : '一键安装到服务器'}
              </button>
            </div>
          ) : (
            <div className="inline-alert inline-alert-info">
              <ShieldCheck size={18} />
              <span>{remoteConnectionType === 'rdp'
                ? 'RDP 模式无法由服务端自动安装检测程序；请通过 RDP 登录目标服务器后执行下方安装命令或下载安装包。'
                : '当前服务器使用 Agent 模式或未配置 SSH/WinRM 凭证，请在目标服务器执行下方安装命令。'}</span>
            </div>
          )}

          {installOperation && (
            <div className={`install-progress-panel ${installOperation.status}`}>
              <div className="install-progress-head">
                <div>
                  <h3>安装执行过程</h3>
                  <p>目标服务器：<strong>{remoteServerName || '—'}</strong>（<code>{remoteServerIp || '—'}</code>）· {remoteConnectionLabel || '—'}</p>
                  <p>操作 ID：<code>{installOperation.request_id.slice(0, 12)}</code></p>
                </div>
                <Badge tone={installOperation.status === 'failed' ? 'danger' : installOperation.status === 'completed' ? 'success' : 'info'} dot>
                  {operationStatusLabel(installOperation.status)}
                </Badge>
              </div>
              {installOperation.steps.length === 0 ? (
                <div className="install-progress-waiting"><RefreshCw size={14} className="spin" /> 正在等待服务端返回执行步骤…</div>
              ) : (
                <ol className="install-steps">
                  {installOperation.steps.map((step, index) => {
                    const command = step.action === 'install.command' ? completeTokenInText(objectText(step.request, 'command')) : null
                    const completeMessage = completeTokenInText(step.message) || ''
                    const stdout = step.action === 'install.command_result' ? completeTokenInText(objectText(step.response, 'stdout')) : null
                    const stderr = step.action === 'install.command_result' ? completeTokenInText(objectText(step.response, 'stderr')) : null
                    const stepError = completeTokenInText(step.error_message || null)
                    const isLatest = index === installOperation.steps.length - 1
                    const running = deploying && isLatest && installOperation.status === 'in_progress'
                    const failed = step.level === 'error' || step.status_code >= 400
                    return (
                      <li key={`${step.sequence}-${step.action}`} className={`install-step ${failed ? 'error' : ''} ${running ? 'running' : ''}`}>
                        <span className="install-step-icon">
                          {running ? <RefreshCw size={14} className="spin" /> : failed ? <AlertTriangle size={14} /> : <CheckCircle2 size={14} />}
                        </span>
                        <div className="install-step-main">
                          <div className="install-step-title">
                            <strong>{completeMessage}</strong>
                            <span>{new Date(step.time).toLocaleTimeString()}</span>
                          </div>
                          {command && (
                            <div className="install-command-row">
                              <pre className="install-step-command">{command}</pre>
                              <button
                                type="button"
                                className="btn btn-sm btn-ghost"
                                onClick={() => handleCopy(`step-command-${index}`, command)}
                              >
                                {copied === `step-command-${index}` ? <Check size={14} /> : <Copy size={14} />}
                                {copied === `step-command-${index}` ? '已复制' : '复制完整命令'}
                              </button>
                            </div>
                          )}
                          {(stdout || stderr) && <pre className={`install-step-output ${stderr ? 'error' : ''}`}>{[stdout, stderr].filter(Boolean).join('\n')}</pre>}
                          {stepError && <span className="install-step-error">{stepError}</span>}
                          {step.code_location && <small>{step.code_location}</small>}
                        </div>
                      </li>
                    )
                  })}
                </ol>
              )}
            </div>
          )}

          <div className="setup-step">
            <div className="step-number">1</div>
            <div className="step-content">
              <div className="config-compare-grid">
                <div className="config-file-panel">
                  <div className="config-panel-head">
                    <div>
                      <h3>检测程序配置文件</h3>
                      <p>安装后写入以下配置，可与右侧检测令牌核对。</p>
                    </div>
                    <button type="button" className="btn btn-sm btn-ghost" onClick={() => handleCopy('config', configText)}>
                      {copied === 'config' ? <Check size={15} /> : <Copy size={15} />}
                      {copied === 'config' ? '已复制' : '复制配置'}
                    </button>
                  </div>
                  <div className="config-path-row">
                    <span>文件路径</span>
                    <code title={setup.config_path || ''}>{setup.config_path || '安装后生成 config.json'}</code>
                  </div>
                  <pre className="config-preview">{configText}</pre>
                </div>

                <div className="token-compare-panel">
                  <h3>复制检测令牌</h3>
                  <p>检测令牌用于认证当前服务器和业务系统，配置文件中的 token 与这里保持一致。</p>
                  <div className="secret-row">
                    <code>{setup.token}</code>
                    <button type="button" className="btn btn-sm btn-ghost" onClick={() => handleCopy('token', setup.token)}>
                      {copied === 'token' ? <Check size={15} /> : <Copy size={15} />}
                      {copied === 'token' ? '已复制' : '复制'}
                    </button>
                  </div>
                  <div className="config-token-match">
                    <CheckCircle2 size={15} />
                    <span>配置文件中的 token 与检测令牌一致</span>
                  </div>
                </div>
              </div>
            </div>
          </div>

          <div className="setup-step">
            <div className="step-number">2</div>
            <div className="step-content">
              <h3>在目标服务器执行安装命令</h3>
              <p>安装脚本会下载最新版 {setup.latest_version}、写入受保护配置、完成首次上报并注册开机自启。</p>
              <div className="tab-bar">
                <button type="button" className={tab === 'linux' ? 'active' : ''} onClick={() => setTab('linux')}><Terminal size={15} /> Linux</button>
                <button type="button" className={tab === 'windows' ? 'active' : ''} onClick={() => setTab('windows')}><Monitor size={15} /> Windows</button>
                <a
                  className="tab-download"
                  href={apiUrl(`${targetBase}/agent-package`)}
                  download
                  title="下载已预配置服务端地址和检测令牌的免配置安装包"
                >
                  <Download size={15} /> 下载安装包
                </a>
              </div>
              <div className="command-box">
                <pre>{command}</pre>
                <button type="button" className="btn btn-sm btn-dark-ghost" onClick={() => handleCopy('command', command)}>
                  {copied === 'command' ? <Check size={15} /> : <Copy size={15} />}
                  {copied === 'command' ? '已复制' : '复制命令'}
                </button>
              </div>
              {tab === 'linux' && <p className="field-hint">需要目标服务器已安装 Python 3.8+，且当前用户具备部署目录读取权限。</p>}
              {tab === 'windows' && <p className="field-hint">Windows 安装包无需管理员权限，解压后双击 install.cmd 即可；需要目标服务器已安装 Python 3 并加入 PATH。</p>}
            </div>
          </div>

          <div className="setup-step">
            <div className="step-number">3</div>
            <div className="step-content">
              <h3>确认代理已上线</h3>
              <p>代理首次心跳后会显示“在线”，并在下一次检测周期提交基线。版本不一致时页面会提示升级，重新执行安装命令即可。</p>
              <div className="setup-meta">
                <span>服务端地址：<code>{setup.server_url}</code></span>
                <span>最新版本：<strong>{setup.latest_version}</strong></span>
              </div>
            </div>
          </div>

          <div className="setup-footer-note">
            <span>如令牌意外泄露，请立即轮换并重新部署检测代理</span>
            <button type="button" className="btn btn-sm btn-ghost" onClick={rotate} disabled={rotating}>
              <RefreshCw size={15} className={rotating ? 'spin' : ''} />
              {rotating ? '正在轮换…' : '轮换令牌'}
            </button>
          </div>
        </div>
      )}
    </Modal>
  )
}