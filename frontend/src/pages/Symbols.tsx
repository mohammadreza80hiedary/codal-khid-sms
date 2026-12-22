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
