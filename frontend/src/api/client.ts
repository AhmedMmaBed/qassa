/** API client: session cookie + CSRF, X-Tenant on tenant-scoped calls, Idempotency-Key on every POST. */
import { forget, remember } from '../support/errorLog'

export class ApiError extends Error {
  status: number
  code: string
  details: Record<string, unknown>
  constructor(status: number, code: string, message = '', details: Record<string, unknown> = {}) {
    super(message || code)
    this.status = status
    this.code = code
    this.details = details
  }
}

/** The error of a request that failed, also kept for the help button (its code and address only). */
function failed(method: string, path: string, status: number, e: { code?: string; message?: string; details?: Record<string, unknown> } = {}) {
  const code = e.code ?? 'unknown'
  remember(method, path, status, code)
  return new ApiError(status, code, e.message ?? '', e.details ?? {})
}

let tenantId: number | null = null
export const setTenant = (id: number | null) => { if (id !== tenantId) forget(); tenantId = id }
export const getTenant = () => tenantId

/** The register (drawer) this device works at, sent with every request. Set by useRegister(). */
let registerId: number | null = null
export const setRegister = (id: number | null) => { registerId = id }
export const getRegister = () => registerId

function cookie(name: string) {
  return document.cookie.split('; ').find((c) => c.startsWith(name + '='))?.split('=')[1]
}

async function ensureCsrf() {
  if (!cookie('csrftoken')) await fetch('/api/v1/auth/csrf', { credentials: 'include' })
  return cookie('csrftoken') ?? ''
}

export async function api<T>(path: string, opts: { method?: string; body?: unknown; idempotencyKey?: string; headers?: Record<string, string> } = {}): Promise<T> {
  const method = opts.method ?? 'GET'
  const headers: Record<string, string> = { Accept: 'application/json', ...opts.headers }
  if (registerId) headers['X-Register'] = String(registerId)
  if (tenantId) headers['X-Tenant'] = String(tenantId)
  if (method !== 'GET') {
    headers['Content-Type'] = 'application/json'
    headers['X-CSRFToken'] = await ensureCsrf()
    if (method === 'POST') headers['Idempotency-Key'] = opts.idempotencyKey ?? crypto.randomUUID()
  }
  let res: Response
  try {
    res = await fetch('/api/v1' + path, { method, headers, credentials: 'include', body: opts.body ? JSON.stringify(opts.body) : undefined })
  } catch {
    window.dispatchEvent(new CustomEvent('qassa:network', { detail: false }))   // the till switches to offline (D-013)
    throw failed(method, path, 0, { code: 'network' })
  }
  if (res.status === 204) { window.dispatchEvent(new CustomEvent('qassa:network', { detail: true })); return undefined as T }
  const data = await res.json().catch(() => ({}))
  // A bare 502/503/504 from the proxy means the server is unreachable (the till goes offline). The same status with
  // the app's own error body (e.g. the WhatsApp gateway is down) means the server answered: stay online.
  window.dispatchEvent(new CustomEvent('qassa:network', { detail: !([502, 503, 504].includes(res.status) && !data?.error?.code) }))
  if (!res.ok) throw failed(method, path, res.status, data?.error)
  return data as T
}

/** Open a private file (e.g. a KYC document) in a new tab; the request carries the session and tenant like api(). */
export async function openFile(path: string) {
  const w = window.open('', '_blank')
  const headers: Record<string, string> = {}
  if (tenantId) headers['X-Tenant'] = String(tenantId)
  const res = await fetch('/api/v1' + path, { credentials: 'include', headers })
  if (!res.ok) { w?.close(); throw failed('GET', path, res.status) }
  const url = URL.createObjectURL(await res.blob())
  if (w) w.location.href = url; else window.open(url, '_blank')
}

