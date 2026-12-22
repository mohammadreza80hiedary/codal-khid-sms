# 03_frontend.md

## FILE: codal-sms-hub/frontend/index.html

```html
<!doctype html>
<html lang="fa" dir="rtl">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <meta name="theme-color" content="#0b2c45" />
    <meta name="robots" content="noindex" />
    <link rel="icon" type="image/svg+xml" href="/favicon.svg" />
    <title>سامانه اطلاع‌رسانی کدال</title>
  </head>
  <body>
    <div id="root"></div>
    <noscript>برای استفاده از این سامانه، جاوااسکریپت مرورگر را روشن کنید.</noscript>
    <script type="module" src="/src/main.tsx"></script>
  </body>
</html>
```

---

## FILE: codal-sms-hub/frontend/package.json

```json
{
  "name": "codal-sms-hub-frontend",
  "private": true,
  "version": "1.0.0",
  "type": "module",
  "scripts": {
    "dev": "vite",
    "build": "vite build",
    "typecheck": "tsc --noEmit",
    "preview": "vite preview"
  },
  "dependencies": {
    "@fontsource-variable/vazirmatn": "5.3.0",
    "lucide-react": "0.468.0",
    "react": "18.3.1",
    "react-dom": "18.3.1"
  },
  "devDependencies": {
    "@types/react": "18.3.12",
    "@types/react-dom": "18.3.1",
    "@vitejs/plugin-react": "4.3.4",
    "autoprefixer": "10.4.20",
    "postcss": "8.4.49",
    "tailwindcss": "3.4.17",
    "typescript": "5.6.3",
    "vite": "5.4.11"
  }
}
```

---

## FILE: codal-sms-hub/frontend/postcss.config.js

```javascript
export default { plugins: { tailwindcss: {}, autoprefixer: {} } }
```

---

## FILE: codal-sms-hub/frontend/public/favicon.svg

```xml
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="8" fill="#0f3d5e"/><path d="M8 9h16a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2h-9l-5 4v-4H8a2 2 0 0 1-2-2v-9a2 2 0 0 1 2-2z" fill="#fff"/><path d="M10.5 18.5l3.5-3.5 2.5 2.5 5-5" fill="none" stroke="#2475a8" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>
```

---

## FILE: codal-sms-hub/frontend/src/App.tsx

```tsx
import { FileText } from 'lucide-react'
import { useEffect, useState } from 'react'

import { Layout, Link } from './components/Layout'
import { SummaryProvider } from './components/summary'
import { ToastProvider } from './components/toast'
import { Card, EmptyState } from './components/ui'
import { LOGOUT_EVENT, token } from './lib/api'
import { useLocation } from './lib/router'
import { Announcements } from './pages/Announcements'
import { Audiences } from './pages/Audiences'
import { Dashboard } from './pages/Dashboard'
import { History } from './pages/History'
import { Login } from './pages/Login'
import { Queue } from './pages/Queue'
import { Settings } from './pages/Settings'
import { Symbols } from './pages/Symbols'

const ROUTES: Record<string, () => JSX.Element> = {
  '/': Dashboard,
  '/queue': Queue,
  '/announcements': Announcements,
  '/symbols': Symbols,
  '/audiences': Audiences,
  '/history': History,
  '/settings': Settings,
}

function NotFound() {
  return (
    <Card>
      <EmptyState icon={FileText} title="این صفحه وجود ندارد">
        <Link to="/" className="font-medium text-brand-700 underline underline-offset-4">
          بازگشت به داشبورد
        </Link>
      </EmptyState>
    </Card>
  )
}

export function App() {
  const [signedIn, setSignedIn] = useState(() => token.get() !== null)
  const { path } = useLocation()

  useEffect(() => {
    const signOut = () => setSignedIn(false)
    window.addEventListener(LOGOUT_EVENT, signOut)
    return () => window.removeEventListener(LOGOUT_EVENT, signOut)
  }, [])

  const logout = () => {
    token.clear()
    setSignedIn(false)
  }
  const Page = ROUTES[path] ?? NotFound

  return (
    <ToastProvider>
      {signedIn ? (
        <SummaryProvider>
          <Layout onLogout={logout}>
            <Page />
          </Layout>
        </SummaryProvider>
      ) : (
        <Login onLogin={() => setSignedIn(true)} />
      )}
    </ToastProvider>
  )
}
```

---

## FILE: codal-sms-hub/frontend/src/components/JalaliDatePicker.tsx

```tsx
import { CalendarDays, ChevronLeft, ChevronRight, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'

import { fa } from '../lib/format'
import { firstWeekday, monthLength, MONTHS, parse, toText, today, WEEKDAYS } from '../lib/jalali'
import { cx, IconButton } from './ui'

/** Value is '1405/09/25', or '' for no date. */
export function JalaliDatePicker({ value, onChange, placeholder = 'انتخاب تاریخ', label }: { value: string; onChange: (value: string) => void; placeholder?: string; label: string }) {
  const [open, setOpen] = useState(false)
  const now = today()
  const start = parse(value) ?? parse(now) ?? { year: 1405, month: 1, day: 1 }
  const [view, setView] = useState({ year: start.year, month: start.month })
  const root = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!open) return
    const outside = (event: MouseEvent) => !root.current?.contains(event.target as Node) && setOpen(false)
    const escape = (event: KeyboardEvent) => event.key === 'Escape' && setOpen(false)
    document.addEventListener('mousedown', outside)
    document.addEventListener('keydown', escape)
    return () => {
      document.removeEventListener('mousedown', outside)
      document.removeEventListener('keydown', escape)
    }
  }, [open])

  const move = (step: number) =>
    setView(({ year, month }) => {
      const index = year * 12 + month - 1 + step
      return { year: Math.floor(index / 12), month: (index % 12) + 1 }
    })
  const pick = (date: string) => {
    onChange(date)
    setOpen(false)
  }
  const toggle = () => {
    if (!open) setView({ year: start.year, month: start.month })
    setOpen(!open)
  }

  return (
    <div ref={root} className="relative">
      <button type="button" aria-label={label} aria-expanded={open} onClick={toggle} className="field flex items-center gap-2 text-start">
        <CalendarDays className="h-4 w-4 shrink-0 text-slate-400" />
        <span className={cx('flex-1', !value && 'text-slate-400')}>{value ? fa(value) : placeholder}</span>
      </button>
      {value && (
        <button type="button" aria-label="پاک کردن تاریخ" onClick={() => onChange('')} className="absolute end-2 top-1/2 -translate-y-1/2 rounded p-1 text-slate-400 hover:text-slate-700">
          <X className="h-3.5 w-3.5" />
        </button>
      )}
      {open && (
        <div className="absolute start-0 top-full z-40 mt-1 w-72 rounded-xl border border-slate-200 bg-white p-3 shadow-xl">
          <div className="mb-2 flex items-center justify-between">
            <IconButton icon={ChevronRight} label="ماه قبل" onClick={() => move(-1)} />
            <span className="font-semibold">
              {MONTHS[view.month - 1]} {fa(view.year)}
            </span>
            <IconButton icon={ChevronLeft} label="ماه بعد" onClick={() => move(1)} />
          </div>
          <div className="grid grid-cols-7 text-center text-xs text-slate-400">
            {WEEKDAYS.map((day) => (
              <span key={day} className="py-1">
                {day}
              </span>
            ))}
          </div>
          <div className="grid grid-cols-7 text-center">
            {Array.from({ length: firstWeekday(view.year, view.month) }, (_, i) => (
              <span key={`gap${i}`} />
            ))}
            {Array.from({ length: monthLength(view.year, view.month) }, (_, i) => {
              const date = toText(view.year, view.month, i + 1)
              return (
                <button
                  key={date}
                  type="button"
                  onClick={() => pick(date)}
                  className={cx(
                    'm-0.5 rounded-lg py-1.5 text-sm transition-colors',
                    date === value ? 'bg-brand-700 font-bold text-white' : date === now ? 'bg-brand-50 font-bold text-brand-700' : 'hover:bg-slate-100',
                  )}
                >
                  {fa(i + 1)}
                </button>
              )
            })}
          </div>
          <button type="button" onClick={() => pick(now)} className="mt-2 w-full rounded-lg py-1.5 text-xs font-medium text-brand-700 hover:bg-brand-50">
            امروز: {fa(now)}
          </button>
        </div>
      )}
    </div>
  )
}
```

---

## FILE: codal-sms-hub/frontend/src/components/Layout.tsx

```tsx
import { ClipboardCheck, FileText, FlaskConical, History, LayoutDashboard, LogOut, Menu, Settings, Tags, Users, X, type LucideIcon } from 'lucide-react'
import { useEffect, useState, type ReactNode } from 'react'

import { fa } from '../lib/format'
import { navigate, useLocation } from '../lib/router'
import { useSummary } from './summary'
import { cx } from './ui'

export const PAGES: { path: string; title: string; icon: LucideIcon }[] = [
  { path: '/', title: 'داشبورد و پیش‌نمایش زنده', icon: LayoutDashboard },
  { path: '/queue', title: 'صف تایید ارسال', icon: ClipboardCheck },
  { path: '/announcements', title: 'اطلاعیه‌های کدال', icon: FileText },
  { path: '/symbols', title: 'مدیریت نمادها', icon: Tags },
  { path: '/audiences', title: 'مخاطبین', icon: Users },
  { path: '/history', title: 'تاریخچه ارسال‌ها', icon: History },
  { path: '/settings', title: 'تنظیمات و اتصالات', icon: Settings },
]

export function Link({ to, className, children }: { to: string; className?: string; children: ReactNode }) {
  return (
    <a
      href={to}
      className={className}
      onClick={(event) => {
        if (event.metaKey || event.ctrlKey || event.shiftKey || event.button !== 0) return
        event.preventDefault()
        navigate(to)
      }}
    >
      {children}
    </a>
  )
}

function Brand() {
  return (
    <div className="flex items-center gap-3">
      <img src="/favicon.svg" alt="" className="h-9 w-9 rounded-lg ring-1 ring-white/20" />
      <div className="leading-5">
        <p className="font-bold text-white">سامانه اطلاع‌رسانی کدال</p>
        <p className="text-xs text-brand-200">سرمایه‌گذاری توسعه خوزستان</p>
      </div>
    </div>
  )
}

export function Layout({ onLogout, children }: { onLogout: () => void; children: ReactNode }) {
  const { path } = useLocation()
  const { summary } = useSummary()
  const [open, setOpen] = useState(false)
  const page = PAGES.find((item) => item.path === path)
  const waiting = (summary?.pending ?? 0) + (summary?.needs_review ?? 0)

  useEffect(() => {
    setOpen(false)
    document.title = `${page?.title ?? 'صفحه پیدا نشد'} | سامانه اطلاع‌رسانی کدال`
  }, [page])

  const menu = (
    <nav className="flex flex-1 flex-col gap-1 overflow-y-auto px-3 py-4">
      {PAGES.map(({ path: target, title, icon: Icon }) => (
        <Link
          key={target}
          to={target}
          className={cx(
            'flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition-colors',
            target === path ? 'bg-white/10 text-white' : 'text-brand-100 hover:bg-white/5 hover:text-white',
          )}
        >
          <Icon className="h-5 w-5 shrink-0" />
          <span className="flex-1">{title}</span>
          {target === '/queue' && waiting > 0 && <span className="rounded-full bg-amber-400 px-2 text-xs font-bold leading-5 text-brand-900">{fa(waiting)}</span>}
        </Link>
      ))}
    </nav>
  )
  const logout = (
    <button type="button" onClick={onLogout} className="m-3 flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm text-brand-100 hover:bg-white/5 hover:text-white">
      <LogOut className="h-5 w-5" />
      خروج از حساب
    </button>
  )

  return (
    <div className="min-h-screen lg:ps-64">
      <aside className="fixed inset-y-0 start-0 z-30 hidden w-64 flex-col bg-brand-900 lg:flex">
        <div className="border-b border-white/10 px-5 py-4">
          <Brand />
        </div>
        {menu}
        {logout}
      </aside>

      {open && (
        <div className="fixed inset-0 z-40 bg-slate-900/50 lg:hidden" onClick={() => setOpen(false)}>
          <aside className="flex h-full w-72 flex-col bg-brand-900" onClick={(event) => event.stopPropagation()}>
            <div className="flex items-center justify-between border-b border-white/10 px-4 py-4">
              <Brand />
              <button type="button" aria-label="بستن منو" onClick={() => setOpen(false)} className="rounded p-1 text-brand-100">
                <X className="h-5 w-5" />
              </button>
            </div>
            {menu}
            {logout}
          </aside>
        </div>
      )}

      <header className="sticky top-0 z-20 border-b border-slate-200 bg-white/95">
        <div className="flex h-14 items-center gap-3 px-4 sm:px-6">
          <button type="button" aria-label="باز کردن منو" onClick={() => setOpen(true)} className="rounded-lg p-1.5 text-slate-600 hover:bg-slate-100 lg:hidden">
            <Menu className="h-5 w-5" />
          </button>
          <h1 className="flex-1 truncate text-base font-bold text-slate-800">{page?.title ?? 'صفحه پیدا نشد'}</h1>
          {summary && <span className="hidden text-xs text-slate-500 sm:block">امروز {fa(summary.today)}</span>}
        </div>
        {summary?.sandbox && (
          <div className="flex items-center gap-2 bg-amber-100 px-4 py-1.5 text-xs text-amber-900 sm:px-6">
            <FlaskConical className="h-4 w-4 shrink-0" />
            <span>حالت تست روشن است: پیامک‌ها فقط در برنامه ثبت می‌شوند و برای کسی ارسال نمی‌شوند.</span>
            <Link to="/settings" className="ms-auto whitespace-nowrap font-semibold underline underline-offset-4">
              تنظیمات پیامک
            </Link>
          </div>
        )}
      </header>
      <main className="mx-auto max-w-7xl space-y-5 p-4 sm:p-6">{children}</main>
    </div>
  )
}
```

---

## FILE: codal-sms-hub/frontend/src/components/letter.tsx

```tsx
import { AlertTriangle, ExternalLink, FileSpreadsheet, FileText, Paperclip, Send } from 'lucide-react'
import { useState } from 'react'

import { api } from '../lib/api'
import { fa, faNumber } from '../lib/format'
import type { Announcement, AnnouncementDetail, Dispatch, Groups } from '../lib/types'
import { useToast } from './toast'
import { Alert, Badge, Button, cx, Field, SymbolBadge } from './ui'

const FIELDS: [key: string, label: string, evidence?: string][] = [
  ['event', 'رویداد به زبان ساده'],
  ['event_date', 'تاریخ رویداد', 'event_date'],
  ['event_end_date', 'تاریخ پایان', 'event_end_date'],
  ['event_time_location', 'ساعت و محل', 'event_location'],
  ['amount_or_percent', 'مبلغ یا درصد', 'amount_or_percent'],
  ['key_fact', 'نکته‌ی کلیدی', 'eps'],
  ['period_end', 'پایان دوره‌ی گزارش'],
  ['publish_datetime', 'انتشار در کدال'],
  ['tracking_no', 'کد رهگیری'],
]

/** Extracted facts, each with the sentence of the letter it was cut from. */
export function ExtractedFields({ letter }: { letter: AnnouncementDetail }) {
  return (
    <dl className="divide-y divide-slate-100 rounded-lg border border-slate-200">
      {FIELDS.map(([key, label, source]) => {
        const value = letter.extracted[key]
        const evidence = source ? letter.extracted.evidence?.[source] : undefined
        if (!value && key !== 'event_date' && key !== 'amount_or_percent') return null
        return (
          <div key={key} className="grid gap-1 px-3 py-2 sm:grid-cols-[9rem_1fr]">
            <dt className="text-xs leading-6 text-slate-500">{label}</dt>
            <dd>
              <span className={cx('break-words', value ? 'font-medium text-slate-800' : 'text-slate-400')}>{value ? fa(String(value)) : 'در متن پیدا نشد'}</span>
              {Boolean(value) && evidence && <span className="mt-0.5 block text-xs leading-5 text-slate-500">از متن اطلاعیه: «{fa(evidence)}»</span>}
            </dd>
          </div>
        )
      })}
    </dl>
  )
}

export function LetterLinks({ letter }: { letter: Announcement }) {
  const links = [
    { url: letter.codal_url, label: 'صفحه در کدال', icon: ExternalLink },
    { url: letter.pdf_url, label: 'فایل PDF', icon: FileText },
    { url: letter.excel_url, label: 'فایل اکسل', icon: FileSpreadsheet },
    { url: letter.attachment_url, label: 'پیوست‌ها', icon: Paperclip },
  ].filter((link) => link.url)
  return (
    <div className="flex flex-wrap gap-x-4 gap-y-1">
      {links.map(({ url, label, icon: Icon }) => (
        <a key={label} href={url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-xs font-medium text-brand-700 hover:underline">
          <Icon className="h-3.5 w-3.5" />
          {label}
        </a>
      ))}
    </div>
  )
}

export function LetterHeader({ letter }: { letter: Announcement }) {
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <SymbolBadge symbol={letter.symbol} />
        <Badge>{letter.category_label}</Badge>
        {letter.is_correction && <Badge tone="amber">اصلاحیه</Badge>}
        {letter.subsidiary && <Badge tone="violet">شرکت زیرمجموعه</Badge>}
        <span className="text-xs text-slate-500">{fa(letter.publish_datetime)}</span>
      </div>
      <h3 className="font-semibold leading-7 text-slate-800">{fa(letter.title)}</h3>
      <LetterLinks letter={letter} />
    </div>
  )
}

export function Issues({ issues }: { issues: string[] }) {
  if (!issues.length) return null
  return (
    <Alert icon={AlertTriangle}>
      <p className="font-semibold">این اطلاعیه نیاز به بررسی دستی دارد:</p>
      <ul className="list-inside list-disc">
        {issues.map((issue) => (
          <li key={issue}>{fa(issue)}</li>
        ))}
      </ul>
    </Alert>
  )
}

export function TestSend({ announcementId, text }: { announcementId: number; text: string }) {
  const toast = useToast()
  const [mobile, setMobile] = useState('')
  const [busy, setBusy] = useState(false)
  const send = async () => {
    setBusy(true)
    try {
      const sent = await api.post<Dispatch>(`/announcements/${announcementId}/test-sms`, { mobile, text })
      if (sent.status === 'failed') toast.error(sent.error ?? 'پیامک آزمایشی ارسال نشد.')
      else toast.success(sent.sandbox ? 'در حالت تست ثبت شد؛ پیامک واقعی فرستاده نشد.' : 'پیامک آزمایشی در صف ارسال قرار گرفت.')
    } catch (error) {
      toast.error(error)
    } finally {
      setBusy(false)
    }
  }
  return (
    <form
      className="flex items-end gap-2"
      onSubmit={(event) => {
        event.preventDefault()
        void send()
      }}
    >
      <div className="min-w-0 flex-1">
        <Field label="ارسال آزمایشی به یک شماره">
          <input className="field" dir="ltr" inputMode="tel" placeholder="09121234567" value={mobile} onChange={(e) => setMobile(e.target.value)} required />
        </Field>
      </div>
      <Button type="submit" icon={Send} loading={busy} disabled={!text.trim()}>
        ارسال تست
      </Button>
    </form>
  )
}

/** Which shareholder groups get the message. Groups that already have it are locked. */
export function GroupPicker({ letter, groups, selected, onChange, allowSent }: { letter: AnnouncementDetail; groups?: Groups; selected: number[]; onChange: (groups: number[]) => void; allowSent?: boolean }) {
  if (!letter.groups.length)
    return <Alert>فهرست سهامداران خالی است؛ ابتدا فایل اکسل را در بخش «مخاطبین» وارد کنید.</Alert>
  const size = (batch: number) => groups?.groups.find((g) => g.batch_no === batch)?.active ?? 0
  return (
    <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
      {letter.groups.map(({ batch_no: batch, status }) => {
        const locked = Boolean(status) && !allowSent
        const checked = selected.includes(batch)
        return (
          <label
            key={batch}
            className={cx(
              'flex items-start gap-2 rounded-lg border px-3 py-2 text-sm',
              locked ? 'cursor-not-allowed border-slate-200 bg-slate-50 text-slate-500' : checked ? 'cursor-pointer border-brand-500 bg-brand-50' : 'cursor-pointer border-slate-200 hover:bg-slate-50',
            )}
          >
            <input
              type="checkbox"
              className="mt-1.5 accent-brand-700"
              disabled={locked}
              checked={checked}
              onChange={() => onChange(checked ? selected.filter((g) => g !== batch) : [...selected, batch])}
            />
            <span>
              <span className="block font-medium">گروه {fa(batch)}</span>
              <span className="block text-xs text-slate-500">
                {faNumber(size(batch))} نفر{status && ' · ارسال شده'}
              </span>
            </span>
          </label>
        )
      })}
    </div>
  )
}
```

