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
