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
