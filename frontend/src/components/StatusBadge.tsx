import type { ReactNode } from 'react'

export type BadgeTone = 'success' | 'danger' | 'warning' | 'info' | 'neutral' | 'violet'

export function Badge({ tone = 'neutral', children, dot = false, className = '' }: { tone?: BadgeTone; children: ReactNode; dot?: boolean; className?: string }) {
  return (
    <span className={`badge badge-${tone} ${className}`.trim()}>
      {dot && <span className="badge-dot" />}
      {children}
    </span>
  )
}

export function authTone(status: string): BadgeTone {
  if (status === 'authorized') return 'success'
  if (status === 'unauthorized') return 'danger'
  return 'warning'
}

export function sessionTone(status: string): BadgeTone {
  if (status === 'stable') return 'success'
  if (status === 'stabilizing') return 'info'
  return 'warning'
}

export function alertStatusTone(status: string): BadgeTone {
  if (status === 'open') return 'danger'
  if (status === 'acknowledged') return 'warning'
  return 'success'
}

export function severityTone(severity: string): BadgeTone {
  if (severity === 'high') return 'danger'
  if (severity === 'medium') return 'warning'
  return 'info'
}

export function notificationTone(status: string): BadgeTone {
  if (status === 'sent') return 'success'
  if (status === 'failed') return 'danger'
  return 'neutral'
}

export function approvalTone(status: string): BadgeTone {
  if (status === 'active') return 'success'
  if (status === 'expired') return 'neutral'
  return 'danger'
}

export function serverStatusMeta(status: string): { tone: BadgeTone; label: string } {
  if (status === 'online') return { tone: 'success', label: '连接正常' }
  if (status === 'agent_online') return { tone: 'info', label: 'Agent 在线' }
  if (status === 'local_online') return { tone: 'success', label: '本机可用' }
  if (status === 'offline') return { tone: 'danger', label: '连接异常' }
  return { tone: 'neutral', label: '待检测' }
}

export function changeTypeTone(type: string): BadgeTone {
  if (type === 'added') return 'success'
  if (type === 'deleted') return 'danger'
  return 'warning'
}