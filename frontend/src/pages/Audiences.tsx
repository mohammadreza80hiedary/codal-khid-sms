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
