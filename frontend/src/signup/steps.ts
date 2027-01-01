/** What the sign-up page keeps while the visitor goes to WhatsApp and back. Never the password. */
export type Draft = { token: string; phone: string; step: 'code' | 'password' }
const KEY = 'kuw1.signup'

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
