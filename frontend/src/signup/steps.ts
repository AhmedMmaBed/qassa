/** What the sign-up page keeps while the visitor goes to WhatsApp and back. Never the password. */
export type Draft = { token: string; phone: string; step: 'code' | 'password' }
const KEY = 'kuw1.signup'

/** What the owner may leave out at the start. The server sends the ones of each trade (services/signup.py TOOLS). */
export type Tool = 'booking' | 'packages' | 'commissions' | 'stores' | 'variants' | 'expiry' | 'serials' | 'loyalty' | 'offers' | 'installments'
export const TOOL_ICON: Record<Tool, string> = { booking: 'calendar', packages: 'layers', commissions: 'award', stores: 'store', variants: 'palette', expiry: 'clock', serials: 'scan', loyalty: 'star', offers: 'percent', installments: 'wallet' }
export type Form = { full_name: string; business_name: string; branch_name: string; phone: string; activity: string; email: string; wanted_name: string; tools_off: Tool[] }
export const EMPTY: Form = { full_name: '', business_name: '', branch_name: '', phone: '', activity: '', email: '', wanted_name: '', tools_off: [] }
const FORM = 'kuw1.signup.form'

/** What was typed comes back after a refresh. Only in this tab, and gone once the company is open. */
export const loadForm = (): Form => {
  try {
    const d = JSON.parse(sessionStorage.getItem(FORM) ?? 'null') ?? {}
    const text = (k: keyof Form) => (typeof d[k] === 'string' ? d[k] : '')
    return { full_name: text('full_name'), business_name: text('business_name'), branch_name: text('branch_name'), phone: text('phone'), activity: text('activity'), email: text('email'),
      wanted_name: text('wanted_name'), tools_off: Array.isArray(d.tools_off) ? d.tools_off.filter((x: string) => x in TOOL_ICON) : [] }
  } catch { return EMPTY }
}
export const saveForm = (f: Form | null) => {
  try { if (f) sessionStorage.setItem(FORM, JSON.stringify(f)); else sessionStorage.removeItem(FORM) } catch { /* private mode */ }
}

/** The step a refused form goes back to: where the field that was refused is. */
export const stepOf = (code: string, field?: unknown) =>
  code === 'activity_unknown' ? 0 : code === 'subdomain_invalid' || (code === 'name_invalid' && field !== 'full_name') ? 1 : 3

export const load = (): Draft | null => {
  try {
    const d = JSON.parse(sessionStorage.getItem(KEY) ?? 'null')
    return d && typeof d.token === 'string' && typeof d.phone === 'string' && (d.step === 'code' || d.step === 'password') ? d : null
  } catch { return null }
}
export const save = (d: Draft | null) => {
  try { if (d) sessionStorage.setItem(KEY, JSON.stringify(d)); else sessionStorage.removeItem(KEY) } catch { /* private mode */ }
}

/** Days from today (Kuwait) to the last day of the trial; below zero when it is over. */
export const daysLeft = (end: string, today: string) => Math.round((Date.parse(`${end}T00:00:00Z`) - Date.parse(`${today}T00:00:00Z`)) / 864e5)

/** The address a company's name suggests: only when it is written in English letters. */
export const suggest = (name: string) => {
  const s = name.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 40).replace(/-+$/, '')
  return s.length >= 3 ? s : ''
}

/** A date without a time, in words. */
export const dayText = (iso: string, lang: string) => new Date(`${iso}T12:00:00Z`).toLocaleDateString(lang === 'ar' ? 'ar-KW' : 'en-GB', { dateStyle: 'long', timeZone: 'UTC' })