---

## FILE: codal-sms-hub/frontend/src/components/sms.tsx

```tsx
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
```

---

## FILE: codal-sms-hub/frontend/src/components/summary.tsx

```tsx
import { createContext, useContext, type ReactNode } from 'react'

import { useQuery } from '../lib/api'
import type { Summary } from '../lib/types'

interface SummaryValue {
  summary?: Summary
  reload: () => void
}

const SummaryContext = createContext<SummaryValue>({ reload: () => {} })
export const useSummary = () => useContext(SummaryContext)

/** Dashboard figures, shared by the menu badge, the test-mode notice and the dashboard itself. */
export function SummaryProvider({ children }: { children: ReactNode }) {
  const { data, reload } = useQuery<Summary>('/dashboard/summary', undefined, 20_000)
  return <SummaryContext.Provider value={{ summary: data, reload }}>{children}</SummaryContext.Provider>
}
```

---

## FILE: codal-sms-hub/frontend/src/components/toast.tsx

```tsx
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
```

---

## FILE: codal-sms-hub/frontend/src/components/ui.tsx

```tsx
import { ChevronLeft, ChevronRight, Inbox, Loader2, X, type LucideIcon } from 'lucide-react'
import { useEffect, useId, useRef, type ButtonHTMLAttributes, type ReactNode } from 'react'

import { fa, faNumber, type Tone } from '../lib/format'

export function cx(...parts: (string | false | null | undefined)[]): string {
  return parts.filter(Boolean).join(' ')
}

type Variant = 'primary' | 'secondary' | 'danger' | 'ghost' | 'success'

const VARIANTS: Record<Variant, string> = {
  primary: 'bg-brand-700 text-white hover:bg-brand-800',
  success: 'bg-emerald-600 text-white hover:bg-emerald-700',
  danger: 'bg-red-600 text-white hover:bg-red-700',
  secondary: 'border border-slate-300 bg-white text-slate-700 hover:bg-slate-50',
  ghost: 'text-slate-600 hover:bg-slate-100',
}

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant
  size?: 'sm' | 'md'
  icon?: LucideIcon
  loading?: boolean
}

export function Button({ variant = 'secondary', size = 'md', icon: Icon, loading, children, className, disabled, ...rest }: ButtonProps) {
  return (
    <button
      type="button"
      {...rest}
      disabled={disabled || loading}
      className={cx(
        'inline-flex items-center justify-center gap-1.5 whitespace-nowrap rounded-lg font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-50',
        size === 'sm' ? 'px-2.5 py-1.5 text-xs' : 'px-4 py-2 text-sm',
        VARIANTS[variant],
        className,
      )}
    >
      {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : Icon && <Icon className="h-4 w-4" />}
      {children}
    </button>
  )
}

export function IconButton({ icon: Icon, label, danger, ...rest }: { icon: LucideIcon; label: string; danger?: boolean } & ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button
      type="button"
      title={label}
      aria-label={label}
      {...rest}
      className={cx(
        'inline-flex h-8 w-8 items-center justify-center rounded-lg transition-colors disabled:opacity-40',
        danger ? 'text-red-600 hover:bg-red-50' : 'text-slate-500 hover:bg-slate-100 hover:text-slate-800',
      )}
    >
      <Icon className="h-4 w-4" />
    </button>
  )
}

const TONES: Record<Tone, string> = {
  slate: 'bg-slate-100 text-slate-600',
  amber: 'bg-amber-100 text-amber-800',
  green: 'bg-emerald-100 text-emerald-800',
  red: 'bg-red-100 text-red-700',
  blue: 'bg-sky-100 text-sky-800',
  violet: 'bg-violet-100 text-violet-800',
}

export function Badge({ tone = 'slate', children }: { tone?: Tone; children: ReactNode }) {
  return <span className={cx('inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-medium', TONES[tone])}>{children}</span>
}

export function SymbolBadge({ symbol }: { symbol: string }) {
  return <span className="inline-flex whitespace-nowrap rounded-md bg-brand-800 px-2 py-0.5 text-xs font-bold text-white">{symbol}</span>
}

export function Card({ title, icon: Icon, actions, children, className }: { title?: ReactNode; icon?: LucideIcon; actions?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={cx('rounded-xl border border-slate-200 bg-white shadow-sm', className)}>
      {title && (
        <header className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 px-4 py-3">
          <h2 className="flex items-center gap-2 font-semibold text-slate-800">
            {Icon && <Icon className="h-4 w-4 text-brand-600" />}
            {title}
          </h2>
          {actions}
        </header>
      )}
      <div className="p-4">{children}</div>
    </section>
  )
}

export function Field({ label, hint, error, children }: { label: string; hint?: ReactNode; error?: string; children: ReactNode }) {
  return (
    <label className="block">
      <span className="mb-1 block text-xs font-medium text-slate-600">{label}</span>
      {children}
      {error ? <span className="mt-1 block text-xs text-red-600">{error}</span> : hint && <span className="mt-1 block text-xs leading-5 text-slate-500">{hint}</span>}
    </label>
  )
}

export function Toggle({ checked, onChange, label, name, hint, disabled }: { checked: boolean; onChange: (value: boolean) => void; label?: string; name?: string; hint?: string; disabled?: boolean }) {
  const id = useId()
  return (
    <div className="flex items-start gap-3">
      <button
        type="button"
        role="switch"
        id={id}
        aria-checked={checked}
        aria-label={label ?? name}
        disabled={disabled}
        onClick={() => onChange(!checked)}
        className={cx('relative mt-0.5 h-5 w-9 shrink-0 rounded-full transition-colors disabled:opacity-50', checked ? 'bg-emerald-600' : 'bg-slate-300')}
      >
        <span className={cx('absolute top-0.5 h-4 w-4 rounded-full bg-white shadow transition-all', checked ? 'start-[18px]' : 'start-0.5')} />
      </button>
      {label && (
        <label htmlFor={id} className="cursor-pointer select-none">
          <span className="block text-sm font-medium text-slate-700">{label}</span>
          {hint && <span className="block text-xs leading-5 text-slate-500">{hint}</span>}
        </label>
      )}
    </div>
  )
}

export function Alert({ tone = 'amber', icon: Icon, children }: { tone?: 'amber' | 'red' | 'green' | 'blue'; icon?: LucideIcon; children: ReactNode }) {
  const styles = {
    amber: 'border-amber-200 bg-amber-50 text-amber-900',
    red: 'border-red-200 bg-red-50 text-red-800',
    green: 'border-emerald-200 bg-emerald-50 text-emerald-900',
    blue: 'border-sky-200 bg-sky-50 text-sky-900',
  }
  return (
    <div className={cx('flex items-start gap-2 rounded-lg border px-3 py-2 text-sm leading-6', styles[tone])}>
      {Icon && <Icon className="mt-1 h-4 w-4 shrink-0" />}
      <div className="min-w-0 flex-1">{children}</div>
    </div>
  )
}

export function EmptyState({ icon: Icon = Inbox, title, children }: { icon?: LucideIcon; title: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center px-4 py-10 text-center">
      <span className="mb-3 rounded-full bg-slate-100 p-3 text-slate-400">
        <Icon className="h-6 w-6" />
      </span>
      <p className="font-medium text-slate-700">{title}</p>
      {children && <div className="mt-1 max-w-md text-sm leading-6 text-slate-500">{children}</div>}
    </div>
  )
}

export function Loading() {
  return (
    <div className="flex items-center justify-center gap-2 py-10 text-slate-400">
      <Loader2 className="h-5 w-5 animate-spin" />
      در حال بارگذاری…
    </div>
  )
}

/** Loading, error and empty states of a query in one place. */
export function QueryView<T>({ query, children }: { query: { data?: T; error?: string; reload: () => void }; children: (data: T) => ReactNode }) {
  if (query.data !== undefined) return <>{children(query.data)}</>
  if (query.error)
    return (
      <div className="py-6 text-center">
        <p className="mb-3 text-red-700">{query.error}</p>
        <Button onClick={query.reload}>تلاش دوباره</Button>
      </div>
    )
  return <Loading />
}

export function Modal({ title, onClose, children, footer, wide }: { title: string; onClose: () => void; children: ReactNode; footer?: ReactNode; wide?: boolean }) {
  const panel = useRef<HTMLDivElement>(null)
  const close = useRef(onClose)
  close.current = onClose
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null
    panel.current?.focus()
    const onKey = (event: KeyboardEvent) => event.key === 'Escape' && close.current()
    document.addEventListener('keydown', onKey)
    document.body.style.overflow = 'hidden'
    return () => {
      document.removeEventListener('keydown', onKey)
      document.body.style.overflow = ''
      previous?.focus()
    }
  }, [])
  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-slate-900/50 sm:items-center sm:p-4" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div
        ref={panel}
        role="dialog"
        aria-modal="true"
        aria-label={title}
        tabIndex={-1}
        className={cx('flex max-h-[92vh] w-full flex-col rounded-t-2xl bg-white shadow-xl outline-none sm:rounded-2xl', wide ? 'sm:max-w-4xl' : 'sm:max-w-lg')}
      >
        <header className="flex items-center justify-between gap-3 border-b border-slate-100 px-5 py-3">
          <h2 className="font-semibold text-slate-800">{title}</h2>
          <IconButton icon={X} label="بستن" onClick={onClose} />
        </header>
        <div className="flex-1 overflow-y-auto p-5">{children}</div>
        {footer && <footer className="flex flex-wrap justify-end gap-2 border-t border-slate-100 px-5 py-3">{footer}</footer>}
      </div>
    </div>
  )
}

export function Confirm({ title, children, action, danger, busy, onConfirm, onClose }: { title: string; children: ReactNode; action: string; danger?: boolean; busy?: boolean; onConfirm: () => void; onClose: () => void }) {
  return (
    <Modal
      title={title}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>انصراف</Button>
          <Button variant={danger ? 'danger' : 'primary'} loading={busy} onClick={onConfirm}>
            {action}
          </Button>
        </>
      }
    >
      <div className="space-y-3 leading-7">{children}</div>
    </Modal>
  )
}

export function Tabs<T extends string>({ value, onChange, items }: { value: T; onChange: (value: T) => void; items: { value: T; label: string; icon?: LucideIcon }[] }) {
  return (
    <div role="tablist" className="flex gap-1 overflow-x-auto rounded-xl border border-slate-200 bg-white p-1 shadow-sm">
      {items.map(({ value: item, label, icon: Icon }) => (
        <button
          key={item}
          type="button"
          role="tab"
          aria-selected={item === value}
          onClick={() => onChange(item)}
          className={cx(
            'inline-flex items-center gap-1.5 whitespace-nowrap rounded-lg px-4 py-2 text-sm font-medium transition-colors',
            item === value ? 'bg-brand-700 text-white' : 'text-slate-600 hover:bg-slate-100',
          )}
        >
          {Icon && <Icon className="h-4 w-4" />}
          {label}
        </button>
      ))}
    </div>
  )
}

export function Pagination({ page, size, total, onChange }: { page: number; size: number; total: number; onChange: (page: number) => void }) {
  const pages = Math.max(1, Math.ceil(total / size))
  if (total === 0) return null
  return (
    <div className="flex items-center justify-between gap-3 pt-3 text-xs text-slate-500">
      <span>{faNumber(total)} مورد</span>
      <div className="flex items-center gap-1">
        <IconButton icon={ChevronRight} label="صفحه قبل" disabled={page <= 1} onClick={() => onChange(page - 1)} />
        <span>
          صفحه {fa(page)} از {fa(pages)}
        </span>
        <IconButton icon={ChevronLeft} label="صفحه بعد" disabled={page >= pages} onClick={() => onChange(page + 1)} />
      </div>
    </div>
  )
}

export function Progress({ done, failed, total }: { done: number; failed: number; total: number }) {
  const width = (part: number) => `${total ? (part / total) * 100 : 0}%`
  return (
    <div className="flex h-1.5 overflow-hidden rounded-full bg-slate-200">
      <div className="bg-emerald-500 transition-all" style={{ width: width(done) }} />
      <div className="bg-red-400 transition-all" style={{ width: width(failed) }} />
    </div>
  )
}
```

---

## FILE: codal-sms-hub/frontend/src/index.css

```css
@tailwind base;
@tailwind components;
@tailwind utilities;

@layer base {
  html {
    -webkit-text-size-adjust: 100%;
  }
  body {
    @apply bg-slate-100 font-sans text-sm leading-6 text-slate-800 antialiased;
    font-variant-numeric: tabular-nums;
  }
  button:focus-visible,
  a:focus-visible,
  [tabindex]:focus-visible {
    @apply outline-none ring-2 ring-brand-400 ring-offset-1;
  }
}

@layer components {
  .field {
    @apply block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-800 placeholder:text-slate-400 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-100 disabled:bg-slate-100 disabled:text-slate-400;
  }
  .th {
    @apply whitespace-nowrap px-3 py-2.5 text-start text-xs font-semibold text-slate-500;
  }
  .td {
    @apply px-3 py-3 align-middle text-slate-700;
  }
}
```

---

## FILE: codal-sms-hub/frontend/src/lib/api.ts

