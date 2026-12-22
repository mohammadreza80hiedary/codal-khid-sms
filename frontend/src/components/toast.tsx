import { CheckCircle2, XCircle } from 'lucide-react'
import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from 'react'

import { errorText } from '../lib/api'
import { cx } from './ui'

interface Toast {
  id: number
  text: string
  ok: boolean
}

interface ToastApi {
  success: (text: string) => void
  error: (error: unknown) => void
}

const ToastContext = createContext<ToastApi>({ success: () => {}, error: () => {} })
export const useToast = () => useContext(ToastContext)

let nextId = 1

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([])
  const show = useCallback((text: string, ok: boolean) => {
    const id = nextId++
    setToasts((list) => [...list.slice(-3), { id, text, ok }])
    window.setTimeout(() => setToasts((list) => list.filter((toast) => toast.id !== id)), ok ? 4000 : 8000)
  }, [])
  const value = useMemo<ToastApi>(
    () => ({ success: (text) => show(text, true), error: (error) => show(typeof error === 'string' ? error : errorText(error), false) }),
    [show],
  )
  return (
    <ToastContext.Provider value={value}>
      {children}
      <div className="pointer-events-none fixed inset-x-0 bottom-4 z-[60] flex flex-col items-center gap-2 px-4" role="status" aria-live="polite">
        {toasts.map((toast) => (
          <div key={toast.id} className={cx('pointer-events-auto flex max-w-lg items-start gap-2 rounded-xl px-4 py-3 text-sm leading-6 text-white shadow-lg', toast.ok ? 'bg-emerald-700' : 'bg-red-700')}>
            {toast.ok ? <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0" /> : <XCircle className="mt-0.5 h-5 w-5 shrink-0" />}
            {toast.text}
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  )
}
