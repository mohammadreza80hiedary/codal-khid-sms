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
