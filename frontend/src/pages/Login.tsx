import { AlertTriangle, Eye, EyeOff, LogIn } from 'lucide-react'
import { useState, type FormEvent } from 'react'

import { Alert, Button, Field } from '../components/ui'
import { api, errorText, token } from '../lib/api'

export function Login({ onLogin }: { onLogin: () => void }) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [visible, setVisible] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      const { access_token } = await api.post<{ access_token: string }>('/auth/login', { username, password })
      token.set(access_token)
      onLogin()
    } catch (failure) {
      setError(errorText(failure))
      setBusy(false)
    }
  }

  return (
    <main className="flex min-h-screen items-center justify-center bg-brand-900 p-4">
      <form onSubmit={submit} className="w-full max-w-sm space-y-4 rounded-2xl bg-white p-6 shadow-xl">
        <div className="flex flex-col items-center gap-2 pb-2 text-center">
          <img src="/favicon.svg" alt="" className="h-14 w-14 rounded-xl" />
          <h1 className="text-lg font-bold text-slate-800">سامانه اطلاع‌رسانی کدال</h1>
          <p className="text-xs text-slate-500">شرکت سرمایه‌گذاری توسعه خوزستان</p>
        </div>
        <Field label="نام کاربری">
          <input className="field" dir="ltr" autoComplete="username" autoFocus required value={username} onChange={(e) => setUsername(e.target.value)} />
        </Field>
        <Field label="رمز عبور">
          <span className="relative block">
            <input className="field pr-10" dir="ltr" type={visible ? 'text' : 'password'} autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
            <button type="button" aria-label={visible ? 'پنهان کردن رمز' : 'نمایش رمز'} onClick={() => setVisible(!visible)} className="absolute right-2 top-1/2 -translate-y-1/2 rounded p-1 text-slate-400 hover:text-slate-700">
              {visible ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
            </button>
          </span>
        </Field>
        {error && (
          <Alert tone="red" icon={AlertTriangle}>
            {error}
          </Alert>
        )}
        <Button type="submit" variant="primary" icon={LogIn} loading={busy} className="w-full">
          ورود به پنل مدیریت
        </Button>
      </form>
    </main>
  )
}