```typescript
import { useCallback, useEffect, useState } from 'react'

const TOKEN_KEY = 'codal-sms-token'
export const LOGOUT_EVENT = 'codal-sms-logout'

export type Params = Record<string, string | number | boolean | null | undefined>

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message)
  }
}

export const token = {
  get: () => localStorage.getItem(TOKEN_KEY),
  set: (value: string) => localStorage.setItem(TOKEN_KEY, value),
  clear: () => localStorage.removeItem(TOKEN_KEY),
}

function query(params?: Params): string {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params ?? {})) {
    if (value !== null && value !== undefined && value !== '') search.set(key, String(value))
  }
  const text = search.toString()
  return text ? `?${text}` : ''
}

async function send(method: string, path: string, body?: unknown): Promise<Response> {
  const headers: Record<string, string> = {}
  const saved = token.get()
  if (saved) headers.Authorization = `Bearer ${saved}`
  const isForm = body instanceof FormData
  if (body !== undefined && !isForm) headers['Content-Type'] = 'application/json'
  let response: Response
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : isForm ? body : JSON.stringify(body),
    })
  } catch {
    throw new ApiError('ارتباط با سرور برقرار نشد؛ اینترنت خود را بررسی کنید.', 0)
  }
  if (response.ok) return response
  const data = await response.json().catch(() => null)
  const message = typeof data?.detail === 'string' ? data.detail : `خطای سرور (کد ${response.status})`
  if (response.status === 401 && path !== '/auth/login') {
    token.clear()
    window.dispatchEvent(new Event(LOGOUT_EVENT))
  }
  throw new ApiError(message, response.status)
}

async function json<T>(method: string, path: string, body?: unknown): Promise<T> {
  const response = await send(method, path, body)
  return (response.status === 204 ? undefined : await response.json()) as T
}

export const api = {
  get: <T>(path: string, params?: Params) => json<T>('GET', path + query(params)),
  post: <T>(path: string, body?: unknown) => json<T>('POST', path, body ?? {}),
  put: <T>(path: string, body: unknown) => json<T>('PUT', path, body),
  patch: <T>(path: string, body: unknown) => json<T>('PATCH', path, body),
  delete: (path: string) => json<void>('DELETE', path),
  /** Downloads need the bearer token, so a plain link would not work. */
  async download(path: string, filename: string) {
    const url = URL.createObjectURL(await (await send('GET', path)).blob())
    const link = document.createElement('a')
    link.href = url
    link.download = filename
    link.click()
    window.setTimeout(() => URL.revokeObjectURL(url), 10_000)
  },
}

export function errorText(error: unknown): string {
  return error instanceof Error ? error.message : 'خطای ناشناخته رخ داد.'
}

interface QueryState<T> {
  key: string | null
  data?: T
  error?: string
}

/** GET with optional polling. Old data stays visible while new filters load. */
export function useQuery<T>(path: string | null, params?: Params, interval?: number) {
  const key = path === null ? null : path + query(params)
  const [state, setState] = useState<QueryState<T>>({ key: null })
  const [version, setVersion] = useState(0)

  useEffect(() => {
    if (key === null) return
    let alive = true
    let timer = 0
    const load = async () => {
      try {
        const data = await json<T>('GET', key)
        if (alive) setState({ key, data })
      } catch (error) {
        if (alive) setState((old) => ({ key, data: old.key === key ? old.data : undefined, error: errorText(error) }))
      }
      if (alive && interval) timer = window.setTimeout(load, interval)
    }
    void load()
    return () => {
      alive = false
      window.clearTimeout(timer)
    }
  }, [key, interval, version])

  const reload = useCallback(() => setVersion((n) => n + 1), [])
  const setData = useCallback((data: T) => setState((old) => ({ ...old, data, error: undefined })), [])
  return { data: state.data, error: state.error, loading: key !== null && state.key !== key, reload, setData }
}
```

---

## FILE: codal-sms-hub/frontend/src/lib/format.ts

```typescript
const PERSIAN = '۰۱۲۳۴۵۶۷۸۹'

/** Persian digits, everything else untouched. */
export function fa(value: string | number | null | undefined): string {
  return String(value ?? '').replace(/\d/g, (digit) => PERSIAN[Number(digit)])
}

const grouped = new Intl.NumberFormat('fa-IR')
export const faNumber = (value: number) => grouped.format(value)

export function enDigits(value: string): string {
  return value.replace(/[۰-۹]/g, (d) => String(PERSIAN.indexOf(d))).replace(/[٠-٩]/g, (d) => String('٠١٢٣٤٥٦٧٨٩'.indexOf(d)))
}

/** Same rule as the backend: 70 characters in one page, 67 per page once the text is split. */
export function smsInfo(text: string) {
  const chars = text.length // UTF-16 units, exactly what an SMS counts
  if (chars === 0) return { chars, pages: 0, remaining: 70 }
  if (chars <= 70) return { chars, pages: 1, remaining: 70 - chars }
  const pages = Math.ceil(chars / 67)
  return { chars, pages, remaining: pages * 67 - chars }
}

export type Tone = 'slate' | 'amber' | 'green' | 'red' | 'blue' | 'violet'

export const ANNOUNCEMENT_STATUS: Record<string, { label: string; tone: Tone }> = {
  pending_approval: { label: 'در انتظار تایید', tone: 'blue' },
  needs_review: { label: 'نیاز به بررسی دستی', tone: 'amber' },
  sending: { label: 'در حال ارسال', tone: 'violet' },
  partially_sent: { label: 'ارسال به بخشی از گروه‌ها', tone: 'violet' },
  sent: { label: 'ارسال‌شده به سهامداران', tone: 'green' },
  rejected: { label: 'رد شده', tone: 'red' },
  archived: { label: 'فقط برای مدیران', tone: 'slate' },
}

export const DISPATCH_STATUS: Record<string, { label: string; tone: Tone }> = {
  queued: { label: 'در صف ارسال', tone: 'blue' },
  running: { label: 'در حال ارسال', tone: 'violet' },
  done: { label: 'ارسال شد', tone: 'green' },
  partial: { label: 'ارسال ناقص', tone: 'amber' },
  failed: { label: 'ناموفق', tone: 'red' },
  cancelled: { label: 'متوقف شد', tone: 'slate' },
}

export const LOG_STATUS: Record<string, { label: string; tone: Tone }> = {
  queued: { label: 'در صف', tone: 'blue' },
  sending: { label: 'در حال ارسال', tone: 'violet' },
  sent: { label: 'تحویل به سامانه', tone: 'green' },
  delivered: { label: 'رسیده به گوشی', tone: 'green' },
  failed: { label: 'ناموفق', tone: 'red' },
  blacklist: { label: 'لیست سیاه مخابرات', tone: 'red' },
  unknown: { label: 'نامشخص', tone: 'amber' },
  cancelled: { label: 'لغو شد', tone: 'slate' },
}

export const CHANNELS: Record<string, string> = {
  vip: 'پیامک VIP',
  shareholder: 'پیامک سهامداران',
  telegram: 'کانال تلگرام',
  test: 'ارسال آزمایشی',
}

export const VIP_STATUS: Record<string, string> = {
  pending: 'در نوبت ارسال',
  created: 'خودکار ارسال شد',
  off: 'ارسال به مدیران برای این نماد خاموش است',
  too_old: 'اطلاعیه قدیمی بود؛ خودکار ارسال نشد',
  no_recipient: 'گیرنده‌ی فعالی نداشت',
}

export const CATEGORIES: Record<string, string> = {
  assembly: 'مجمع عمومی',
  dps: 'سود تقسیمی (DPS)',
  capital: 'افزایش سرمایه',
  financial: 'صورت‌های مالی و گزارش ماهانه',
  disclosure: 'شفاف‌سازی، قرارداد و تغییر هیئت‌مدیره',
  other: 'سایر اطلاعیه‌ها',
}
```

---

## FILE: codal-sms-hub/frontend/src/lib/jalali.ts

```typescript
/** Jalali calendar arithmetic for the date picker (33-year cycle, valid for the years in use). */

export const MONTHS = ['فروردین', 'اردیبهشت', 'خرداد', 'تیر', 'مرداد', 'شهریور', 'مهر', 'آبان', 'آذر', 'دی', 'بهمن', 'اسفند']
export const WEEKDAYS = ['ش', 'ی', 'د', 'س', 'چ', 'پ', 'ج']

const div = (a: number, b: number) => Math.floor(a / b)

/** Days since a fixed origin. */
function dayNumber(year: number, month: number, day: number): number {
  const y = year + 1595
  return -355668 + 365 * y + div(y, 33) * 8 + div((y % 33) + 3, 4) + day + (month < 7 ? (month - 1) * 31 : (month - 7) * 30 + 186)
}

export function monthLength(year: number, month: number): number {
  if (month <= 6) return 31
  if (month <= 11) return 30
  return dayNumber(year + 1, 1, 1) - dayNumber(year, 12, 1)
}

/** 0 = شنبه ... 6 = جمعه */
export function firstWeekday(year: number, month: number): number {
  // 1405/01/01 (2026-03-21) was a Saturday.
  return (((dayNumber(year, month, 1) - dayNumber(1405, 1, 1)) % 7) + 7) % 7
}

export function toText(year: number, month: number, day: number): string {
  return `${year}/${String(month).padStart(2, '0')}/${String(day).padStart(2, '0')}`
}

export function parse(text: string): { year: number; month: number; day: number } | null {
  const match = /^(\d{4})\/(\d{1,2})\/(\d{1,2})$/.exec(text)
  if (!match) return null
  const [year, month, day] = match.slice(1).map(Number)
  if (month < 1 || month > 12 || day < 1 || day > monthLength(year, month)) return null
  return { year, month, day }
}

export function today(): string {
  const parts = new Intl.DateTimeFormat('en-US-u-ca-persian-nu-latn', {
    timeZone: 'Asia/Tehran',
    year: 'numeric',
    month: 'numeric',
    day: 'numeric',
  }).formatToParts(new Date())
  const part = (type: string) => Number(parts.find((p) => p.type === type)?.value.replace(/\D/g, ''))
  return toText(part('year'), part('month'), part('day'))
}
```

---

## FILE: codal-sms-hub/frontend/src/lib/router.ts

```typescript
import { useSyncExternalStore } from 'react'

/** The app has eight flat pages, so the History API is all the routing it needs. */
const listeners = new Set<() => void>()
const notify = () => listeners.forEach((listener) => listener())
window.addEventListener('popstate', notify)

function subscribe(listener: () => void) {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}

export function navigate(to: string, replace = false) {
  if (to === location.pathname + location.search) return
  history[replace ? 'replaceState' : 'pushState'](null, '', to)
  notify()
}

export function useLocation() {
  const url = useSyncExternalStore(subscribe, () => location.pathname + location.search)
  const [path, search = ''] = url.split('?')
  return { path: path.replace(/\/+$/, '') || '/', params: new URLSearchParams(search) }
}
```

---

## FILE: codal-sms-hub/frontend/src/lib/types.ts

```typescript
export interface Page<T> {
  items: T[]
  total: number
  page: number
  size: number
}

export interface SymbolItem {
  id: number
  symbol: string
  company_name: string
  is_active: boolean
  send_to_shareholders: boolean
  send_to_vip: boolean
  last_synced_at: string | null
  last_error: string | null
}

export interface SmsInfo {
  chars: number
  pages: number
  per_page: number
  remaining: number
}

export interface Announcement {
  id: number
  tracing_no: number
  symbol: string
  company_name: string
  title: string
  letter_code: string
  category: string
  category_label: string
  publish_datetime: string
  status: string
  issues: string[]
  key_fact: string
  subsidiary: string
  is_correction: boolean
  vip_status: string
  telegram_status: string
  telegram_error: string | null
  codal_url: string
  pdf_url: string
  excel_url: string
  attachment_url: string
  created_at: string
}

export interface Dispatch {
  id: number
  announcement_id: number | null
  title: string
  symbol: string
  channel: string
  batch_no: number | null
  text: string
  pages: number
  uses_pattern: boolean
  sandbox: boolean
  provider_label: string
  supports_delivery: boolean
  is_auto: boolean
  total: number
  sent: number
  failed: number
  status: string
  error: string | null
  created_at: string
  finished_at: string | null
}

export interface Extracted {
  event?: string
  event_date?: string
  event_end_date?: string
  event_time_location?: string
  amount_or_percent?: string
  amount_label?: string
  key_fact?: string
  period_end?: string
  evidence?: Record<string, string>
  [key: string]: unknown
}

export interface AnnouncementDetail extends Announcement {
  extracted: Extracted
  content_status: string
  content_source: string
  content_text: string
  vip_text: string
  shareholder_text: string
  telegram_text: string
  groups: { batch_no: number; status: string | null }[]
  dispatches: Dispatch[]
}

export interface ReadyItem extends Announcement {
  text: string
  pages: number
}

export interface Feed {
  sent: Dispatch[]
  ready: ReadyItem[]
  refreshed_at: string
}

export interface MessageLog {
  id: number
  dispatch_id: number
  symbol: string
  channel: string
  batch_no: number | null
  recipient_name: string
  recipient: string
  text: string
  status: string
  sandbox: boolean
  provider_message_id: string | null
  error: string | null
  created_at: string
  sent_at: string | null
}

export interface SyncRun {
  id: number
  is_auto: boolean
  from_date: string
  to_date: string
  status: string
  total_symbols: number
  done_symbols: number
  current_symbol: string
  found: number
  new: number
  vip_skipped_old: number
  errors: string[]
  started_at: string
  finished_at: string | null
}

export interface Summary {
  active_symbols: number
  pending: number
  needs_review: number
  vip_sent_today: number
  shareholder_sent_today: number
  shareholder_sent_total: number
  shareholders: number
  vips: number
  last_sync_at: string | null
  last_run: SyncRun | null
  sandbox: boolean
  auto_sync: boolean
  auto_sync_minutes: number
  next_sync_at: string | null
  today: string
}

export interface Shareholder {
  id: number
  full_name: string
  mobile: string
  batch_no: number
  is_active: boolean
}

export interface Groups {
  batch_count: number
  total: number
  active: number
  groups: { batch_no: number; total: number; active: number }[]
}

export interface ImportReport {
  total: number
  inserted: number
  updated: number
  duplicates: number
  invalid: number
  invalid_rows: { row: number; name: string; value: string; reason: string }[]
}

export interface Vip {
  id: number
  full_name: string
  role: string
  mobile: string
  is_active: boolean
  all_symbols: boolean
  symbol_ids: number[]
}

export interface SmsAccount {
  username: string
  api_key_hint: string
  sender: string
  vip_pattern_code: string
  vip_pattern_vars: string
  shareholder_pattern_code: string
  shareholder_pattern_vars: string
}

export interface SmsProviderInfo {
  name: string
  label: string
  key_label: string
  needs_username: boolean
  help: string
  pattern_help: string
}

export interface SmsSettings {
  sandbox: boolean
  provider: string
  accounts: Record<string, SmsAccount>
  providers: SmsProviderInfo[]
  digits: 'fa' | 'en'
  chunk_size: number
  chunk_delay: number
}

export interface TelegramSettings {
  enabled: boolean
  bot_token_hint: string
  chat_id: string
  auto_publish: boolean
  api_base: string
  proxy: string
}

export interface Templates {
  vip: string
  shareholder: string
  telegram: string
}

export interface Settings {
  sms: SmsSettings
  telegram: TelegramSettings
  scheduler: { enabled: boolean; interval_minutes: number }
  templates: Templates
  general: { batch_count: number; vip_max_age_hours: number; lookback_days: number }
  placeholders: Record<string, string>
  default_templates: Templates
}

export interface TestResult {
  ok: boolean
  message: string
}
```

---

## FILE: codal-sms-hub/frontend/src/main.tsx

```tsx
import '@fontsource-variable/vazirmatn'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'

import { App } from './App'
import './index.css'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
```

---

## FILE: codal-sms-hub/frontend/src/pages/Announcements.tsx