/** A private file, to be shown inside the page. */
export async function file(path: string): Promise<Blob> {
  const res = await fetch('/api/v1' + path, { credentials: 'include', headers: tenantId ? { 'X-Tenant': String(tenantId) } : {} })
  if (!res.ok) throw failed('GET', path, res.status, (await res.json().catch(() => ({})))?.error)
  return res.blob()
}

/** Save a file the server makes, with the session and tenant like api(). */
export async function download(path: string, name: string) {
  const headers: Record<string, string> = {}
  if (tenantId) headers['X-Tenant'] = String(tenantId)
  const res = await fetch('/api/v1' + path, { credentials: 'include', headers })
  if (!res.ok) throw failed('GET', path, res.status, (await res.json().catch(() => ({})))?.error)
  const a = document.createElement('a')
  a.href = URL.createObjectURL(await res.blob()); a.download = name; a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 60_000)
}

/** Multipart upload (spreadsheet import); same tenant, CSRF and error handling as api(). */
export async function upload<T>(path: string, form: FormData): Promise<T> {
  const headers: Record<string, string> = { Accept: 'application/json', 'X-CSRFToken': await ensureCsrf(), 'Idempotency-Key': crypto.randomUUID() }
  if (tenantId) headers['X-Tenant'] = String(tenantId)
  const res = await fetch('/api/v1' + path, { method: 'POST', headers, credentials: 'include', body: form })
  const data = await res.json().catch(() => ({}))
  if (!res.ok) throw failed('POST', path, res.status, data?.error)
  return data as T
}

export type BizType = 'kids' | 'men' | 'women' | 'retail'
export type Membership = { tenant_id: number; tenant_name: string; tenant_status: string; training?: boolean; in_review?: boolean; self_opened?: boolean; trial_ends?: string | null; tenant_business_type: BizType; features?: string[]; role: string; role_name: { ar: string; en: string }; permissions: string[]; all_branches: boolean; branch_ids: number[]; support?: boolean; expires_at?: string }
export type Me = { id: number; email: string; full_name: string; language: 'ar' | 'en'; is_platform_staff: boolean; is_platform_accountant?: boolean; mfa_required: boolean; memberships: Membership[] }
export type LoginResult = Me | { mfa: 'setup' | 'verify'; methods: ('totp' | 'whatsapp')[]; phone: string }
export type Branch = { id: number; legal_entity: number; name_ar: string; name_en: string; code: string; business_type: BizType; timezone: string; address: string; phone: string; latitude: string | null; longitude: string | null; opens_at: string; closes_at: string; online_booking: boolean; is_active: boolean }
export type LegalEntity = { id: number; name_ar: string; name_en: string; commercial_registration: string; legal_form: string; base_currency: string; fiscal_year_start_month: number }
export type Account = { id: number; code: string; name_ar: string; name_en: string; type: string; is_postable: boolean; is_control: boolean; is_active: boolean }
export type TBRow = { account_id: number; code: string; name_ar: string; name_en: string; type: string; opening: string; debit: string; credit: string; closing: string; normal_side: string }

