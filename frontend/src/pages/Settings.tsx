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
  const provider = sms.providers.find((p) => p.name === general.provider) ?? sms.providers[0]
  const account = accounts[provider.name] ?? {
    username: '',
    api_key_hint: '',
    sender: '',
    vip_pattern_code: '',
    vip_pattern_vars: '',
    shareholder_pattern_code: '',
    shareholder_pattern_vars: '',
  }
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