```tsx
import { Crown, FileText, MessageSquareText, Search, Send, Undo2 } from 'lucide-react'
import { useState } from 'react'

import { JalaliDatePicker } from '../components/JalaliDatePicker'
import { ExtractedFields, GroupPicker, Issues, LetterHeader, TestSend } from '../components/letter'
import { SmsEditor } from '../components/sms'
import { useSummary } from '../components/summary'
import { useToast } from '../components/toast'
import { Alert, Badge, Button, Card, EmptyState, Field, Loading, Modal, Pagination, QueryView, SymbolBadge, Tabs } from '../components/ui'
import { api, useQuery } from '../lib/api'
import { ANNOUNCEMENT_STATUS, CATEGORIES, fa, VIP_STATUS } from '../lib/format'
import type { Announcement, AnnouncementDetail, Groups, Page, SymbolItem } from '../lib/types'

type Channel = 'telegram' | 'vip' | 'shareholder'

/** «انتشار دستی»: any letter to any audience, whatever its symbol's settings are. */
function Publish({ letter, onDone }: { letter: AnnouncementDetail; onDone: (letter: AnnouncementDetail) => void }) {
  const toast = useToast()
  const { summary } = useSummary()
  const { data: groups } = useQuery<Groups>('/shareholders/groups')
  const [channel, setChannel] = useState<Channel>('telegram')
  const [texts, setTexts] = useState<Record<Channel, string>>({ telegram: letter.telegram_text, vip: letter.vip_text, shareholder: letter.shareholder_text })
  const [selected, setSelected] = useState<number[]>([])
  const [force, setForce] = useState(false)
  const [busy, setBusy] = useState(false)
  const text = texts[channel]
  const setText = (value: string) => setTexts((old) => ({ ...old, [channel]: value }))

  const publish = async () => {
    setBusy(true)
    try {
      onDone(await api.post<AnnouncementDetail>(`/announcements/${letter.id}/publish`, { channel, text, groups: channel === 'shareholder' ? selected : null, force }))
      toast.success(channel === 'telegram' ? 'در کانال تلگرام منتشر شد.' : 'پیامک در صف ارسال قرار گرفت.')
    } catch (error) {
      toast.error(error)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="space-y-4">
      <Tabs
        value={channel}
        onChange={setChannel}
        items={[
          { value: 'telegram', label: 'کانال تلگرام', icon: Send },
          { value: 'vip', label: 'مدیران', icon: Crown },
          { value: 'shareholder', label: 'سهامداران', icon: MessageSquareText },
        ]}
      />
      {channel === 'telegram' ? (
        <textarea dir="auto" rows={10} className="field leading-7" aria-label="متن پیام تلگرام" value={text} onChange={(e) => setText(e.target.value)} />
      ) : (
        <>
          <SmsEditor key={channel} announcementId={letter.id} audience={channel} value={text} onChange={setText} />
          <TestSend announcementId={letter.id} text={text} />
        </>
      )}
      {channel === 'shareholder' && (
        <>
          <GroupPicker letter={letter} groups={groups} selected={selected} onChange={setSelected} allowSent={force} />
          {letter.groups.some((g) => g.status) && (
            <label className="flex cursor-pointer items-center gap-2 text-sm text-slate-600">
              <input type="checkbox" className="accent-brand-700" checked={force} onChange={(e) => setForce(e.target.checked)} />
              اجازه بده برای گروهی که قبلاً پیامک گرفته دوباره ارسال شود
            </label>
          )}
        </>
      )}
      {channel !== 'telegram' && !summary?.sandbox && <Alert tone="red">ارسال واقعی است و قابل برگشت نیست.</Alert>}
      <div className="flex justify-end">
        <Button variant="success" icon={Send} loading={busy} disabled={!text.trim() || (channel === 'shareholder' && !selected.length)} onClick={publish}>
          {channel === 'telegram' ? 'انتشار در تلگرام' : 'ارسال پیامک'}
        </Button>
      </div>
    </div>
  )
}

function Detail({ id, onClose, onChanged }: { id: number; onClose: () => void; onChanged: () => void }) {
  const toast = useToast()
  const { data: letter, error, setData } = useQuery<AnnouncementDetail>(`/announcements/${id}`)
  const [tab, setTab] = useState<'facts' | 'text' | 'json' | 'publish'>('facts')

  const requeue = async () => {
    try {
      setData(await api.post<AnnouncementDetail>(`/announcements/${id}/requeue`))
      toast.success('اطلاعیه به صف تایید سهامداران رفت.')
      onChanged()
    } catch (failure) {
      toast.error(failure)
    }
  }

  return (
    <Modal title="جزئیات اطلاعیه" wide onClose={onClose}>
      {error && !letter ? (
        <Alert tone="red">{error}</Alert>
      ) : !letter ? (
        <Loading />
      ) : (
        <div className="space-y-4">
          <LetterHeader letter={letter} />
          <div className="flex flex-wrap items-center gap-2 text-xs text-slate-600">
            <Badge tone={ANNOUNCEMENT_STATUS[letter.status].tone}>{ANNOUNCEMENT_STATUS[letter.status].label}</Badge>
            <span>پیامک مدیران: {VIP_STATUS[letter.vip_status] ?? '—'}</span>
            <span>تلگرام: {letter.telegram_status === 'sent' ? 'منتشر شده' : letter.telegram_status === 'failed' ? 'ناموفق' : 'منتشر نشده'}</span>
            {(letter.status === 'archived' || letter.status === 'rejected') && (
              <Button size="sm" icon={Undo2} onClick={requeue} className="ms-auto">
                افزودن به صف تایید سهامداران
              </Button>
            )}
          </div>
          <Tabs
            value={tab}
            onChange={setTab}
            items={[
              { value: 'facts', label: 'داده‌های استخراج‌شده' },
              { value: 'text', label: 'متن کامل' },
              { value: 'json', label: 'خروجی خام' },
              { value: 'publish', label: 'انتشار دستی' },
            ]}
          />
          {tab === 'facts' && (
            <>
              <Issues issues={letter.issues} />
              <ExtractedFields letter={letter} />
            </>
          )}
          {tab === 'text' && <p className="max-h-[50vh] overflow-y-auto whitespace-pre-wrap rounded-lg bg-slate-50 p-3 text-sm leading-7">{letter.content_text || 'متنی از این اطلاعیه خوانده نشده است.'}</p>}
          {tab === 'json' && (
            <pre dir="ltr" className="max-h-[50vh] overflow-auto rounded-lg bg-slate-900 p-3 text-left text-xs leading-6 text-slate-100">
              {JSON.stringify(letter.extracted, null, 2)}
            </pre>
          )}
          {tab === 'publish' && (
            <Publish
              letter={letter}
              onDone={(fresh) => {
                setData(fresh)
                onChanged()
              }}
            />
          )}
        </div>
      )}
    </Modal>
  )
}

const EMPTY = { q: '', symbol: '', category: '', status: '', from_date: '', to_date: '' }

export function Announcements() {
  const toast = useToast()
  const { reload: reloadSummary } = useSummary()
  const { data: symbols } = useQuery<SymbolItem[]>('/symbols')
  const [filters, setFilters] = useState(EMPTY)
  const [page, setPage] = useState(1)
  const [open, setOpen] = useState<number | null>(null)
  const [publishing, setPublishing] = useState<number | null>(null)
  const list = useQuery<Page<Announcement>>('/announcements', { ...filters, page })
  const filter = (change: Partial<typeof EMPTY>) => {
    setFilters((old) => ({ ...old, ...change }))
    setPage(1)
  }
  const telegram = async (letter: Announcement) => {
    setPublishing(letter.id)
    try {
      await api.post(`/announcements/${letter.id}/publish`, { channel: 'telegram', text: '' })
      toast.success('در کانال تلگرام منتشر شد.')
      list.reload()
    } catch (error) {
      toast.error(error)
    } finally {
      setPublishing(null)
    }
  }

  return (
    <>
      <Card>
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-6">
          <div className="col-span-2">
            <Field label="جستجو در عنوان یا کد رهگیری">
              <span className="relative block">
                <Search className="pointer-events-none absolute start-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
                <input className="field ps-9" value={filters.q} onChange={(e) => filter({ q: e.target.value })} />
              </span>
            </Field>
          </div>
          <Field label="نماد">
            <select className="field" value={filters.symbol} onChange={(e) => filter({ symbol: e.target.value })}>
              <option value="">همه</option>
              {symbols?.map((s) => <option key={s.id}>{s.symbol}</option>)}
            </select>
          </Field>
          <Field label="دسته‌بندی">
            <select className="field" value={filters.category} onChange={(e) => filter({ category: e.target.value })}>
              <option value="">همه</option>
              {Object.entries(CATEGORIES).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </Field>
          <Field label="وضعیت">
            <select className="field" value={filters.status} onChange={(e) => filter({ status: e.target.value })}>
              <option value="">همه</option>
              {Object.entries(ANNOUNCEMENT_STATUS).map(([value, { label }]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </Field>
          <div className="col-span-2 grid grid-cols-2 gap-3 lg:col-span-6 lg:max-w-md">
            <JalaliDatePicker label="از تاریخ" placeholder="از تاریخ" value={filters.from_date} onChange={(from_date) => filter({ from_date })} />
            <JalaliDatePicker label="تا تاریخ" placeholder="تا تاریخ" value={filters.to_date} onChange={(to_date) => filter({ to_date })} />
          </div>
        </div>
      </Card>

      <Card>
        <QueryView query={list}>
          {(data) =>
            data.items.length === 0 ? (
              <EmptyState icon={FileText} title="اطلاعیه‌ای پیدا نشد">
                فیلترها را تغییر دهید یا از داشبورد «بررسی آنلاین کدال» را بزنید.
              </EmptyState>
            ) : (
              <>
                <ul className="-mx-4 divide-y divide-slate-100">
                  {data.items.map((letter) => {
                    const status = ANNOUNCEMENT_STATUS[letter.status]
                    return (
                      <li key={letter.id} className="flex flex-col gap-3 px-4 py-3 sm:flex-row sm:items-center">
                        <button type="button" onClick={() => setOpen(letter.id)} className="min-w-0 flex-1 space-y-1.5 rounded text-start">
                          <span className="flex flex-wrap items-center gap-1.5">
                            <SymbolBadge symbol={letter.symbol} />
                            <Badge tone={status.tone}>{status.label}</Badge>
                            <Badge>{letter.category_label}</Badge>
                            <span className="text-xs text-slate-500">{fa(letter.publish_datetime)}</span>
                          </span>
                          <span className="block font-medium leading-7 text-slate-800">{fa(letter.title)}</span>
                          {letter.key_fact && <span className="block text-xs text-slate-600">{fa(letter.key_fact)}</span>}
                        </button>
                        <div className="flex shrink-0 gap-2">
                          <Button size="sm" icon={FileText} onClick={() => setOpen(letter.id)}>
                            جزئیات و انتشار
                          </Button>
                          <Button size="sm" variant="ghost" icon={Send} loading={publishing === letter.id} disabled={letter.telegram_status === 'sent'} onClick={() => telegram(letter)}>
                            {letter.telegram_status === 'sent' ? 'منتشر شده' : 'انتشار در تلگرام'}
                          </Button>
                        </div>
                      </li>
                    )
                  })}
                </ul>
                <Pagination page={data.page} size={data.size} total={data.total} onChange={setPage} />
              </>
            )
          }
        </QueryView>
      </Card>
      {open && (
        <Detail
          id={open}
          onClose={() => setOpen(null)}
          onChanged={() => {
            list.reload()
            reloadSummary()
          }}
        />
      )}
    </>
  )
}
```

---

## FILE: codal-sms-hub/frontend/src/pages/Audiences.tsx

