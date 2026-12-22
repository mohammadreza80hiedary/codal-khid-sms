import { AlertTriangle, MessageSquareText, RotateCcw, Send } from 'lucide-react'
import { useEffect, useState, type ReactNode } from 'react'

import { api } from '../lib/api'
import { fa, smsInfo } from '../lib/format'
import { Alert, Button, cx } from './ui'

/** A message the way it looks on a phone. */
export function SmsBubble({ sender, time, text, pages, telegram, footer }: { sender: ReactNode; time?: string | null; text: string; pages?: number; telegram?: boolean; footer?: ReactNode }) {
  return (
    <article className="overflow-hidden rounded-2xl border border-slate-200 bg-slate-50 shadow-sm">
      <header className="flex items-center gap-2 border-b border-slate-200 bg-white px-3 py-2">
        <span className={cx('flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-white', telegram ? 'bg-sky-500' : 'bg-emerald-600')}>
          {telegram ? <Send className="h-3.5 w-3.5" /> : <MessageSquareText className="h-3.5 w-3.5" />}
        </span>
        <div className="flex min-w-0 flex-1 flex-wrap items-center gap-1.5 text-xs">{sender}</div>
        {time && <time className="whitespace-nowrap text-[11px] text-slate-400">{fa(time)}</time>}
      </header>
      <div className="px-3 pb-2 pt-3">
        <p dir="auto" className="w-fit max-w-full whitespace-pre-wrap break-words rounded-2xl rounded-ss-sm bg-white px-3.5 py-2.5 text-[13px] leading-7 text-slate-800 shadow-sm ring-1 ring-slate-200">
          {text || '—'}
        </p>
      </div>
      <footer className="flex flex-wrap items-center gap-2 px-3 pb-3 text-xs text-slate-500">
        {pages ? <span>{fa(pages)} صفحه پیامک</span> : null}
        {footer}
      </footer>
    </article>
  )
}

export function SmsCounter({ text }: { text: string }) {
  const { chars, pages, remaining } = smsInfo(text)
  return (
    <div className={cx('flex flex-wrap items-center gap-x-4 gap-y-1 text-xs', pages > 4 ? 'text-red-600' : pages > 2 ? 'text-amber-700' : 'text-slate-500')} aria-live="polite">
      <span>
        <b className="text-sm">{fa(chars)}</b> نویسه
      </span>
      <span>
        <b className="text-sm">{fa(pages)}</b> صفحه پیامک
      </span>
      <span>{fa(remaining)} نویسه تا پایان صفحه</span>
    </div>
  )
}

interface Preview {
  text: string
  warnings: string[]
}

/** Editor with a live page counter; the server checks figures against the letter as you type. */
export function SmsEditor({ announcementId, audience, value, onChange, onWarnings, rows = 9 }: { announcementId: number; audience: 'vip' | 'shareholder'; value: string; onChange: (text: string) => void; onWarnings?: (warnings: string[]) => void; rows?: number }) {
  const [preview, setPreview] = useState<Preview>({ text: value, warnings: [] })
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let alive = true
    const timer = window.setTimeout(async () => {
      try {
        const result = await api.post<Preview>(`/announcements/${announcementId}/preview`, { text: value, audience })
        if (!alive) return
        setPreview(result)
        onWarnings?.(result.warnings)
      } catch {
        // The preview is only a help; sending validates again on the server.
      }
    }, 350)
    return () => {
      alive = false
      window.clearTimeout(timer)
    }
  }, [announcementId, audience, value, onWarnings])

  const rebuild = async () => {
    setBusy(true)
    try {
      onChange((await api.post<{ text: string }>(`/announcements/${announcementId}/render`, { text: '', audience })).text)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="grid gap-4 xl:grid-cols-2">
      <div className="space-y-2">
        <textarea
          dir="auto"
          rows={rows}
          value={value}
          onChange={(event) => onChange(event.target.value)}
          aria-label="متن پیامک"
          className="field resize-y leading-7"
        />
        <div className="flex flex-wrap items-center justify-between gap-2">
          <SmsCounter text={preview.text} />
          <Button size="sm" variant="ghost" icon={RotateCcw} loading={busy} onClick={rebuild}>
            بازسازی از قالب
          </Button>
        </div>
        {preview.warnings.map((warning) => (
          <Alert key={warning} icon={AlertTriangle}>
            {fa(warning)}
          </Alert>
        ))}
      </div>
      <SmsBubble sender={<span className="text-slate-500">همین متن روی گوشی گیرنده دیده می‌شود</span>} text={preview.text} />
    </div>
  )
}
