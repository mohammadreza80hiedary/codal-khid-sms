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
