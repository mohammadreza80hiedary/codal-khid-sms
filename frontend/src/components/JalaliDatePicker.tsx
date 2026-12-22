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
