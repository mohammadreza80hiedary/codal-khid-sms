const PERSIAN = '۰۱۲۳۴۵۶۷۸۹'

/** Persian digits, everything else untouched. */
export function fa(value: string | number | null | undefined): string {
  return String(value ?? '').replace(/\d/g, (digit) => PERSIAN[Number(digit)])
}

const grouped = new Intl.NumberFormat('fa-IR')
export const faNumber = (value: number) => grouped.format(value)

export function enDigits(value: string): string {
  return value.replace(/[۰-۹]/g, (d) => String(PERSIAN.indexOf(d))).replace(/[٠-٩]/g, (d) => String('٠١٢٣٤٥٦٧٨٩'.indexOf(d)))
}

/** Same rule as the backend: 70 characters in one page, 67 per page once the text is split. */
export function smsInfo(text: string) {
  const chars = text.length // UTF-16 units, exactly what an SMS counts
  if (chars === 0) return { chars, pages: 0, remaining: 70 }
  if (chars <= 70) return { chars, pages: 1, remaining: 70 - chars }
  const pages = Math.ceil(chars / 67)
  return { chars, pages, remaining: pages * 67 - chars }
}

export type Tone = 'slate' | 'amber' | 'green' | 'red' | 'blue' | 'violet'

export const ANNOUNCEMENT_STATUS: Record<string, { label: string; tone: Tone }> = {
  pending_approval: { label: 'در انتظار تایید', tone: 'blue' },
  needs_review: { label: 'نیاز به بررسی دستی', tone: 'amber' },
  sending: { label: 'در حال ارسال', tone: 'violet' },
  partially_sent: { label: 'ارسال به بخشی از گروه‌ها', tone: 'violet' },
  sent: { label: 'ارسال‌شده به سهامداران', tone: 'green' },
  rejected: { label: 'رد شده', tone: 'red' },
  archived: { label: 'فقط برای مدیران', tone: 'slate' },
}

export const DISPATCH_STATUS: Record<string, { label: string; tone: Tone }> = {
  queued: { label: 'در صف ارسال', tone: 'blue' },
  running: { label: 'در حال ارسال', tone: 'violet' },
  done: { label: 'ارسال شد', tone: 'green' },
  partial: { label: 'ارسال ناقص', tone: 'amber' },
  failed: { label: 'ناموفق', tone: 'red' },
  cancelled: { label: 'متوقف شد', tone: 'slate' },
}

export const LOG_STATUS: Record<string, { label: string; tone: Tone }> = {
  queued: { label: 'در صف', tone: 'blue' },
  sending: { label: 'در حال ارسال', tone: 'violet' },
  sent: { label: 'تحویل به سامانه', tone: 'green' },
  delivered: { label: 'رسیده به گوشی', tone: 'green' },
  failed: { label: 'ناموفق', tone: 'red' },
  blacklist: { label: 'لیست سیاه مخابرات', tone: 'red' },
  unknown: { label: 'نامشخص', tone: 'amber' },
  cancelled: { label: 'لغو شد', tone: 'slate' },
}

export const CHANNELS: Record<string, string> = {
  vip: 'پیامک VIP',
  shareholder: 'پیامک سهامداران',
  telegram: 'کانال تلگرام',
  test: 'ارسال آزمایشی',
}

export const VIP_STATUS: Record<string, string> = {
  pending: 'در نوبت ارسال',
  created: 'خودکار ارسال شد',
  off: 'ارسال به مدیران برای این نماد خاموش است',
  too_old: 'اطلاعیه قدیمی بود؛ خودکار ارسال نشد',
  no_recipient: 'گیرنده‌ی فعالی نداشت',
}

export const CATEGORIES: Record<string, string> = {
  assembly: 'مجمع عمومی',
  dps: 'سود تقسیمی (DPS)',
  capital: 'افزایش سرمایه',
  financial: 'صورت‌های مالی و گزارش ماهانه',
  disclosure: 'شفاف‌سازی، قرارداد و تغییر هیئت‌مدیره',
  other: 'سایر اطلاعیه‌ها',
}
