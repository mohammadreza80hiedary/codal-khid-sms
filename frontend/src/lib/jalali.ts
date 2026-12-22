/** Jalali calendar arithmetic for the date picker (33-year cycle, valid for the years in use). */

export const MONTHS = ['فروردین', 'اردیبهشت', 'خرداد', 'تیر', 'مرداد', 'شهریور', 'مهر', 'آبان', 'آذر', 'دی', 'بهمن', 'اسفند']
export const WEEKDAYS = ['ش', 'ی', 'د', 'س', 'چ', 'پ', 'ج']

const div = (a: number, b: number) => Math.floor(a / b)

/** Days since a fixed origin. */
function dayNumber(year: number, month: number, day: number): number {
  const y = year + 1595
  return -355668 + 365 * y + div(y, 33) * 8 + div((y % 33) + 3, 4) + day + (month < 7 ? (month - 1) * 31 : (month - 7) * 30 + 186)
}

export function monthLength(year: number, month: number): number {
  if (month <= 6) return 31
  if (month <= 11) return 30
  return dayNumber(year + 1, 1, 1) - dayNumber(year, 12, 1)
}

/** 0 = شنبه ... 6 = جمعه */
export function firstWeekday(year: number, month: number): number {
  // 1405/01/01 (2026-03-21) was a Saturday.
  return (((dayNumber(year, month, 1) - dayNumber(1405, 1, 1)) % 7) + 7) % 7
}

export function toText(year: number, month: number, day: number): string {
  return `${year}/${String(month).padStart(2, '0')}/${String(day).padStart(2, '0')}`
}

export function parse(text: string): { year: number; month: number; day: number } | null {
  const match = /^(\d{4})\/(\d{1,2})\/(\d{1,2})$/.exec(text)
  if (!match) return null
  const [year, month, day] = match.slice(1).map(Number)
  if (month < 1 || month > 12 || day < 1 || day > monthLength(year, month)) return null
  return { year, month, day }
}

export function today(): string {
  const parts = new Intl.DateTimeFormat('en-US-u-ca-persian-nu-latn', {
    timeZone: 'Asia/Tehran',
    year: 'numeric',
    month: 'numeric',
    day: 'numeric',
  }).formatToParts(new Date())
  const part = (type: string) => Number(parts.find((p) => p.type === type)?.value.replace(/\D/g, ''))
  return toText(part('year'), part('month'), part('day'))
}
