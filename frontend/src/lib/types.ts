export interface Page<T> {
  items: T[]
  total: number
  page: number
  size: number
}

export interface SymbolItem {
  id: number
  symbol: string
  company_name: string
  is_active: boolean
  send_to_shareholders: boolean
  send_to_vip: boolean
  last_synced_at: string | null
  last_error: string | null
}

export interface SmsInfo {
  chars: number
  pages: number
  per_page: number
  remaining: number
}

export interface Announcement {
  id: number
  tracing_no: number
  symbol: string
  company_name: string
  title: string
  letter_code: string
  category: string
  category_label: string
  publish_datetime: string
  status: string
  issues: string[]
  key_fact: string
  subsidiary: string
  is_correction: boolean
  vip_status: string
  telegram_status: string
  telegram_error: string | null
  codal_url: string
  pdf_url: string
  excel_url: string
  attachment_url: string
  created_at: string
}

export interface Dispatch {
  id: number
  announcement_id: number | null
  title: string
  symbol: string
  channel: string
  batch_no: number | null
  text: string
  pages: number
  uses_pattern: boolean
  sandbox: boolean
  provider_label: string
  supports_delivery: boolean
  is_auto: boolean
  total: number
  sent: number
  failed: number
  status: string
  error: string | null
  created_at: string
  finished_at: string | null
}

export interface Extracted {
  event?: string
  event_date?: string
  event_end_date?: string
  event_time_location?: string
  amount_or_percent?: string
  amount_label?: string
  key_fact?: string
  period_end?: string
  evidence?: Record<string, string>
  [key: string]: unknown
}

export interface AnnouncementDetail extends Announcement {
  extracted: Extracted
  content_status: string
  content_source: string
  content_text: string
  vip_text: string
  shareholder_text: string
  vip_sms: SmsInfo
  shareholder_sms: SmsInfo
  telegram_text: string
  groups: { batch_no: number; status: string | null }[]
  dispatches: Dispatch[]
}

export interface ReadyItem extends Announcement {
  text: string
  pages: number
}

export interface Feed {
  sent: Dispatch[]
  ready: ReadyItem[]
  refreshed_at: string
}

export interface MessageLog {
  id: number
  dispatch_id: number
  symbol: string
  channel: string
  batch_no: number | null
  recipient_name: string
  recipient: string
  text: string
  status: string
  sandbox: boolean
  provider_message_id: string | null
  error: string | null
  created_at: string
  sent_at: string | null
}

export interface SyncRun {
  id: number
  is_auto: boolean
  from_date: string
  to_date: string
  status: string
  total_symbols: number
  done_symbols: number
  current_symbol: string
  found: number
  new: number
  vip_skipped_old: number
  errors: string[]
  started_at: string
  finished_at: string | null
}

export interface Summary {
  active_symbols: number
  pending: number
  needs_review: number
  vip_sent_today: number
  shareholder_sent_today: number
  shareholder_sent_total: number
  shareholders: number
  vips: number
  last_sync_at: string | null
  last_run: SyncRun | null
  sandbox: boolean
  auto_sync: boolean
  auto_sync_minutes: number
  next_sync_at: string | null
  today: string
}

export interface Shareholder {
  id: number
  full_name: string
  mobile: string
  batch_no: number
  is_active: boolean
}

export interface Groups {
  batch_count: number
  total: number
  active: number
  groups: { batch_no: number; total: number; active: number }[]
}

export interface ImportReport {
  total: number
  inserted: number
  updated: number
  duplicates: number
  invalid: number
  invalid_rows: { row: number; name: string; value: string; reason: string }[]
}

export interface Vip {
  id: number
  full_name: string
  role: string
  mobile: string
  is_active: boolean
  all_symbols: boolean
  symbol_ids: number[]
}

export interface SmsAccount {
  username: string
  api_key_hint: string
  sender: string
  vip_pattern_code: string
  vip_pattern_vars: string
  shareholder_pattern_code: string
  shareholder_pattern_vars: string
}

export interface SmsProviderInfo {
  name: string
  label: string
  key_label: string
  needs_username: boolean
  help: string
  pattern_help: string
}

export interface SmsSettings {
  sandbox: boolean
  provider: string
  accounts: Record<string, SmsAccount>
  providers: SmsProviderInfo[]
  digits: 'fa' | 'en'
  chunk_size: number
  chunk_delay: number
}

export interface TelegramSettings {
  enabled: boolean
  bot_token_hint: string
  chat_id: string
  auto_publish: boolean
  api_base: string
  proxy: string
}

export interface Templates {
  vip: string
  shareholder: string
  telegram: string
}

export interface Settings {
  sms: SmsSettings
  telegram: TelegramSettings
  scheduler: { enabled: boolean; interval_minutes: number }
  templates: Templates
  general: { batch_count: number; vip_max_age_hours: number; lookback_days: number }
  placeholders: Record<string, string>
  default_templates: Templates
}

export interface TestResult {
  ok: boolean
  message: string
}