```tsx
import { Crown, Download, Pencil, Plus, Search, Split, Trash2, Upload, Users } from 'lucide-react'
import { useRef, useState } from 'react'

import { useSummary } from '../components/summary'
import { useToast } from '../components/toast'
import { Alert, Badge, Button, Card, Confirm, EmptyState, Field, IconButton, Modal, Pagination, QueryView, SymbolBadge, Tabs, Toggle } from '../components/ui'
import { api, useQuery } from '../lib/api'
import { fa, faNumber } from '../lib/format'
import type { Groups, ImportReport, Page, Shareholder, SymbolItem, Vip } from '../lib/types'

// --- Shareholders ---------------------------------------------------------------------------------

function ShareholderForm({ item, groups, onClose, onSaved }: { item?: Shareholder; groups: number; onClose: () => void; onSaved: () => void }) {
  const toast = useToast()
  const [draft, setDraft] = useState({ full_name: item?.full_name ?? '', mobile: item?.mobile ?? '', batch_no: item?.batch_no ?? 0, is_active: item?.is_active ?? true })
  const [busy, setBusy] = useState(false)
  const count = Math.max(groups, item?.batch_no ?? 0)
  const save = async () => {
    setBusy(true)
    const body = { ...draft, batch_no: draft.batch_no || null }
    try {
      await (item ? api.put(`/shareholders/${item.id}`, body) : api.post('/shareholders', body))
      toast.success('ذخیره شد.')
      onSaved()
      onClose()
    } catch (error) {
      toast.error(error)
      setBusy(false)
    }
  }
  return (
    <Modal
      title={item ? 'ویرایش سهامدار' : 'افزودن سهامدار'}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>انصراف</Button>
          <Button variant="primary" loading={busy} disabled={!draft.mobile.trim()} onClick={save}>
            ذخیره
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        <Field label="نام و نام خانوادگی">
          <input className="field" autoFocus value={draft.full_name} onChange={(e) => setDraft({ ...draft, full_name: e.target.value })} />
        </Field>
        <Field label="شماره موبایل">
          <input className="field" dir="ltr" inputMode="tel" placeholder="09121234567" value={draft.mobile} onChange={(e) => setDraft({ ...draft, mobile: e.target.value })} />
        </Field>
        <Field label="گروه ارسال">
          <select className="field" value={draft.batch_no} onChange={(e) => setDraft({ ...draft, batch_no: Number(e.target.value) })}>
            <option value={0}>خودکار (کم‌جمعیت‌ترین گروه)</option>
            {Array.from({ length: count }, (_, i) => (
              <option key={i + 1} value={i + 1}>
                گروه {fa(i + 1)}
              </option>
            ))}
          </select>
        </Field>
        <Toggle checked={draft.is_active} onChange={(is_active) => setDraft({ ...draft, is_active })} label="فعال" hint="برای فرد غیرفعال پیامکی ارسال نمی‌شود." />
      </div>
    </Modal>
  )
}

function ImportCard({ onDone }: { onDone: () => void }) {
  const toast = useToast()
  const input = useRef<HTMLInputElement>(null)
  const [replace, setReplace] = useState(false)
  const [pending, setPending] = useState<File | null>(null)
  const [report, setReport] = useState<ImportReport | null>(null)
  const [busy, setBusy] = useState(false)

  const upload = async (file: File) => {
    setBusy(true)
    const form = new FormData()
    form.append('file', file)
    form.append('replace', String(replace))
    try {
      setReport(await api.post<ImportReport>('/shareholders/import', form))
      onDone()
    } catch (error) {
      toast.error(error)
    } finally {
      setBusy(false)
      setPending(null)
      setReplace(false)
    }
  }

  return (
    <Card title="ورود از اکسل" icon={Upload}>
      <div className="space-y-3">
        <p className="text-sm leading-7 text-slate-600">فایل xlsx یا csv با ستون نام و شماره موبایل. شماره‌ها خودکار به شکل ۰۹ درمی‌آیند و موارد تکراری و نامعتبر کنار گذاشته می‌شوند.</p>
        <Toggle checked={replace} onChange={setReplace} label="جایگزینی کامل فهرست" hint="هر کس در فایل نباشد از فهرست حذف می‌شود." />
        <input
          ref={input}
          type="file"
          accept=".xlsx,.csv"
          className="hidden"
          aria-label="فایل سهامداران"
          onChange={(event) => {
            const file = event.target.files?.[0]
            event.target.value = ''
            if (file) replace ? setPending(file) : void upload(file)
          }}
        />
        <div className="flex flex-wrap gap-2">
          <Button variant="primary" icon={Upload} loading={busy} onClick={() => input.current?.click()}>
            انتخاب و ورود فایل
          </Button>
          <Button icon={Download} onClick={() => api.download('/shareholders/sample', 'sample_shareholders.xlsx').catch(toast.error)}>
            دانلود فایل نمونه
          </Button>
        </div>
      </div>
      {pending && (
        <Confirm title="جایگزینی کامل فهرست" action="جایگزین شود" danger busy={busy} onClose={() => setPending(null)} onConfirm={() => upload(pending)}>
          <p>همه‌ی سهامدارانی که در فایل «{pending.name}» نیستند از فهرست حذف می‌شوند. ادامه می‌دهید؟</p>
        </Confirm>
      )}
      {report && (
        <Modal title="گزارش ورود فایل" onClose={() => setReport(null)}>
          <div className="space-y-4">
            <dl className="grid grid-cols-2 gap-2 sm:grid-cols-4">
              {[
                ['افزوده شد', report.inserted, 'text-emerald-700'],
                ['به‌روز شد', report.updated, 'text-sky-700'],
                ['تکراری', report.duplicates, 'text-slate-600'],
                ['نامعتبر', report.invalid, 'text-red-700'],
              ].map(([label, value, color]) => (
                <div key={label} className="rounded-lg bg-slate-50 p-3 text-center">
                  <dd className={`text-xl font-bold ${color}`}>{faNumber(Number(value))}</dd>
                  <dt className="text-xs text-slate-500">{label}</dt>
                </div>
              ))}
            </dl>
            <p className="text-sm text-slate-600">از {faNumber(report.total)} سطر خوانده‌شده.</p>
            {report.invalid_rows.length > 0 && (
              <div className="max-h-64 overflow-auto rounded-lg border border-slate-200">
                <table className="w-full text-xs">
                  <thead className="bg-slate-50">
                    <tr>
                      <th className="th">سطر</th>
                      <th className="th">نام</th>
                      <th className="th">مقدار</th>
                      <th className="th">علت</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {report.invalid_rows.map((row) => (
                      <tr key={row.row}>
                        <td className="td">{fa(row.row)}</td>
                        <td className="td">{row.name || '—'}</td>
                        <td className="td" dir="ltr">
                          {row.value || '—'}
                        </td>
                        <td className="td">{row.reason}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </Modal>
      )}
    </Card>
  )
}

function GroupCard({ groups, onChanged }: { groups: Groups; onChanged: () => void }) {
  const toast = useToast()
  const [mode, setMode] = useState<'count' | 'size'>('count')
  const [value, setValue] = useState(String(groups.batch_count))
  const [busy, setBusy] = useState(false)
  const split = async () => {
    setBusy(true)
    try {
      await api.post('/shareholders/regroup', { [mode]: Number(value) })
      toast.success('گروه‌بندی انجام شد.')
      onChanged()
    } catch (error) {
      toast.error(error)
    } finally {
      setBusy(false)
    }
  }
  return (
    <Card title="گروه‌بندی ارسال" icon={Split}>
      <div className="space-y-4">
        <div className="flex flex-wrap gap-2">
          {groups.groups.length === 0 && <span className="text-sm text-slate-500">پس از ورود فایل، سهامداران خودکار در {fa(groups.batch_count)} گروه پخش می‌شوند.</span>}
          {groups.groups.map((group) => (
            <span key={group.batch_no} className="rounded-lg bg-slate-100 px-3 py-1.5 text-sm">
              گروه {fa(group.batch_no)}: <b>{faNumber(group.active)}</b> نفر
            </span>
          ))}
        </div>
        <div className="grid grid-cols-[1fr_7rem_auto] items-end gap-2">
          <Field label="تقسیم دوباره بر اساس">
            <select className="field" value={mode} onChange={(e) => setMode(e.target.value as 'count' | 'size')}>
              <option value="count">تعداد گروه‌ها</option>
              <option value="size">تعداد نفرات هر گروه</option>
            </select>
          </Field>
          <Field label="عدد">
            <input className="field" type="number" min={1} value={value} onChange={(e) => setValue(e.target.value)} />
          </Field>
          <Button icon={Split} loading={busy} disabled={!(Number(value) > 0)} onClick={split}>
            تقسیم
          </Button>
        </div>
      </div>
    </Card>
  )
}

function Shareholders() {
  const toast = useToast()
  const { reload: reloadSummary } = useSummary()
  const groups = useQuery<Groups>('/shareholders/groups')
  const [q, setQ] = useState('')
  const [batch, setBatch] = useState('')
  const [page, setPage] = useState(1)
  const list = useQuery<Page<Shareholder>>('/shareholders', { q, batch_no: batch, page })
  const [form, setForm] = useState<{ item?: Shareholder } | null>(null)
  const [removing, setRemoving] = useState<Shareholder | null>(null)
  const changed = () => {
    list.reload()
    groups.reload()
    reloadSummary()
  }
  const remove = async () => {
    try {
      await api.delete(`/shareholders/${removing?.id}`)
      toast.success('سهامدار حذف شد.')
      setRemoving(null)
      changed()
    } catch (error) {
      toast.error(error)
    }
  }

  return (
    <>
      <div className="grid items-start gap-5 lg:grid-cols-2">
        <ImportCard onDone={changed} />
        {groups.data && <GroupCard key={groups.data.batch_count} groups={groups.data} onChanged={changed} />}
      </div>
      <Card
        title={`سهامداران${groups.data ? ` (${faNumber(groups.data.total)})` : ''}`}
        icon={Users}
        actions={
          <Button size="sm" variant="primary" icon={Plus} onClick={() => setForm({})}>
            افزودن سهامدار
          </Button>
        }
      >
        <div className="mb-3 grid gap-3 sm:grid-cols-[1fr_12rem]">
          <span className="relative block">
            <Search className="pointer-events-none absolute start-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <input
              className="field ps-9"
              aria-label="جستجو در نام یا موبایل"
              placeholder="جستجو در نام یا موبایل"
              value={q}
              onChange={(e) => {
                setQ(e.target.value)
                setPage(1)
              }}
            />
          </span>
          <select
            className="field"
            aria-label="گروه"
            value={batch}
            onChange={(e) => {
              setBatch(e.target.value)
              setPage(1)
            }}
          >
            <option value="">همه گروه‌ها</option>
            {groups.data?.groups.map((g) => (
              <option key={g.batch_no} value={g.batch_no}>
                گروه {fa(g.batch_no)}
              </option>
            ))}
          </select>
        </div>
        <QueryView query={list}>
          {(data) =>
            data.items.length === 0 ? (
              <EmptyState icon={Users} title={q || batch ? 'کسی با این مشخصات پیدا نشد' : 'فهرست سهامداران خالی است'}>
                {!q && !batch && 'فایل نمونه را دانلود کنید، پر کنید و از بخش «ورود از اکسل» وارد کنید.'}
              </EmptyState>
            ) : (
              <>
                <div className="-mx-4 overflow-x-auto">
                  <table className="w-full">
                    <thead className="border-y border-slate-200 bg-slate-50">
                      <tr>
                        <th className="th">نام</th>
                        <th className="th">موبایل</th>
                        <th className="th">گروه</th>
                        <th className="th">وضعیت</th>
                        <th className="th" />
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {data.items.map((item) => (
                        <tr key={item.id}>
                          <td className="td">{item.full_name || '—'}</td>
                          <td className="td">
                            <bdi dir="ltr">{fa(item.mobile)}</bdi>
                          </td>
                          <td className="td whitespace-nowrap">گروه {fa(item.batch_no)}</td>
                          <td className="td">
                            <Badge tone={item.is_active ? 'green' : 'slate'}>{item.is_active ? 'فعال' : 'غیرفعال'}</Badge>
                          </td>
                          <td className="td whitespace-nowrap text-end">
                            <IconButton icon={Pencil} label="ویرایش" onClick={() => setForm({ item })} />
                            <IconButton icon={Trash2} label="حذف" danger onClick={() => setRemoving(item)} />
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <Pagination page={data.page} size={data.size} total={data.total} onChange={setPage} />
              </>
            )
          }
        </QueryView>
      </Card>
      {form && <ShareholderForm item={form.item} groups={groups.data?.batch_count ?? 4} onClose={() => setForm(null)} onSaved={changed} />}
      {removing && (
        <Confirm title="حذف سهامدار" action="حذف شود" danger onClose={() => setRemoving(null)} onConfirm={remove}>
          <p>
            «{removing.full_name || fa(removing.mobile)}» از فهرست سهامداران حذف می‌شود.
          </p>
        </Confirm>
      )}
    </>
  )
}

// --- VIPs -----------------------------------------------------------------------------------------

function VipForm({ item, symbols, onClose, onSaved }: { item?: Vip; symbols: SymbolItem[]; onClose: () => void; onSaved: () => void }) {
  const toast = useToast()
  const [draft, setDraft] = useState({
    full_name: item?.full_name ?? '',
    role: item?.role ?? '',
    mobile: item?.mobile ?? '',
    is_active: item?.is_active ?? true,
    all_symbols: item?.all_symbols ?? true,
    symbol_ids: item?.symbol_ids ?? [],
  })
  const [busy, setBusy] = useState(false)
  const set = (change: Partial<typeof draft>) => setDraft((old) => ({ ...old, ...change }))
  const save = async () => {
    setBusy(true)
    try {
      await (item ? api.put(`/vips/${item.id}`, draft) : api.post('/vips', draft))
      toast.success('ذخیره شد.')
      onSaved()
      onClose()
    } catch (error) {
      toast.error(error)
      setBusy(false)
    }
  }
  return (
    <Modal
      title={item ? 'ویرایش فرد' : 'افزودن مدیر یا فرد خاص'}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>انصراف</Button>
          <Button variant="primary" loading={busy} disabled={!draft.full_name.trim() || !draft.mobile.trim()} onClick={save}>
            ذخیره
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        <Field label="نام و نام خانوادگی">
          <input className="field" autoFocus value={draft.full_name} onChange={(e) => set({ full_name: e.target.value })} />
        </Field>
        <Field label="سمت یا برچسب">
          <input className="field" placeholder="مدیرعامل / رئیس" value={draft.role} onChange={(e) => set({ role: e.target.value })} />
        </Field>
        <Field label="شماره موبایل">
          <input className="field" dir="ltr" inputMode="tel" placeholder="09121234567" value={draft.mobile} onChange={(e) => set({ mobile: e.target.value })} />
        </Field>
        <Toggle checked={draft.is_active} onChange={(is_active) => set({ is_active })} label="فعال" />
        <Toggle checked={draft.all_symbols} onChange={(all_symbols) => set({ all_symbols })} label="همه نمادها" hint="نمادهایی که بعداً اضافه شوند هم برای این فرد ارسال می‌شود." />
        {!draft.all_symbols && (
          <div className="grid grid-cols-2 gap-2">
            {symbols.map((symbol) => (
              <label key={symbol.id} className="flex cursor-pointer items-center gap-2 rounded-lg border border-slate-200 px-3 py-2 text-sm">
                <input
                  type="checkbox"
                  className="accent-brand-700"
                  checked={draft.symbol_ids.includes(symbol.id)}
                  onChange={(e) => set({ symbol_ids: e.target.checked ? [...draft.symbol_ids, symbol.id] : draft.symbol_ids.filter((id) => id !== symbol.id) })}
                />
                {symbol.symbol}
              </label>
            ))}
          </div>
        )}
      </div>
    </Modal>
  )
}

function Vips() {
  const toast = useToast()
  const { reload: reloadSummary } = useSummary()
  const list = useQuery<Vip[]>('/vips')
  const { data: symbols = [] } = useQuery<SymbolItem[]>('/symbols')
  const [form, setForm] = useState<{ item?: Vip } | null>(null)
  const [removing, setRemoving] = useState<Vip | null>(null)
  const changed = () => {
    list.reload()
    reloadSummary()
  }
  const toggle = async (item: Vip, is_active: boolean) => {
    try {
      await api.put(`/vips/${item.id}`, { ...item, is_active })
      changed()
    } catch (error) {
      toast.error(error)
    }
  }
  const remove = async () => {
    try {
      await api.delete(`/vips/${removing?.id}`)
      toast.success('حذف شد.')
      setRemoving(null)
      changed()
    } catch (error) {
      toast.error(error)
    }
  }
  return (
    <Card
      title="افراد خاص و مدیران"
      icon={Crown}
      actions={
        <Button size="sm" variant="primary" icon={Plus} onClick={() => setForm({})}>
          افزودن فرد
        </Button>
      }
    >
      <div className="mb-3">
        <Alert tone="blue">پیامک این افراد بلافاصله پس از دیده شدن اطلاعیه در کدال و بدون نیاز به تایید ارسال می‌شود.</Alert>
      </div>
      <QueryView query={list}>
        {(vips) =>
          vips.length === 0 ? (
            <EmptyState icon={Crown} title="هنوز کسی اضافه نشده است">
              مدیرعامل و افرادی را که باید فوری باخبر شوند اضافه کنید.
            </EmptyState>
          ) : (
            <div className="-mx-4 overflow-x-auto">
              <table className="w-full">
                <thead className="border-y border-slate-200 bg-slate-50">
                  <tr>
                    <th className="th">نام</th>
                    <th className="th">موبایل</th>
                    <th className="th">نمادها</th>
                    <th className="th">فعال</th>
                    <th className="th" />
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {vips.map((item) => (
                    <tr key={item.id}>
                      <td className="td">
                        <span className="font-medium text-slate-800">{item.full_name}</span>
                        <span className="block text-xs text-slate-500">{item.role}</span>
                      </td>
                      <td className="td">
                        <bdi dir="ltr">{fa(item.mobile)}</bdi>
                      </td>
                      <td className="td">
                        <span className="flex flex-wrap gap-1">
                          {item.all_symbols ? <Badge tone="blue">همه نمادها</Badge> : symbols.filter((s) => item.symbol_ids.includes(s.id)).map((s) => <SymbolBadge key={s.id} symbol={s.symbol} />)}
                        </span>
                      </td>
                      <td className="td">
                        <Toggle checked={item.is_active} onChange={(value) => toggle(item, value)} name={`فعال بودن ${item.full_name}`} />
                      </td>
                      <td className="td whitespace-nowrap text-end">
                        <IconButton icon={Pencil} label={`ویرایش ${item.full_name}`} onClick={() => setForm({ item })} />
                        <IconButton icon={Trash2} label={`حذف ${item.full_name}`} danger onClick={() => setRemoving(item)} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        }
      </QueryView>
      {form && <VipForm item={form.item} symbols={symbols} onClose={() => setForm(null)} onSaved={changed} />}
      {removing && (
        <Confirm title="حذف فرد" action="حذف شود" danger onClose={() => setRemoving(null)} onConfirm={remove}>
          <p>«{removing.full_name}» دیگر پیامکی دریافت نمی‌کند.</p>
        </Confirm>
      )}
    </Card>
  )
}

export function Audiences() {
  const [tab, setTab] = useState<'shareholders' | 'vips'>('shareholders')
  return (
    <>
      <Tabs
        value={tab}
        onChange={setTab}
        items={[
          { value: 'shareholders', label: 'لیست سهامداران (اکسل)', icon: Users },
          { value: 'vips', label: 'افراد خاص / مدیران', icon: Crown },
        ]}
      />
      {tab === 'shareholders' ? <Shareholders /> : <Vips />}
    </>
  )
}
```

---

## FILE: codal-sms-hub/frontend/src/pages/Dashboard.tsx

```tsx
import { AlertTriangle, CheckCircle2, ClipboardCheck, Clock, Crown, RefreshCw, Smartphone, Tags, Users, type LucideIcon } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'

import { JalaliDatePicker } from '../components/JalaliDatePicker'
import { Link } from '../components/Layout'
import { SmsBubble } from '../components/sms'
import { useSummary } from '../components/summary'
import { useToast } from '../components/toast'
import { Alert, Badge, Button, Card, EmptyState, Field, Progress, QueryView, SymbolBadge, Tabs } from '../components/ui'
import { api, useQuery } from '../lib/api'
import { ANNOUNCEMENT_STATUS, CHANNELS, DISPATCH_STATUS, fa, faNumber } from '../lib/format'
import type { Dispatch, Feed, ReadyItem, SymbolItem, SyncRun } from '../lib/types'

function Kpi({ icon: Icon, label, value, note, to }: { icon: LucideIcon; label: string; value: string; note?: string; to: string }) {
  return (
    <Link to={to} className="block rounded-xl border border-slate-200 bg-white p-4 shadow-sm transition-colors hover:border-brand-300">
      <span className="flex items-center gap-2 text-xs text-slate-500">
        <Icon className="h-4 w-4 text-brand-600" />
        {label}
      </span>
      <span className="mt-1.5 block text-xl font-bold leading-8 text-slate-800">{value}</span>
      <span className="block min-h-5 text-xs leading-5 text-slate-500">{note}</span>
    </Link>
  )
}

function RunResult({ run }: { run: SyncRun }) {
  if (run.status === 'running')
    return (
      <div className="space-y-2" aria-live="polite">
        <p className="text-sm text-slate-600">
          در حال بررسی {run.current_symbol ? `نماد «${run.current_symbol}»` : 'کدال'}… {fa(run.done_symbols)} از {fa(run.total_symbols)} نماد
        </p>
        <Progress done={run.done_symbols} failed={0} total={run.total_symbols} />
      </div>
    )
  const failed = run.status === 'failed'
  return (
    <Alert tone={failed ? 'red' : run.errors.length ? 'amber' : 'green'} icon={failed || run.errors.length ? AlertTriangle : CheckCircle2}>
      <p>
        بازه‌ی {fa(run.from_date)} تا {fa(run.to_date)}: {faNumber(run.found)} اطلاعیه دیده شد و {faNumber(run.new)} مورد تازه ثبت شد.
      </p>
      {run.vip_skipped_old > 0 && <p>برای {faNumber(run.vip_skipped_old)} اطلاعیه‌ی قدیمی، پیامک خودکار به مدیران ارسال نشد.</p>}
      {run.errors.map((error) => (
        <p key={error}>{fa(error)}</p>
      ))}
    </Alert>
  )
}

function SyncWidget() {
  const toast = useToast()
  const { summary, reload } = useSummary()
  const { data: symbols } = useQuery<SymbolItem[]>('/symbols')
  const [symbolId, setSymbolId] = useState('')
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const [busy, setBusy] = useState(false)
  const [runId, setRunId] = useState<number | null>(null)
  const started = useRef<number | null>(null)
  const active = runId ?? (summary?.last_run?.status === 'running' ? summary.last_run.id : null)
  const { data: live } = useQuery<SyncRun>(active ? `/codal/runs/${active}` : null, undefined, 1500)
  const run = live ?? summary?.last_run ?? undefined
  const running = run?.status === 'running'

  useEffect(() => {
    if (running && run) started.current = run.id
    else if (run && started.current === run.id) {
      started.current = null
      setRunId(null)
      reload()
    }
  }, [running, run, reload])

  const start = async () => {
    setBusy(true)
    try {
      const created = await api.post<SyncRun>('/codal/sync', { symbol_id: symbolId ? Number(symbolId) : null, from_date: from || null, to_date: to || null })
      started.current = created.id
      setRunId(created.id)
      toast.success('بررسی کدال شروع شد.')
    } catch (error) {
      toast.error(error)
    } finally {
      setBusy(false)
    }
  }

  return (
    <Card title="بررسی آنلاین کدال" icon={RefreshCw}>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-[1.3fr_1fr_1fr_auto] lg:items-end">
        <Field label="نماد">
          <select className="field" value={symbolId} onChange={(e) => setSymbolId(e.target.value)}>
            <option value="">همه نمادهای فعال</option>
            {symbols?.map((symbol) => (
              <option key={symbol.id} value={symbol.id}>
                {symbol.symbol}
                {symbol.company_name && ` - ${symbol.company_name}`}
              </option>
            ))}
          </select>
        </Field>
        <div>
          <span className="mb-1 block text-xs font-medium text-slate-600">از تاریخ</span>
          <JalaliDatePicker label="از تاریخ" value={from} onChange={setFrom} placeholder="یک هفته‌ی اخیر" />
        </div>
        <div>
          <span className="mb-1 block text-xs font-medium text-slate-600">تا تاریخ</span>
          <JalaliDatePicker label="تا تاریخ" value={to} onChange={setTo} placeholder="امروز" />
        </div>
        <Button variant="primary" icon={RefreshCw} loading={busy || running} onClick={start}>
          بررسی آنلاین کدال
        </Button>
      </div>
      {run && (
        <div className="mt-4">
          <RunResult run={run} />
        </div>
      )}
    </Card>
  )
}

function audience(dispatch: Dispatch): string {
  const group = dispatch.batch_no ? ` · گروه ${fa(dispatch.batch_no)}` : ''
  return `${CHANNELS[dispatch.channel]}${group}`
}

function SentCard({ item }: { item: Dispatch }) {
  const status = DISPATCH_STATUS[item.status]
  return (
    <SmsBubble
      telegram={item.channel === 'telegram'}
      sender={
        <>
          {item.symbol && <SymbolBadge symbol={item.symbol} />}
          <span className="font-medium text-slate-700">{audience(item)}</span>
        </>
      }
      time={item.created_at}
      text={item.text}
      pages={item.pages}
      footer={
        <>
          {item.channel !== 'telegram' && (
            <span>
              {faNumber(item.sent)} از {faNumber(item.total)} گیرنده
            </span>
          )}
          <span className="ms-auto flex gap-1">
            {item.sandbox && <Badge>حالت تست</Badge>}
            <Badge tone={status.tone}>{status.label}</Badge>
          </span>
        </>
      }
    />
  )
}

function ReadyCard({ item }: { item: ReadyItem }) {
  const status = ANNOUNCEMENT_STATUS[item.status]
  return (
    <SmsBubble
      sender={
        <>
          <SymbolBadge symbol={item.symbol} />
          <span className="font-medium text-slate-700">پیامک سهامداران</span>
        </>
      }
      time={item.publish_datetime}
      text={item.text}
      pages={item.pages}
      footer={
        <>
          <Badge tone={status.tone}>{status.label}</Badge>
          <Link to={`/queue?id=${item.id}`} className="ms-auto font-semibold text-brand-700 hover:underline">
            بررسی و ارسال
          </Link>
        </>
      }
    />
  )
}

export function Dashboard() {
  const { summary } = useSummary()
  const feed = useQuery<Feed>('/dashboard/feed', undefined, 8000)
  const [tab, setTab] = useState<'sent' | 'ready'>('sent')
  const waiting = (summary?.pending ?? 0) + (summary?.needs_review ?? 0)

  return (
    <>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
        <Kpi to="/symbols" icon={Tags} label="نمادهای فعال" value={summary ? faNumber(summary.active_symbols) : '…'} note={summary?.auto_sync ? `بررسی خودکار هر ${fa(summary.auto_sync_minutes)} دقیقه` : 'بررسی خودکار خاموش است'} />
        <Kpi to="/queue" icon={ClipboardCheck} label="در انتظار تایید" value={summary ? faNumber(waiting) : '…'} note={summary?.needs_review ? `${fa(summary.needs_review)} مورد نیاز به بررسی دستی` : ''} />
        <Kpi to="/history" icon={Crown} label="پیامک مدیران امروز" value={summary ? faNumber(summary.vip_sent_today) : '…'} note={summary ? `${faNumber(summary.vips)} گیرنده‌ی فعال` : ''} />
        <Kpi to="/history" icon={Users} label="پیامک سهامداران امروز" value={summary ? faNumber(summary.shareholder_sent_today) : '…'} note={summary ? `${faNumber(summary.shareholder_sent_total)} پیامک از ابتدا` : ''} />
        <Kpi to="/announcements" icon={Clock} label="آخرین بررسی کدال" value={summary ? (summary.last_sync_at ? fa(summary.last_sync_at.slice(-5)) : 'انجام نشده') : '…'} note={summary?.last_sync_at ? fa(summary.last_sync_at.slice(0, 10)) : ''} />
      </div>

      <SyncWidget />

      <section className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="flex items-center gap-2 font-semibold text-slate-800">
            <Smartphone className="h-4 w-4 text-brand-600" />
            پیش‌نمایش زنده پیامک‌ها
            {feed.data && <span className="text-xs font-normal text-slate-500">به‌روزرسانی {fa(feed.data.refreshed_at.slice(-5))}</span>}
          </h2>
          <Tabs
            value={tab}
            onChange={setTab}
            items={[
              { value: 'sent', label: 'ارسال‌شده' },
              { value: 'ready', label: `آماده ارسال${feed.data?.ready.length ? ` (${fa(feed.data.ready.length)})` : ''}` },
            ]}
          />
        </div>
        <QueryView query={feed}>
          {(data) =>
            data[tab].length === 0 ? (
              <Card>
                <EmptyState title={tab === 'sent' ? 'هنوز پیامکی ارسال نشده است' : 'پیامکی منتظر تایید نیست'}>
                  {tab === 'sent' ? 'با «بررسی آنلاین کدال» شروع کنید؛ پیامک مدیران بلافاصله اینجا دیده می‌شود.' : 'اطلاعیه‌ی تازه‌ی نمادهای مخصوص سهامداران، اینجا و در صف تایید دیده می‌شود.'}
                </EmptyState>
              </Card>
            ) : (
              <div className="grid items-start gap-4 md:grid-cols-2 xl:grid-cols-3">
                {tab === 'sent' ? data.sent.map((item) => <SentCard key={item.id} item={item} />) : data.ready.map((item) => <ReadyCard key={item.id} item={item} />)}
              </div>
            )
          }
        </QueryView>
      </section>
    </>
  )
}
```