export type Category = { id: number; name_ar: string; name_en: string; business_type: 'kids' | 'men' | 'women'; sort: number }
export type Service = { id: number; category: number; business_type: string; name_ar: string; name_en: string; duration_minutes: number; home_visit: boolean; open_price?: boolean; art?: string; is_active: boolean; current_price: string | null; upsell: number | null; rebook_days: number; image_url?: string }
export type Price = { id: number; branch: number | null; price: string; valid_from: string; valid_to: string | null }
export type Staff = { id: number; full_name_ar: string; full_name_en: string; phone: string; commission_percent: string; pay_type: 'commission' | 'salary' | 'both'; salary: string | null; is_active: boolean; branch_ids: number[]; service_ids: number[] }
export type Beneficiary = { id: number; full_name: string; relation: 'self' | 'child' | 'other'; birth_date: string | null; gender: '' | 'm' | 'f'; notes: string; is_active: boolean }
export type Customer = { id: number; full_name: string; phone: string; email: string; preferred_language: 'ar' | 'en'; whatsapp_opt_in: boolean; marketing_opt_in: boolean; notes: string; is_active: boolean; created_at: string; beneficiaries: Beneficiary[]; group?: number | null; kind?: 'person' | 'company'; company_name?: string; tax_number?: string; tags?: string[]; referred_by?: number | null; merged_into?: number | null }
export type Plan = { id: number; code: string; business: 'salon' | 'shop'; name_ar: string; name_en: string; monthly_price: string; yearly_months?: number; branch_price?: string | null; register_price?: string | null; pda_price?: string | null; max_branches: number; max_staff: number; custom_domain: boolean; is_active: boolean; sort: number; highlight?: boolean; features_ar?: string[]; features_en?: string[] }
export type Extra = 'branches' | 'registers' | 'pda'
export type BillLine = { kind: 'plan' | Extra; qty: number; price: string; months: number; amount: string; days?: number }
export type Billing = { cycle: 'monthly' | 'yearly'; yearly_months: number; current_period_end: string; extras: Record<Extra, number>; prices: Record<Extra, string | null>
  next_invoice: { amount: string; lines: BillLine[] } }
export type SubscriptionInfo = { billing?: Billing; plan: { code: string; name_ar: string; name_en: string; monthly_price: string; max_branches: number; max_staff: number } | null; current_period_end: string | null; hosts: string[]; usage: { branches?: number; staff?: number } }
export type TenantRow = { training?: boolean; in_review?: boolean; self_opened?: boolean; id: number; name: string; slug: string; status: string; default_business_type: BizType; plan: string | null; branches: number; hosts: string[]; owner_phone: string; created_at: string }
/** The plans offered to a kind of company, and the one it already has. */
export const plansFor = (plans: Plan[] | undefined, biz: string | undefined, current?: string | null) =>
  (plans ?? []).filter((p) => p.code === current || p.business === (biz === 'retail' ? 'shop' : 'salon'))
export type Domain = { id: number; host: string; kind: 'subdomain' | 'custom'; is_active: boolean; created_at: string; activated_at: string | null }

export type ApptItem = { id: number; service_id: number; staff_id: number; service_name_ar: string; service_name_en: string; starts_at: string; ends_at: string }
export type ApptStatus = 'booked' | 'arrived' | 'in_service' | 'completed' | 'invoiced' | 'cancelled' | 'no_show'
export type Appointment = { id: number; branch: number; customer: number | null; beneficiary: number | null; walk_in_name: string; customer_name: string; beneficiary_name: string; customer_phone: string; status: ApptStatus; source: 'reception' | 'walk_in' | 'online'; starts_at: string; ends_at: string; business_date: string; notes: string; status_reason: string; invoice_id: number | null; items: ApptItem[] }
export type CashSession = { id: number; branch: number; register: number | null; register_name: string; z_number: number | null; status: 'open' | 'closed'; opened_by: number; opened_at: string; opening_float: string; closed_by: number | null; closed_at: string | null; expected_cash: string | null; counted_cash: string | null; variance: string | null; variance_status: 'none' | 'pending' | 'approved'; variance_approved_by: number | null; notes: string; expected_now: string | null; close_due_at: string | null; opening_variance: string; opening_status: 'none' | 'pending' | 'approved'; float_source: string }
export type InvLine = { id: number; kind: 'service' | 'product' | 'package' | 'giftcard'; promotions?: { id: number; name_ar: string; name_en: string; amount: string }[]; product_id: number | null; redeemed_package_id: number | null; service_id: number | null; staff_id: number | null; staff_name_ar?: string; staff_name_en?: string; name_ar: string; name_en: string; qty: number; unit_name?: string; unit_price: string; discount: string; line_total: string; tax_code?: string; tax_percent?: string; tax?: string; returned: string
  batches?: { number: string; expires_on: string | null; qty: string }[]; serials?: { id: number; serial: string; serial2: string; warranty_until: string | null }[]; bought_back?: string[] }
