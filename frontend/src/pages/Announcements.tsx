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