---

## FILE: codal-sms-hub/frontend/src/pages/History.tsx

```tsx
import { Ban, History as HistoryIcon, ListChecks, RefreshCw, RotateCcw, Search } from 'lucide-react'
import { useState } from 'react'

import { JalaliDatePicker } from '../components/JalaliDatePicker'
import { useSummary } from '../components/summary'
import { useToast } from '../components/toast'
import { Badge, Button, Card, Confirm, EmptyState, Field, Pagination, Progress, QueryView, SymbolBadge, Tabs } from '../components/ui'
import { api, useQuery } from '../lib/api'
import { CHANNELS, DISPATCH_STATUS, fa, faNumber, LOG_STATUS } from '../lib/format'
import type { Dispatch, Groups, MessageLog, Page, SymbolItem } from '../lib/types'

const EMPTY = { symbol: '', channel: '', batch_no: '', status: '', from_date: '', to_date: '' }
type Filters = typeof EMPTY

function DispatchRow({ item, onChanged, onRecipients }: { item: Dispatch; onChanged: () => void; onRecipients: () => void }) {
  const toast = useToast()
  const [busy, setBusy] = useState('')
  const [askUnknown, setAskUnknown] = useState(false)
  const status = DISPATCH_STATUS[item.status]
  const active = item.status === 'queued' || item.status === 'running'
  const act = async (name: string, path: string, message: (count: number) => string) => {
    setBusy(name)
    try {
      const { count } = await api.post<{ count: number }>(`/dispatches/${item.id}/${path}`)
      toast.success(message(count))
      setAskUnknown(false)
      onChanged()
    } catch (error) {
      toast.error(error)
    } finally {
      setBusy('')
    }
  }
  const retried = (count: number) => `${faNumber(count)} پیامک دوباره در صف قرار گرفت.`
  const retry = async () => {
    // Recipients whose result is unknown may already have the message, so they are never resent silently.
    try {
      const unknown = await api.get<Page<MessageLog>>('/logs', { dispatch_id: item.id, status: 'unknown', size: 1 })
      if (unknown.total > 0) setAskUnknown(true)
      else await act('retry', 'retry', retried)
    } catch (error) {
      toast.error(error)
    }
  }

  return (
    <li className="space-y-2 px-4 py-4">
      <div className="flex flex-wrap items-center gap-2">
        {item.symbol && <SymbolBadge symbol={item.symbol} />}
        <span className="text-sm font-medium text-slate-800">
          {CHANNELS[item.channel]}
          {item.batch_no ? ` · گروه ${fa(item.batch_no)}` : ''}
        </span>
        <Badge tone={status.tone}>{status.label}</Badge>
        {item.sandbox && <Badge>حالت تست</Badge>}
        {item.is_auto && <Badge tone="blue">خودکار</Badge>}
        <span className="ms-auto text-xs text-slate-500">{fa(item.created_at)}</span>
      </div>
      {item.title && <p className="text-xs leading-6 text-slate-500">{fa(item.title)}</p>}
      <p className="line-clamp-3 whitespace-pre-line rounded-lg bg-slate-50 px-3 py-2 text-sm leading-7 text-slate-700">{item.text}</p>
      {item.error && <p className="text-xs text-red-700">{fa(item.error)}</p>}
      <div className="flex flex-wrap items-center gap-3">
        <div className="w-40">
          <Progress done={item.sent} failed={item.failed} total={item.total} />
        </div>
        <span className="text-xs text-slate-600">
          {faNumber(item.sent)} موفق از {faNumber(item.total)}
          {item.failed > 0 && `، ${faNumber(item.failed)} ناموفق`}
          {item.pages > 0 && ` · ${fa(item.pages)} صفحه`}
          {item.provider_label && ` · ${item.provider_label}`}
        </span>
        <span className="ms-auto flex flex-wrap gap-1">
          <Button size="sm" variant="ghost" icon={ListChecks} onClick={onRecipients}>
            گیرندگان
          </Button>
          {item.supports_delivery && !active && (
            <Button size="sm" variant="ghost" icon={RefreshCw} loading={busy === 'delivery'} onClick={() => act('delivery', 'delivery', (count) => `وضعیت ${faNumber(count)} گیرنده به‌روز شد.`)}>
              گزارش تحویل
            </Button>
          )}
          {active && (
            <Button size="sm" variant="ghost" icon={Ban} loading={busy === 'cancel'} onClick={() => act('cancel', 'cancel', () => 'ارسال متوقف شد.')}>
              توقف ارسال
            </Button>
          )}
          {!active && item.channel !== 'telegram' && item.sent < item.total && (
            <Button size="sm" icon={RotateCcw} loading={busy === 'retry'} onClick={retry}>
              ارسال دوباره ناموفق‌ها
            </Button>
          )}
        </span>
      </div>
      {askUnknown && (
        <Confirm title="نتیجه‌ی بعضی پیامک‌ها نامشخص است" action="ارسال دوباره" busy={busy === 'retry'} onClose={() => setAskUnknown(false)} onConfirm={() => act('retry', 'retry?include_unknown=true', retried)}>
          <p>برای بعضی گیرنده‌ها پاسخی از پنل پیامک نرسیده است و شاید پیامک را گرفته باشند. با ارسال دوباره ممکن است پیامک تکراری دریافت کنند. بهتر است اول گزارش پنل پیامک را ببینید.</p>
        </Confirm>
      )}
    </li>
  )
}

export function History() {
  const { reload: reloadSummary } = useSummary()
  const { data: symbols } = useQuery<SymbolItem[]>('/symbols')
  const { data: groups } = useQuery<Groups>('/shareholders/groups')
  const [tab, setTab] = useState<'dispatches' | 'logs'>('dispatches')
  const [filters, setFilters] = useState<Filters>(EMPTY)
  const [q, setQ] = useState('')
  const [dispatchId, setDispatchId] = useState<number | null>(null)
  const [page, setPage] = useState(1)
  const dispatches = useQuery<Page<Dispatch>>(tab === 'dispatches' ? '/dispatches' : null, { ...filters, page }, 6000)
  const logs = useQuery<Page<MessageLog>>(tab === 'logs' ? '/logs' : null, { ...filters, q, dispatch_id: dispatchId, page })
  const filter = (change: Partial<Filters>) => {
    setFilters((old) => ({ ...old, ...change }))
    setPage(1)
  }
  const show = (next: typeof tab, id: number | null = null) => {
    setTab(next)
    setDispatchId(id)
    setFilters(id ? EMPTY : { ...filters, status: '' })
    setQ('')
    setPage(1)
  }
  const statuses = tab === 'dispatches' ? DISPATCH_STATUS : LOG_STATUS

  return (
    <>
      <Tabs
        value={tab}
        onChange={(value) => show(value)}
        items={[
          { value: 'dispatches', label: 'ارسال‌ها', icon: HistoryIcon },
          { value: 'logs', label: 'ریز گیرندگان', icon: ListChecks },
        ]}
      />
      <Card>
        <div className="grid grid-cols-2 gap-3 md:grid-cols-3 lg:grid-cols-6">
          <Field label="نماد">
            <select className="field" value={filters.symbol} onChange={(e) => filter({ symbol: e.target.value })}>
              <option value="">همه</option>
              {symbols?.map((s) => <option key={s.id}>{s.symbol}</option>)}
            </select>
          </Field>
          <Field label="کانال">
            <select className="field" value={filters.channel} onChange={(e) => filter({ channel: e.target.value })}>
              <option value="">همه</option>
              {Object.entries(CHANNELS).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </Field>
          <Field label="گروه">
            <select className="field" value={filters.batch_no} onChange={(e) => filter({ batch_no: e.target.value })}>
              <option value="">همه</option>
              {groups?.groups.map((g) => (
                <option key={g.batch_no} value={g.batch_no}>
                  گروه {fa(g.batch_no)}
                </option>
              ))}
            </select>
          </Field>
          <Field label="وضعیت">
            <select className="field" value={filters.status} onChange={(e) => filter({ status: e.target.value })}>
              <option value="">همه</option>
              {Object.entries(statuses).map(([value, { label }]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </Field>
          <div>
            <span className="mb-1 block text-xs font-medium text-slate-600">از تاریخ</span>
            <JalaliDatePicker label="از تاریخ" placeholder="ابتدا" value={filters.from_date} onChange={(from_date) => filter({ from_date })} />
          </div>
          <div>
            <span className="mb-1 block text-xs font-medium text-slate-600">تا تاریخ</span>
            <JalaliDatePicker label="تا تاریخ" placeholder="امروز" value={filters.to_date} onChange={(to_date) => filter({ to_date })} />
          </div>
        </div>
      </Card>

      {tab === 'dispatches' ? (
        <Card>
          <QueryView query={dispatches}>
            {(data) =>
              data.items.length === 0 ? (
                <EmptyState icon={HistoryIcon} title="ارسالی با این مشخصات ثبت نشده است" />
              ) : (
                <>
                  <ul className="-mx-4 -mt-4 divide-y divide-slate-100">
                    {data.items.map((item) => (
                      <DispatchRow
                        key={item.id}
                        item={item}
                        onRecipients={() => show('logs', item.id)}
                        onChanged={() => {
                          dispatches.reload()
                          reloadSummary()
                        }}
                      />
                    ))}
                  </ul>
                  <Pagination page={data.page} size={data.size} total={data.total} onChange={setPage} />
                </>
              )
            }
          </QueryView>
        </Card>
      ) : (
        <Card>
          <div className="mb-3 flex flex-wrap items-center gap-3">
            <span className="relative block min-w-56 flex-1">
              <Search className="pointer-events-none absolute start-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
              <input
                className="field ps-9"
                aria-label="جستجو در نام یا موبایل"
                placeholder="جستجو در نام یا موبایل"
                value={q}
                onChange={(e) => {
                  setQ(e.target.value)
                  setPage(1)
                }}
              />
            </span>
            {dispatchId && (
              <Button size="sm" onClick={() => show('logs')}>
                نمایش گیرندگان همه ارسال‌ها
              </Button>
            )}
          </div>
          <QueryView query={logs}>
            {(data) =>
              data.items.length === 0 ? (
                <EmptyState icon={ListChecks} title="پیامکی با این مشخصات ثبت نشده است" />
              ) : (
                <>
                  <div className="-mx-4 overflow-x-auto">
                    <table className="w-full">
                      <thead className="border-y border-slate-200 bg-slate-50">
                        <tr>
                          {['زمان', 'نماد', 'کانال', 'گیرنده', 'وضعیت', 'شناسه پنل'].map((title) => (
                            <th key={title} className="th">
                              {title}
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100">
                        {data.items.map((item) => {
                          const status = LOG_STATUS[item.status]
                          return (
                            <tr key={item.id}>
                              <td className="td whitespace-nowrap text-xs">{fa(item.sent_at ?? item.created_at)}</td>
                              <td className="td">{item.symbol ? <SymbolBadge symbol={item.symbol} /> : '—'}</td>
                              <td className="td whitespace-nowrap text-xs">
                                {CHANNELS[item.channel]}
                                {item.batch_no ? ` · گروه ${fa(item.batch_no)}` : ''}
                              </td>
                              <td className="td">
                                {item.recipient_name && <span className="block">{item.recipient_name}</span>}
                                <bdi dir="ltr" className="text-xs text-slate-500">
                                  {item.channel === 'telegram' ? item.recipient : fa(item.recipient)}
                                </bdi>
                              </td>
                              <td className="td">
                                <Badge tone={status.tone}>{item.sandbox && item.status === 'sent' ? 'ثبت شد (تست)' : status.label}</Badge>
                                {item.error && <span className="mt-1 block max-w-xs text-xs text-red-700">{fa(item.error)}</span>}
                              </td>
                              <td className="td text-xs text-slate-500">
                                <bdi dir="ltr">{item.provider_message_id ?? '—'}</bdi>
                              </td>
                            </tr>
                          )
                        })}
                      </tbody>
                    </table>
                  </div>
                  <Pagination page={data.page} size={data.size} total={data.total} onChange={setPage} />
                </>
              )
            }
          </QueryView>
        </Card>
      )}
    </>
  )
}
```

---

## FILE: codal-sms-hub/frontend/src/pages/Login.tsx

```tsx
import { AlertTriangle, Eye, EyeOff, LogIn } from 'lucide-react'
import { useState, type FormEvent } from 'react'

import { Alert, Button, Field } from '../components/ui'
import { api, errorText, token } from '../lib/api'

export function Login({ onLogin }: { onLogin: () => void }) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [visible, setVisible] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      const { access_token } = await api.post<{ access_token: string }>('/auth/login', { username, password })
      token.set(access_token)
      onLogin()
    } catch (failure) {
      setError(errorText(failure))
      setBusy(false)
    }
  }

  return (
    <main className="flex min-h-screen items-center justify-center bg-brand-900 p-4">
      <form onSubmit={submit} className="w-full max-w-sm space-y-4 rounded-2xl bg-white p-6 shadow-xl">
        <div className="flex flex-col items-center gap-2 pb-2 text-center">
          <img src="/favicon.svg" alt="" className="h-14 w-14 rounded-xl" />
          <h1 className="text-lg font-bold text-slate-800">سامانه اطلاع‌رسانی کدال</h1>
          <p className="text-xs text-slate-500">شرکت سرمایه‌گذاری توسعه خوزستان</p>
        </div>
        <Field label="نام کاربری">
          <input className="field" dir="ltr" autoComplete="username" autoFocus required value={username} onChange={(e) => setUsername(e.target.value)} />
        </Field>
        <Field label="رمز عبور">
          <span className="relative block">
            <input className="field pr-10" dir="ltr" type={visible ? 'text' : 'password'} autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
            <button type="button" aria-label={visible ? 'پنهان کردن رمز' : 'نمایش رمز'} onClick={() => setVisible(!visible)} className="absolute right-2 top-1/2 -translate-y-1/2 rounded p-1 text-slate-400 hover:text-slate-700">
              {visible ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
            </button>
          </span>
        </Field>
        {error && (
          <Alert tone="red" icon={AlertTriangle}>
            {error}
          </Alert>
        )}
        <Button type="submit" variant="primary" icon={LogIn} loading={busy} className="w-full">
          ورود به پنل مدیریت
        </Button>
      </form>
    </main>
  )
}
```

---

## FILE: codal-sms-hub/frontend/src/pages/Queue.tsx