export type InvPayment = { id: number; direction: 'in' | 'out'; method: 'cash' | 'knet' | 'transfer' | 'online' | 'deposit' | 'custom' | 'store' | 'gift'; amount: string; rounding?: string; reference: string; received_at: string; credit_note_id: number | null; method_id?: number | null; name_ar?: string; name_en?: string }
export type Invoice = { id: number; number: string; branch: number; customer: number | null; customer_name: string; customer_phone: string; beneficiary: number | null; beneficiary_name: string; appointment: number | null; subtotal: string; discount_total: string; total: string; tax_total?: string; tax_number?: string; tip: string; points_redeemed: number; note?: string; is_credit: boolean; business_date: string; issued_at: string; issued_by_name: string; price_approved_by_name?: string; lines: InvLine[]; payments: InvPayment[]; credit_notes: { id: number; number: string; reason: string; total: string; issued_at: string; approved_by_name?: string }[]; bad_debts?: { id: number; number: string; amount: string; left: string; reason: string; business_date: string; cancelled: boolean; can_cancel: boolean; by: string }[]; state: { paid: string; credited: string; balance: string; refundable: string; written_off?: string } }

export type Product = { id: number; sku: string; name_ar: string; name_en: string; kind: 'retail' | 'supply'; unit: string; sale_price: string | null; open_price?: boolean; is_active: boolean; track_batch?: boolean; track_expiry?: boolean; track_serial?: boolean; stock: { qty: string; avg_cost?: string } }
export type Supplier = { id: number; code: string; name: string; phone: string; is_active: boolean }
export type Receipt = { id: number; number: string; branch: number; supplier: number; supplier_name: string; received_on: string; total: string; notes: string; lines: { product_id: number; name_ar: string; qty: string; unit_cost: string; line_total: string }[]; bill: { id: number; supplier_ref: string; amount: string; tax?: string; due_date: string | null; balance: string } | null }
export type PackagePlan = { id: number; name_ar: string; name_en: string; service: number; sessions: number; price: string; validity_days: number; is_active: boolean }
export type Coupon = { id: number; code: string; kind: 'percent' | 'amount'; value: string; min_total: string; valid_from: string; valid_to: string; max_uses: number | null; used_count: number; is_active: boolean; customer?: number | null; per_customer?: number | null }
export type Tier = { name_ar: string; name_en: string; min: number; mul: number }
export type LoyaltySettings = { enabled: boolean; rewards_enabled: boolean; points_per_kd: number; point_value: string; min_redeem: number; tiers: Tier[]; welcome_points: number; birthday_points: number; expiry_months: number; earn_min_total?: string; referral_points?: number }
export type Wallet = { points: number; packages: { id: number; name_ar: string; name_en: string; service_id: number; sessions_left: number; sessions_total: number; session_value: string; expires_on: string }[]; history: { kind: string; points: number; invoice: string; created_at: string }[] }
export type Quote = { age_check?: number; tax_total?: string | null; subtotal: string; discount_total: string; total: string; coupon_discount: string; points: number; points_discount: string; deposit?: string; offers?: { id: number; name_ar: string; name_en: string; amount: string }[]; lines: { total: string; offers?: { id: number; name_ar: string; name_en: string; amount: string }[]; unit_price?: string; qty?: string; rule?: { rule?: string; name?: string }; needs_approval?: boolean }[] }
export type Member = { id: number; user_id: number; email: string; full_name: string; phone: string; role: string; role_name: { ar: string; en: string }; all_branches: boolean; branch_ids: number[]; discount_limit_percent: string; places: number[]; is_active: boolean; has_password: boolean; waiting: boolean; permissions: string[]; extra_permissions: string[]; denied_permissions: string[] }
