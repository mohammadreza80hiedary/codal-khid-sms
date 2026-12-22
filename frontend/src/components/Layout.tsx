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