```tsx
import { Ban, CheckCircle2, ClipboardCheck, RefreshCw, Save, Send } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'

import { ExtractedFields, GroupPicker, Issues, LetterHeader, TestSend } from '../components/letter'
import { SmsEditor } from '../components/sms'
import { useSummary } from '../components/summary'
import { useToast } from '../components/toast'
import { Alert, Badge, Button, Card, Confirm, cx, EmptyState, Loading, Progress, QueryView, SymbolBadge } from '../components/ui'
import { api, useQuery } from '../lib/api'
import { ANNOUNCEMENT_STATUS, DISPATCH_STATUS, fa, faNumber, smsInfo } from '../lib/format'
import { navigate, useLocation } from '../lib/router'
import type { Announcement, AnnouncementDetail, Groups } from '../lib/types'

function Review({ id, onChanged }: { id: number; onChanged: () => void }) {
  const toast = useToast()
  const { summary } = useSummary()
  const [sending, setSending] = useState(false)
  const { data: letter, error, setData } = useQuery<AnnouncementDetail>(`/announcements/${id}`, undefined, sending ? 2500 : undefined)
  const { data: groups } = useQuery<Groups>('/shareholders/groups')
  const [text, setText] = useState<string | null>(null)
  const [warnings, setWarnings] = useState<string[]>([])
  const [checked, setChecked] = useState(false)
  const [selected, setSelected] = useState<number[]>([])
  const [ask, setAsk] = useState<'send' | 'reject' | null>(null)
  const [busy, setBusy] = useState('')
  const status = letter?.status

  useEffect(() => {
    if (sending && status !== 'sending') onChanged()
    setSending(status === 'sending')
  }, [status, sending, onChanged])
  // The groups still waiting are preselected, so the usual case is one click.
  const open = letter?.groups.filter((g) => !g.status).map((g) => g.batch_no) ?? []
  const openKey = open.join()
  useEffect(() => setSelected(openKey ? openKey.split(',').map(Number) : []), [openKey])

  if (error && !letter) return <Alert tone="red">{error}</Alert>
  if (!letter) return <Loading />

  const draft = text ?? letter.shareholder_text
  const mustCheck = letter.status === 'needs_review' || warnings.length > 0
  const people = selected.reduce((sum, batch) => sum + (groups?.groups.find((g) => g.batch_no === batch)?.active ?? 0), 0)
  const act = async (name: string, action: () => Promise<AnnouncementDetail>, message: string) => {
    setBusy(name)
    try {
      setData(await action())
      toast.success(message)
      setAsk(null)
      onChanged()
    } catch (failure) {
      toast.error(failure)
    } finally {
      setBusy('')
    }
  }
  const reprocess = () =>
    act('read', () => api.post<AnnouncementDetail>(`/announcements/${id}/reprocess`), 'اطلاعیه دوباره از کدال خوانده شد.').then(() => setText(null))

  return (
    <div className="space-y-5">
      <Card>
        <div className="space-y-4">
          <LetterHeader letter={letter} />
          <Issues issues={letter.issues} />
          <ExtractedFields letter={letter} />
          <Button size="sm" variant="ghost" icon={RefreshCw} loading={busy === 'read'} onClick={reprocess}>
            خواندن دوباره از کدال
          </Button>
        </div>
      </Card>

      <Card title="متن پیامک سهامداران">
        <SmsEditor announcementId={id} audience="shareholder" value={draft} onChange={setText} onWarnings={setWarnings} />
        <div className="mt-4 grid gap-4 border-t border-slate-100 pt-4 xl:grid-cols-2">
          <TestSend announcementId={id} text={draft} />
          <div className="flex items-end justify-end">
            <Button
              icon={Save}
              loading={busy === 'save'}
              disabled={text === null || text === letter.shareholder_text}
              onClick={() => act('save', () => api.patch<AnnouncementDetail>(`/announcements/${id}`, { shareholder_text: draft }), 'متن ذخیره شد.').then(() => setText(null))}
            >
              ذخیره پیش‌نویس
            </Button>
          </div>
        </div>
      </Card>

      <Card title="ارسال به سهامداران">
        <div className="space-y-4">
          <GroupPicker letter={letter} groups={groups} selected={selected} onChange={setSelected} />
          {letter.dispatches
            .filter((d) => d.channel === 'shareholder')
            .map((d) => (
              <div key={d.id} className="space-y-1">
                <div className="flex flex-wrap items-center gap-2 text-xs text-slate-600">
                  <span className="font-medium">گروه {fa(d.batch_no)}</span>
                  <Badge tone={DISPATCH_STATUS[d.status].tone}>{DISPATCH_STATUS[d.status].label}</Badge>
                  {d.sandbox && <Badge>حالت تست</Badge>}
                  <span>
                    {faNumber(d.sent)} از {faNumber(d.total)}
                  </span>
                  {d.error && <span className="text-red-700">{d.error}</span>}
                </div>
                <Progress done={d.sent} failed={d.failed} total={d.total} />
              </div>
            ))}
          {mustCheck && (
            <label className="flex cursor-pointer items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900">
              <input type="checkbox" className="mt-1.5 accent-amber-600" checked={checked} onChange={(e) => setChecked(e.target.checked)} />
              متن پیامک را با اطلاعیه‌ی کدال تطبیق دادم و درست است.
            </label>
          )}
          <div className="flex flex-wrap justify-between gap-2">
            <Button variant="ghost" icon={Ban} onClick={() => setAsk('reject')} disabled={letter.status === 'sending'}>
              رد کردن
            </Button>
            <Button
              variant="success"
              icon={Send}
              disabled={!selected.length || !draft.trim() || (mustCheck && !checked) || letter.status === 'sending'}
              onClick={() => setAsk('send')}
            >
              تایید و ارسال به سهامداران
            </Button>
          </div>
        </div>
      </Card>

      {ask === 'send' && (
        <Confirm
          title="ارسال به سهامداران"
          action="تایید و ارسال"
          busy={busy === 'send'}
          onClose={() => setAsk(null)}
          onConfirm={() =>
            act('send', () => api.post<AnnouncementDetail>(`/announcements/${id}/approve`, { text: draft, groups: selected, confirmed: checked }), 'ارسال شروع شد.').then(() => setText(null))
          }
        >
          <p>
            این پیامک ({fa(smsInfo(draft).pages)} صفحه) برای <b>{faNumber(people)} سهامدار</b> در {fa(selected.length)} گروه ارسال می‌شود.
          </p>
          <p className="whitespace-pre-wrap rounded-lg bg-slate-50 p-3 text-sm">{draft}</p>
          {summary?.sandbox ? <Alert>حالت تست روشن است؛ پیامک واقعی ارسال نمی‌شود.</Alert> : <Alert tone="red">ارسال واقعی است و قابل برگشت نیست.</Alert>}
        </Confirm>
      )}
      {ask === 'reject' && (
        <Confirm title="رد کردن اطلاعیه" action="رد شود" danger busy={busy === 'reject'} onClose={() => setAsk(null)} onConfirm={() => act('reject', () => api.post<AnnouncementDetail>(`/announcements/${id}/reject`), 'اطلاعیه از صف خارج شد.')}>
          <p>این اطلاعیه از صف خارج می‌شود و برای سهامداران ارسال نمی‌شود. بعداً می‌توانید از بخش «اطلاعیه‌های کدال» آن را به صف برگردانید.</p>
        </Confirm>
      )}
    </div>
  )
}

export function Queue() {
  const { reload: reloadSummary } = useSummary()
  const queue = useQuery<Announcement[]>('/announcements/queue', undefined, 15_000)
  const { params } = useLocation()
  const wanted = Number(params.get('id')) || null
  const current = wanted ?? queue.data?.[0]?.id ?? null
  const reloadQueue = queue.reload
  const onChanged = useCallback(() => {
    reloadQueue()
    reloadSummary()
  }, [reloadQueue, reloadSummary])

  return (
    <QueryView query={queue}>
      {(items) =>
        items.length === 0 && !wanted ? (
          <Card>
            <EmptyState icon={CheckCircle2} title="صف تایید خالی است">
              اطلاعیه‌ی تازه‌ی نمادهایی که «ارسال به سهامداران» دارند، پس از بررسی کدال اینجا می‌آید.
            </EmptyState>
          </Card>
        ) : (
          <div className="grid items-start gap-5 lg:grid-cols-[20rem_1fr]">
            <Card title={`منتظر تایید (${fa(items.length)})`} icon={ClipboardCheck}>
              <ul className="-m-2 max-h-72 space-y-1 overflow-y-auto lg:max-h-[70vh]">
                {items.map((item) => (
                  <li key={item.id}>
                    <button
                      type="button"
                      aria-current={item.id === current}
                      onClick={() => navigate(`/queue?id=${item.id}`)}
                      className={cx('w-full space-y-1.5 rounded-lg border p-2.5 text-start', item.id === current ? 'border-brand-400 bg-brand-50' : 'border-transparent hover:bg-slate-50')}
                    >
                      <span className="flex flex-wrap items-center gap-1.5">
                        <SymbolBadge symbol={item.symbol} />
                        <Badge tone={ANNOUNCEMENT_STATUS[item.status].tone}>{ANNOUNCEMENT_STATUS[item.status].label}</Badge>
                      </span>
                      <span className="line-clamp-2 text-sm leading-6 text-slate-700">{fa(item.title)}</span>
                      <span className="block text-xs text-slate-500">{fa(item.publish_datetime)}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </Card>
            {current && <Review key={current} id={current} onChanged={onChanged} />}
          </div>
        )
      }
    </QueryView>
  )
}
```

---

## FILE: codal-sms-hub/frontend/src/pages/Settings.tsx

```tsx
import { Clock, FileText, MessageSquareText, PlugZap, RotateCcw, Save, Send } from 'lucide-react'
import { useEffect, useState } from 'react'

import { SmsBubble, SmsCounter } from '../components/sms'
import { useSummary } from '../components/summary'
import { useToast } from '../components/toast'
import { Alert, Button, Card, Field, QueryView, Tabs, Toggle } from '../components/ui'
import { api, errorText, useQuery } from '../lib/api'
import { fa } from '../lib/format'
import type { Dispatch, Settings as AllSettings, SmsAccount, SmsInfo, Templates, TestResult } from '../lib/types'

interface Section {
  settings: AllSettings
  onSaved: () => void
}

/** Saves one section and reports the result. */
function useSave(onSaved: () => void) {
  const toast = useToast()
  const [busy, setBusy] = useState(false)
  const save = async (section: string, body: unknown) => {
    setBusy(true)
    try {
      await api.put(`/settings/${section}`, body)
      toast.success('تنظیمات ذخیره شد.')
      onSaved()
      return true
    } catch (error) {
      toast.error(error)
      return false
    } finally {
      setBusy(false)
    }
  }
  return { busy, save }
}

function ConnectionTest({ path, label }: { path: string; label: string }) {
  const [result, setResult] = useState<TestResult | null>(null)
  const [busy, setBusy] = useState(false)
  const run = async () => {
    setBusy(true)
    setResult(null)
    try {
      setResult(await api.post<TestResult>(path))
    } catch (error) {
      setResult({ ok: false, message: errorText(error) })
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="space-y-2">
      <Button icon={PlugZap} loading={busy} onClick={run}>
        {label}
      </Button>
      {result && <Alert tone={result.ok ? 'green' : 'red'}>{fa(result.message)}</Alert>}
    </div>
  )
}

function SecretInput({ value, hint, onChange, label }: { value: string; hint: string; onChange: (value: string) => void; label: string }) {
  return (
    <Field label={label} hint={hint ? 'ذخیره شده است؛ فقط برای تغییر، مقدار تازه را بنویسید.' : undefined}>
      <input className="field" dir="ltr" type="password" autoComplete="off" placeholder={hint} value={value} onChange={(e) => onChange(e.target.value)} />
    </Field>
  )
}

function SmsSection({ settings, onSaved }: Section) {
  const toast = useToast()
  const { busy, save } = useSave(onSaved)
  const { sms } = settings
  const [general, setGeneral] = useState({ sandbox: sms.sandbox, provider: sms.provider, digits: sms.digits, chunk_size: sms.chunk_size, chunk_delay: sms.chunk_delay })
  const [accounts, setAccounts] = useState(sms.accounts)
  const [apiKey, setApiKey] = useState('')
  const [mobile, setMobile] = useState('')
  const [sending, setSending] = useState(false)
  const account = accounts[general.provider]
  const provider = sms.providers.find((p) => p.name === general.provider)!
  const set = (change: Partial<SmsAccount>) => setAccounts((old) => ({ ...old, [general.provider]: { ...account, ...change } }))

  const submit = async () => {
    const { api_key_hint: _hint, ...fields } = account
    if (await save('sms', { ...general, ...fields, api_key: apiKey.trim() || null })) setApiKey('')
  }
  const sendTest = async () => {
    setSending(true)
    try {
      const sent = await api.post<Dispatch>('/settings/sms/test-send', { mobile, text: 'پیامک آزمایشی سامانه اطلاع رسانی کدال' })
      if (sent.status === 'failed') toast.error(sent.error ?? 'پیامک آزمایشی ارسال نشد.')
      else toast.success(sent.sandbox ? 'در حالت تست ثبت شد؛ پیامک واقعی فرستاده نشد.' : 'پیامک آزمایشی در صف ارسال قرار گرفت.')
    } catch (error) {
      toast.error(error)
    } finally {
      setSending(false)
    }
  }
  const pattern = (audience: 'vip' | 'shareholder', title: string) => (
    <div className="space-y-3 rounded-lg border border-slate-200 p-3">
      <Field label={`کد پترن ${title}`} hint="خالی = ارسال متن کامل از خط خودتان">
        <input className="field" dir="ltr" value={account[`${audience}_pattern_code`]} onChange={(e) => set({ [`${audience}_pattern_code`]: e.target.value })} />
      </Field>
      {account[`${audience}_pattern_code`] && (
        <Field label="متغیرها (هر سطر: نام = مقدار)">
          <textarea rows={4} dir="auto" className="field leading-7" value={account[`${audience}_pattern_vars`]} onChange={(e) => set({ [`${audience}_pattern_vars`]: e.target.value })} />
        </Field>
      )}
    </div>
  )

  return (
    <div className="grid items-start gap-5 xl:grid-cols-[1fr_22rem]">
      <Card title="اتصال به پنل پیامک" icon={MessageSquareText}>
        <div className="space-y-5">
          <div className="rounded-lg border border-amber-200 bg-amber-50 p-3">
            <Toggle
              checked={general.sandbox}
              onChange={(sandbox) => setGeneral({ ...general, sandbox })}
              label="حالت تست بدون مصرف شارژ"
              hint="تا وقتی روشن است هیچ پیامکی واقعاً ارسال نمی‌شود؛ همه‌چیز فقط در پیش‌نمایش و تاریخچه ثبت می‌شود."
            />
          </div>
          <Field label="پنل پیامک" hint={provider.help}>
            <select
              className="field"
              value={general.provider}
              onChange={(e) => {
                setGeneral({ ...general, provider: e.target.value })
                setApiKey('')
              }}
            >
              {sms.providers.map((p) => (
                <option key={p.name} value={p.name}>
                  {p.label}
                </option>
              ))}
            </select>
          </Field>
          <div className="grid gap-4 sm:grid-cols-2">
            {provider.needs_username && (
              <Field label="نام کاربری پنل">
                <input className="field" dir="ltr" autoComplete="off" value={account.username} onChange={(e) => set({ username: e.target.value })} />
              </Field>
            )}
            <SecretInput label={provider.key_label} hint={account.api_key_hint} value={apiKey} onChange={setApiKey} />
            <Field label="شماره خط فرستنده">
              <input className="field" dir="ltr" inputMode="numeric" value={account.sender} onChange={(e) => set({ sender: e.target.value })} />
            </Field>
            <Field label="رقم‌ها در پیامک" hint="پیامک لینک‌دار همیشه با رقم انگلیسی ارسال می‌شود.">
              <select className="field" value={general.digits} onChange={(e) => setGeneral({ ...general, digits: e.target.value as 'fa' | 'en' })}>
                <option value="fa">فارسی (۱۲۳)</option>
                <option value="en">انگلیسی (123)</option>
              </select>
            </Field>
            <Field label="تعداد گیرنده در هر درخواست">
              <input className="field" type="number" min={1} max={1000} value={general.chunk_size} onChange={(e) => setGeneral({ ...general, chunk_size: Number(e.target.value) })} />
            </Field>
            <Field label="فاصله بین درخواست‌ها (ثانیه)">
              <input className="field" type="number" min={0} max={60} step={0.5} value={general.chunk_delay} onChange={(e) => setGeneral({ ...general, chunk_delay: Number(e.target.value) })} />
            </Field>
          </div>
          <div className="space-y-3">
            <p className="text-sm font-medium text-slate-700">پترن خط خدماتی (اختیاری)</p>
            <p className="text-xs leading-6 text-slate-500">
              برای رسیدن پیامک به کسانی که پیامک تبلیغاتی را بسته‌اند. با پترن، متن را خود پنل می‌سازد و فقط مقدار متغیرها از اینجا می‌رود. {provider.pattern_help}
            </p>
            <div className="grid gap-3 sm:grid-cols-2">
              {pattern('shareholder', 'سهامداران')}
              {pattern('vip', 'مدیران')}
            </div>
          </div>
          <Button variant="primary" icon={Save} loading={busy} onClick={submit}>
            ذخیره تنظیمات پیامک
          </Button>
        </div>
      </Card>
      <Card title="آزمایش" icon={PlugZap}>
        <div className="space-y-5">
          <div className="space-y-2">
            <p className="text-xs leading-6 text-slate-500">اتصال و موجودی پنلی که ذخیره کرده‌اید خوانده می‌شود؛ پیامکی ارسال نمی‌شود.</p>
            <ConnectionTest path="/settings/sms/test-connection" label="تست اتصال و موجودی" />
          </div>
          <form
            className="space-y-2"
            onSubmit={(event) => {
              event.preventDefault()
              void sendTest()
            }}
          >
            <Field label="پیامک آزمایشی به شماره">
              <input className="field" dir="ltr" inputMode="tel" placeholder="09121234567" required value={mobile} onChange={(e) => setMobile(e.target.value)} />
            </Field>
            <Button type="submit" icon={Send} loading={sending}>
              ارسال پیامک آزمایشی
            </Button>
          </form>
        </div>
      </Card>
    </div>
  )
}

function TelegramSection({ settings, onSaved }: Section) {
  const { busy, save } = useSave(onSaved)
  const [draft, setDraft] = useState(settings.telegram)
  const [token, setToken] = useState('')
  const set = (change: Partial<typeof draft>) => setDraft((old) => ({ ...old, ...change }))
  const submit = async () => {
    const { bot_token_hint: _hint, ...fields } = draft
    if (await save('telegram', { ...fields, bot_token: token.trim() || null })) setToken('')
  }
  return (
    <Card title="اتصال به کانال تلگرام" icon={Send}>
      <div className="max-w-2xl space-y-5">
        <Toggle checked={draft.enabled} onChange={(enabled) => set({ enabled })} label="انتشار در تلگرام" hint="خطای تلگرام هیچ اثری روی ارسال پیامک‌ها ندارد." />
        <Toggle checked={draft.auto_publish} onChange={(auto_publish) => set({ auto_publish })} label="انتشار خودکار هنگام تایید" hint="با اولین «تایید و ارسال به سهامداران»، همان اطلاعیه در کانال هم منتشر می‌شود." />
        <div className="grid gap-4 sm:grid-cols-2">
          <SecretInput label="توکن ربات" hint={draft.bot_token_hint} value={token} onChange={setToken} />
          <Field label="شناسه کانال" hint="مانند ‎@mychannel‎ یا شناسه‌ی عددی که با ‎-100‎ شروع می‌شود. ربات باید ادمین کانال باشد.">
            <input className="field" dir="ltr" value={draft.chat_id} onChange={(e) => set({ chat_id: e.target.value })} />
          </Field>
        </div>
        <Alert tone="blue">سرور داخل ایران معمولاً به تلگرام دسترسی ندارد. در این حالت یکی از دو فیلد زیر لازم است.</Alert>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="نشانی واسط تلگرام (اختیاری)" hint="نشانی سرور واسط خودتان به‌جای api.telegram.org">
            <input className="field" dir="ltr" value={draft.api_base} onChange={(e) => set({ api_base: e.target.value })} />
          </Field>
          <Field label="پروکسی (اختیاری)" hint="مانند ‎http://user:pass@host:port‎ یا ‎socks5://host:port‎">
            <input className="field" dir="ltr" value={draft.proxy} onChange={(e) => set({ proxy: e.target.value })} />
          </Field>
        </div>
        <Button variant="primary" icon={Save} loading={busy} onClick={submit}>
          ذخیره تنظیمات تلگرام
        </Button>
        <ConnectionTest path="/settings/telegram/test" label="تست اتصال تلگرام" />
      </div>
    </Card>
  )
}

const TEMPLATE_TABS: { value: keyof Templates; label: string }[] = [
  { value: 'shareholder', label: 'سهامداران - ساده و خوانا' },
  { value: 'vip', label: 'مدیران و افراد خاص' },
  { value: 'telegram', label: 'کانال تلگرام' },
]

function TemplateSection({ settings, onSaved }: Section) {
  const { busy, save } = useSave(onSaved)
  const [draft, setDraft] = useState(settings.templates)
  const [tab, setTab] = useState<keyof Templates>('shareholder')
  const [preview, setPreview] = useState<(SmsInfo & { text: string; error: string }) | null>(null)
  const template = draft[tab]

  useEffect(() => {
    let alive = true
    const timer = window.setTimeout(async () => {
      try {
        const result = await api.post<SmsInfo & { text: string; error: string }>('/settings/template-preview', { template, audience: tab })
        if (alive) setPreview(result)
      } catch {
        // Saving validates the template again.
      }
    }, 350)
    return () => {
      alive = false
      window.clearTimeout(timer)
    }
  }, [template, tab])

  return (
    <Card title="قالب پیام‌ها" icon={FileText}>
      <div className="space-y-4">
        <Tabs value={tab} onChange={setTab} items={TEMPLATE_TABS} />
        <div className="grid items-start gap-5 xl:grid-cols-2">
          <div className="space-y-3">
            <textarea rows={11} dir="auto" aria-label="متن قالب" className="field leading-7" value={template} onChange={(e) => setDraft({ ...draft, [tab]: e.target.value })} />
            <p className="text-xs leading-6 text-slate-500">برای افزودن متغیر به انتهای قالب روی آن بزنید. سطری که همه‌ی متغیرهایش خالی باشد، خودکار حذف می‌شود.</p>
            <div className="flex flex-wrap gap-1.5">
              {Object.entries(settings.placeholders).map(([name, description]) => (
                <button key={name} type="button" title={description} onClick={() => setDraft({ ...draft, [tab]: `${template}{${name}}` })} className="rounded-md bg-slate-100 px-2 py-1 text-xs text-slate-700 hover:bg-brand-50 hover:text-brand-700">
                  {`{${name}}`}
                </button>
              ))}
            </div>
            <div className="flex flex-wrap gap-2">
              <Button variant="primary" icon={Save} loading={busy} onClick={() => save('templates', draft)}>
                ذخیره قالب‌ها
              </Button>
              <Button variant="ghost" icon={RotateCcw} onClick={() => setDraft({ ...draft, [tab]: settings.default_templates[tab] })}>
                بازگشت به قالب پیش‌فرض
              </Button>
            </div>
          </div>
          <div className="space-y-2">
            {preview?.error ? (
              <Alert tone="red">{preview.error}</Alert>
            ) : (
              preview && (
                <>
                  <SmsBubble telegram={tab === 'telegram'} sender={<span className="text-slate-500">نمونه با آخرین اطلاعیه</span>} text={preview.text} />
                  {tab !== 'telegram' && <SmsCounter text={preview.text} />}
                </>
              )
            )}
          </div>
        </div>
        <Alert tone="blue">قالب تازه روی اطلاعیه‌های بعدی اعمال می‌شود. برای پیش‌نویس‌های فعلی، در صف تایید «بازسازی از قالب» را بزنید.</Alert>
      </div>
    </Card>
  )
}

function GeneralSection({ settings, onSaved }: Section) {
  const scheduler = useSave(onSaved)
  const general = useSave(onSaved)
  const [auto, setAuto] = useState(settings.scheduler)
  const [values, setValues] = useState(settings.general)
  return (
    <div className="grid items-start gap-5 lg:grid-cols-2">
      <Card title="بررسی خودکار کدال" icon={Clock}>
        <div className="space-y-5">
          <Toggle checked={auto.enabled} onChange={(enabled) => setAuto({ ...auto, enabled })} label="بررسی خودکار" hint="خاموش = فقط با دکمه‌ی «بررسی آنلاین کدال»." />
          <Field label="فاصله بررسی (دقیقه)" hint="حداقل ۵ دقیقه، تا کدال سرور شما را محدود نکند.">
            <input className="field" type="number" min={5} max={1440} disabled={!auto.enabled} value={auto.interval_minutes} onChange={(e) => setAuto({ ...auto, interval_minutes: Number(e.target.value) })} />
          </Field>
          <Button variant="primary" icon={Save} loading={scheduler.busy} onClick={() => scheduler.save('scheduler', auto)}>
            ذخیره
          </Button>
          <ConnectionTest path="/codal/test" label="تست اتصال به کدال" />
        </div>
      </Card>
      <Card title="رفتار سامانه">
        <div className="space-y-4">
          <Field label="تعداد گروه‌های سهامداران" hint="برای ورودهای بعدی فایل اکسل؛ تقسیم دوباره‌ی فهرست فعلی در بخش مخاطبین است.">
            <input className="field" type="number" min={1} max={200} value={values.batch_count} onChange={(e) => setValues({ ...values, batch_count: Number(e.target.value) })} />
          </Field>
          <Field label="حداکثر سن اطلاعیه برای پیامک خودکار مدیران (ساعت)" hint="تا با بررسی یک بازه‌ی قدیمی، مدیران خبر کهنه نگیرند. صفر = بدون محدودیت.">
            <input className="field" type="number" min={0} value={values.vip_max_age_hours} onChange={(e) => setValues({ ...values, vip_max_age_hours: Number(e.target.value) })} />
          </Field>
          <Field label="بازه‌ی پیش‌فرض بررسی (روز)" hint="وقتی در داشبورد تاریخی انتخاب نشده باشد.">
            <input className="field" type="number" min={1} max={90} value={values.lookback_days} onChange={(e) => setValues({ ...values, lookback_days: Number(e.target.value) })} />
          </Field>
          <Button variant="primary" icon={Save} loading={general.busy} onClick={() => general.save('general', values)}>
            ذخیره
          </Button>
        </div>
      </Card>
    </div>
  )
}

export function Settings() {
  const { reload: reloadSummary } = useSummary()
  const query = useQuery<AllSettings>('/settings')
  const [tab, setTab] = useState<'sms' | 'telegram' | 'templates' | 'general'>('sms')
  const reload = query.reload
  const onSaved = () => {
    reload()
    reloadSummary()
  }

  return (
    <>
      <Tabs
        value={tab}
        onChange={setTab}
        items={[
          { value: 'sms', label: 'پنل پیامک', icon: MessageSquareText },
          { value: 'telegram', label: 'تلگرام', icon: Send },
          { value: 'templates', label: 'قالب پیام‌ها', icon: FileText },
          { value: 'general', label: 'بررسی خودکار و رفتار', icon: Clock },
        ]}
      />
      <QueryView query={query}>
        {(settings) => {
          const props = { settings, onSaved }
          // The key remounts a form with the server's values after each save.
          const key = JSON.stringify(settings)
          if (tab === 'sms') return <SmsSection key={key} {...props} />
          if (tab === 'telegram') return <TelegramSection key={key} {...props} />
          if (tab === 'templates') return <TemplateSection key={key} {...props} />
          return <GeneralSection key={key} {...props} />
        }}
      </QueryView>
    </>
  )
}
```

