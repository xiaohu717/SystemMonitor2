import { createContext, useCallback, useContext, useMemo, useRef, useState, type ReactNode } from 'react'
import { AlertTriangle, CheckCircle2, Info, X } from 'lucide-react'

type ToastKind = 'success' | 'error' | 'warning' | 'info'

interface ToastItem {
  id: number
  message: string
  kind: ToastKind
}

interface ToastContextValue {
  push: (message: string, kind?: ToastKind) => void
}

const ToastContext = createContext<ToastContextValue>({ push: () => undefined })

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<ToastItem[]>([])
  const sequence = useRef(0)

  const remove = useCallback((id: number) => {
    setToasts((items) => items.filter((item) => item.id !== id))
  }, [])

  const push = useCallback((message: string, kind: ToastKind = 'info') => {
    sequence.current += 1
    const id = sequence.current
    setToasts((items) => [...items.slice(-3), { id, message, kind }])
    window.setTimeout(() => remove(id), 4200)
  }, [remove])

  const value = useMemo(() => ({ push }), [push])

  return (
    <ToastContext.Provider value={value}>
      {children}
      <div className="toast-viewport" aria-live="polite">
        {toasts.map((toast) => {
          const Icon = toast.kind === 'success' ? CheckCircle2 : toast.kind === 'error' || toast.kind === 'warning' ? AlertTriangle : Info
          return (
            <div key={toast.id} className={`toast toast-${toast.kind}`} role="status">
              <Icon size={18} />
              <span>{toast.message}</span>
              <button type="button" className="toast-close" onClick={() => remove(toast.id)} aria-label="关闭提示">
                <X size={15} />
              </button>
            </div>
          )
        })}
      </div>
    </ToastContext.Provider>
  )
}

export function useToast() {
  return useContext(ToastContext)
}