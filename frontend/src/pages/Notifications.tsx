import { useCallback, useEffect, useState } from 'react'
import { Eye, Mail, MessageSquare, RefreshCw, Send } from 'lucide-react'
import { api } from '../api/client'
import type { ChannelConfig, NotificationRecord, Paginated } from '../types'
import { formatDateTime } from '../utils/format'
import { Badge, notificationTone } from '../components/StatusBadge'
import { EmptyState } from '../components/EmptyState'
import { Modal } from '../components/Modal'
import { PageLoading } from '../components/LoadingState'
import { Pagination } from '../components/Pagination'
import { useToast } from '../components/Toast'

export function Notifications() {
  const [items, setItems] = useState<NotificationRecord[]>([])
  const [meta, setMeta] = useState<Paginated<NotificationRecord>['meta'] | null>(null)
  const [channels, setChannels] = useState<ChannelConfig | null>(null)
  const [loading, setLoading] = useState(true)
  const [channelFilter, setChannelFilter] = useState('')
  const [statusFilter, setStatusFilter] = useState('')
  const [page, setPage] = useState(1)
  const [testing, setTesting] = useState<string | null>(null)
  const [detail, setDetail] = useState<NotificationRecord | null>(null)
  const toast = useToast()

  useEffect(() => {
    api.get<{ channels: ChannelConfig }>('/notifications/channels').then((data) => setChannels(data.channels)).catch(() => undefined)
  }, [])

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const data = await api.get<Paginated<NotificationRecord>>('/notifications', { channel: channelFilter, status: statusFilter, page, per_page: 20 })
      setItems(data.items)
      setMeta(data.meta)
    } catch (err) {
      toast.push((err as Error).message, 'error')
    } finally {
      setLoading(false)
    }
  }, [channelFilter, statusFilter, page, toast])

  useEffect(() => { load() }, [load])

  const testChannel = async (channel: 'email' | 'teams') => {
    setTesting(channel)
    try {
      const result = await api.post<{ notification: NotificationRecord; message: string }>('/notifications/test', { channel })
      const status = result.notification.status
      toast.push(status === 'sent' ? `${channel === 'email' ? 'Email' : 'Teams'} 测试通知发送成功` : status === 'skipped' ? `测试已执行但未配置：${result.notification.error_message || '缺少环境变量'}` : `测试通知发送失败：${result.notification.error_message || '未知错误'}`, status === 'sent' ? 'success' : status === 'skipped' ? 'warning' : 'error')
      await load()
    } catch (err) {
      toast.push((err as Error).message, 'error')
    } finally {
      setTesting(null)
    }
  }

  return (
    <div className="page-stack">
      <section className="page-intro">
        <div>
          <div className="intro-kicker"><Send size={14} /> 第五层 · 通知留痕</div>
          <h2>Email 与 Microsoft Teams 通知记录</h2>
          <p>每次告警都会尝试通过已配置的渠道发送通知并写入记录，包含成功、失败与未配置跳过原因，便于审计与排障。</p>
        </div>
        <div className="intro-actions"><button type="button" className="btn btn-secondary" onClick={() => load()}><RefreshCw size={16} /> 刷新记录</button></div>
      </section>

      <section className="channel-grid">
        {[
          { key: 'email' as const, title: 'Email 邮件通知', icon: <Mail size={21} />, configured: channels?.email.configured, detail: channels?.email.host ? `${channels.email.host} · 收件人 ${channels.email.recipients.join('、') || '未配置'}` : '配置 SMTP_HOST、SMTP_FROM 与 ALERT_EMAIL_RECIPIENTS 后启用', hint: '支持 SMTP / STARTTLS / SSL' },
          { key: 'teams' as const, title: 'Microsoft Teams', icon: <MessageSquare size={21} />, configured: channels?.teams.configured, detail: channels?.teams.configured ? 'Incoming Webhook 已配置' : '配置 TEAMS_WEBHOOK_URL 后启用', hint: '使用 Incoming Webhook MessageCard' },
        ].map((item) => (
          <article className="card channel-card" key={item.key}>
            <div className="channel-icon">{item.icon}</div>
            <div className="channel-body">
              <div className="channel-title-row"><h3>{item.title}</h3><Badge tone={item.configured ? 'success' : 'neutral'} dot>{item.configured ? '已配置' : '未配置'}</Badge></div>
              <p>{item.detail}</p>
              <span className="channel-hint">{item.hint}</span>
            </div>
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => testChannel(item.key)} disabled={testing === item.key}><Send size={14} className={testing === item.key ? 'pulse' : ''} /> {testing === item.key ? '测试中…' : '发送测试'}</button>
          </article>
        ))}
      </section>

      <section className="card filter-card">
        <div className="filter-row">
          <select value={channelFilter} onChange={(event) => { setChannelFilter(event.target.value); setPage(1) }}><option value="">全部通知渠道</option><option value="email">Email</option><option value="teams">Microsoft Teams</option></select>
          <select value={statusFilter} onChange={(event) => { setStatusFilter(event.target.value); setPage(1) }}><option value="">全部发送状态</option><option value="sent">已发送</option><option value="failed">发送失败</option><option value="skipped">未发送（未配置）</option></select>
        </div>
      </section>

      <section className="card table-card">
        {loading ? <PageLoading /> : items.length === 0 ? (
          <EmptyState icon={<Send size={26} />} title="暂无通知记录" description="告警触发自动通知或点击“发送测试”后，发送结果与错误信息会记录在此。" />
        ) : (
          <>
            <div className="table-wrap">
              <table className="data-table">
                <thead><tr><th>发送时间</th><th>渠道</th><th>发送状态</th><th>关联告警</th><th>收件目标</th><th>通知主题</th><th>结果 / 错误</th><th className="th-actions">详情</th></tr></thead>
                <tbody>
                  {items.map((record) => (
                    <tr key={record.id}>
                      <td><div className="cell-primary"><span>{formatDateTime(record.created_at, true)}</span><span className="cell-sub">{record.sent_at ? `送达 ${formatDateTime(record.sent_at, true)}` : '未送达'}</span></div></td>
                      <td><Badge tone={record.channel === 'email' ? 'info' : 'violet'}>{record.channel_label}</Badge></td>
                      <td><Badge tone={notificationTone(record.status)} dot>{record.status_label}</Badge></td>
                      <td><div className="cell-primary"><strong>{record.alert_code || '渠道测试'}</strong><span className="cell-sub">{record.system_name || '系统级'}</span></div></td>
                      <td>{record.recipient || <span className="muted">未配置</span>}</td>
                      <td><div className="subject-cell" title={record.subject}>{record.subject}</div></td>
                      <td><div className="response-cell" title={record.error_message || record.provider_response || ''}>{record.error_message || record.provider_response || '—'}</div></td>
                      <td><button type="button" className="icon-btn" onClick={() => setDetail(record)} title="查看详情"><Eye size={16} /></button></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {meta && <Pagination meta={meta} onPage={setPage} />}
          </>
        )}
      </section>

      <Modal open={Boolean(detail)} onClose={() => setDetail(null)} title={detail ? `通知详情 · ${detail.channel_label}` : '通知详情'} subtitle={detail ? `${formatDateTime(detail.created_at, true)} · ${detail.status_label}` : undefined} size="lg">
        {detail && (
          <div className="detail-stack">
            <div className="detail-grid">
              <div className="detail-item"><span>发送状态</span><Badge tone={notificationTone(detail.status)} dot>{detail.status_label}</Badge></div>
              <div className="detail-item"><span>关联告警</span><strong>{detail.alert_code || '渠道测试'}</strong></div>
              <div className="detail-item"><span>收件目标</span><strong>{detail.recipient || '未配置'}</strong></div>
              <div className="detail-item"><span>服务端响应</span><strong>{detail.provider_response || '—'}</strong></div>
            </div>
            <div className="detail-section"><h3>通知主题</h3><p className="detail-paragraph">{detail.subject}</p></div>
            {detail.body && <div className="detail-section"><h3>通知正文</h3><pre className="body-preview">{detail.body}</pre></div>}
            {detail.error_message && <div className="inline-alert inline-alert-warning"><span>错误 / 跳过原因：{detail.error_message}</span></div>}
          </div>
        )}
      </Modal>
    </div>
  )
}