---

## FILE: codal-sms-hub/frontend/src/pages/Symbols.tsx

```tsx
import { Pencil, Plus, Tags, Trash2 } from 'lucide-react'
import { useState } from 'react'

import { useSummary } from '../components/summary'
import { useToast } from '../components/toast'
import { Badge, Button, Card, Confirm, EmptyState, Field, IconButton, Modal, QueryView, SymbolBadge, Toggle } from '../components/ui'
import { api, useQuery } from '../lib/api'
import { fa } from '../lib/format'
import type { SymbolItem } from '../lib/types'

type Draft = Pick<SymbolItem, 'symbol' | 'company_name' | 'is_active' | 'send_to_vip' | 'send_to_shareholders'>
const NEW: Draft = { symbol: '', company_name: '', is_active: true, send_to_vip: true, send_to_shareholders: false }

function SymbolForm({ item, onClose, onSaved }: { item?: SymbolItem; onClose: () => void; onSaved: () => void }) {
  const toast = useToast()
  const [draft, setDraft] = useState<Draft>(item ?? NEW)
  const [busy, setBusy] = useState(false)
  const set = (change: Partial<Draft>) => setDraft((old) => ({ ...old, ...change }))
  const save = async () => {
    setBusy(true)
    try {
      await (item ? api.put(`/symbols/${item.id}`, draft) : api.post('/symbols', draft))
      toast.success(item ? 'تغییرات ذخیره شد.' : `نماد «${draft.symbol}» اضافه شد.`)
      onSaved()
      onClose()
    } catch (error) {
      toast.error(error)
      setBusy(false)
    }
  }
  return (
    <Modal
      title={item ? `ویرایش نماد «${item.symbol}»` : 'افزودن نماد'}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>انصراف</Button>
          <Button variant="primary" loading={busy} disabled={!draft.symbol.trim()} onClick={save}>
            ذخیره
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        <Field label="نماد بورسی" hint="دقیقاً همان‌طور که در کدال نوشته می‌شود؛ مانند وثخوز یا فولاد.">
          <input className="field" autoFocus value={draft.symbol} onChange={(e) => set({ symbol: e.target.value })} />
        </Field>
        <Field label="نام شرکت (اختیاری)" hint="اگر خالی بماند، پس از اولین بررسی از کدال پر می‌شود.">
          <input className="field" value={draft.company_name} onChange={(e) => set({ company_name: e.target.value })} />
        </Field>
        <Toggle checked={draft.is_active} onChange={(is_active) => set({ is_active })} label="فعال" hint="نماد غیرفعال هنگام بررسی «همه نمادها» کنار گذاشته می‌شود." />
        <Toggle checked={draft.send_to_vip} onChange={(send_to_vip) => set({ send_to_vip })} label="پیامک فوری به مدیران" hint="بدون نیاز به تایید، بلافاصله پس از دیده شدن در کدال." />
        <Toggle checked={draft.send_to_shareholders} onChange={(send_to_shareholders) => set({ send_to_shareholders })} label="ارسال به سهامداران" hint="همه‌ی اطلاعیه‌ها اول به صف تایید می‌روند." />
      </div>
    </Modal>
  )
}

export function Symbols() {
  const toast = useToast()
  const { reload: reloadSummary } = useSummary()
  const list = useQuery<SymbolItem[]>('/symbols')
  const [form, setForm] = useState<{ item?: SymbolItem } | null>(null)
  const [removing, setRemoving] = useState<SymbolItem | null>(null)
  const [busy, setBusy] = useState(false)
  const changed = () => {
    list.reload()
    reloadSummary()
  }
  const update = async (item: SymbolItem, change: Partial<Draft>) => {
    try {
      await api.put(`/symbols/${item.id}`, { ...item, ...change })
      changed()
    } catch (error) {
      toast.error(error)
    }
  }
  const remove = async () => {
    if (!removing) return
    setBusy(true)
    try {
      await api.delete(`/symbols/${removing.id}`)
      toast.success('نماد حذف شد.')
      setRemoving(null)
      changed()
    } catch (error) {
      toast.error(error)
    } finally {
      setBusy(false)
    }
  }

  return (
    <Card
      title="نمادهای زیر نظر"
      icon={Tags}
      actions={
        <Button variant="primary" size="sm" icon={Plus} onClick={() => setForm({})}>
          افزودن نماد
        </Button>
      }
    >
      <QueryView query={list}>
        {(symbols) =>
          symbols.length === 0 ? (
            <EmptyState icon={Tags} title="هنوز نمادی اضافه نشده است" />
          ) : (
            <div className="-mx-4 -my-4 overflow-x-auto">
              <table className="w-full">
                <thead className="border-b border-slate-200 bg-slate-50">
                  <tr>
                    {['نماد', 'فعال', 'پیامک به مدیران', 'ارسال به سهامداران', 'آخرین بررسی', ''].map((title) => (
                      <th key={title} className="th">
                        {title}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {symbols.map((item) => (
                    <tr key={item.id}>
                      <td className="td">
                        <SymbolBadge symbol={item.symbol} />
                        <span className="mt-1 block text-xs text-slate-500">{item.company_name}</span>
                      </td>
                      <td className="td">
                        <Toggle checked={item.is_active} onChange={(is_active) => update(item, { is_active })} name={`فعال بودن ${item.symbol}`} />
                      </td>
                      <td className="td">
                        <Toggle checked={item.send_to_vip} onChange={(send_to_vip) => update(item, { send_to_vip })} name={`پیامک به مدیران برای ${item.symbol}`} />
                      </td>
                      <td className="td">
                        <Toggle checked={item.send_to_shareholders} onChange={(send_to_shareholders) => update(item, { send_to_shareholders })} name={`ارسال به سهامداران برای ${item.symbol}`} />
                      </td>
                      <td className="td text-xs">
                        {item.last_synced_at ? fa(item.last_synced_at) : 'هنوز بررسی نشده'}
                        {item.last_error && (
                          <span className="mt-1 block max-w-xs">
                            <Badge tone="red">خطا</Badge> <span className="text-red-700">{fa(item.last_error)}</span>
                          </span>
                        )}
                      </td>
                      <td className="td whitespace-nowrap text-end">
                        <IconButton icon={Pencil} label={`ویرایش ${item.symbol}`} onClick={() => setForm({ item })} />
                        <IconButton icon={Trash2} label={`حذف ${item.symbol}`} danger onClick={() => setRemoving(item)} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        }
      </QueryView>
      {form && <SymbolForm item={form.item} onClose={() => setForm(null)} onSaved={changed} />}
      {removing && (
        <Confirm title="حذف نماد" action="حذف شود" danger busy={busy} onClose={() => setRemoving(null)} onConfirm={remove}>
          <p>
            نماد «{removing.symbol}» دیگر بررسی نمی‌شود. اطلاعیه‌ها و تاریخچه‌ی پیامک‌های آن باقی می‌ماند. اگر فقط می‌خواهید موقتاً بررسی نشود، آن را غیرفعال کنید.
          </p>
        </Confirm>
      )}
    </Card>
  )
}
```

---

## FILE: codal-sms-hub/frontend/src/vite-env.d.ts

```typescript
/// <reference types="vite/client" />
```

---

## FILE: codal-sms-hub/frontend/tailwind.config.js

```javascript
/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      fontFamily: {
        sans: ['"Vazirmatn Variable"', 'Vazirmatn', 'Tahoma', '"Segoe UI"', 'system-ui', 'sans-serif'],
      },
      colors: {
        brand: {
          50: '#eef6fb',
          100: '#d6e9f5',
          200: '#aed3ea',
          300: '#7ab6da',
          400: '#4393c3',
          500: '#2475a8',
          600: '#185d8c',
          700: '#144b71',
          800: '#0f3d5e',
          900: '#0b2c45',
        },
      },
    },
  },
  plugins: [],
}
```

---

## FILE: codal-sms-hub/frontend/tsconfig.json

```json
{
  "compilerOptions": {
    "target": "ES2020",
    "lib": ["ES2021", "DOM", "DOM.Iterable"],
    "module": "ESNext",
    "moduleResolution": "bundler",
    "jsx": "react-jsx",
    "strict": true,
    "noUnusedLocals": true,
    "noUnusedParameters": true,
    "noFallthroughCasesInSwitch": true,
    "isolatedModules": true,
    "skipLibCheck": true,
    "noEmit": true,
    "types": ["vite/client"]
  },
  "include": ["src"]
}
```

---

## FILE: codal-sms-hub/frontend/vite.config.ts

```typescript
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react()],
  build: { outDir: 'dist', chunkSizeWarningLimit: 900 },
  // `npm run dev` talks to a backend running on port 8000.
  server: { port: 5173, proxy: { '/api': 'http://127.0.0.1:8000' } },
})
```