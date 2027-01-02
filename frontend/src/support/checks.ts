/** The check of the page being worked on. It only reads: nothing is repaired or changed. */
import { api, type CashSession, type Me } from '../api/client'
import { bridgePrinters, DeviceError, paired, supports } from '../hardware/links'
import type { Device } from '../hardware/hardware'
import type { SeenError } from './errorLog'

export type Level = 'ok' | 'warn' | 'bad'
export type Check = { id: string; level: Level; to?: string; n?: number }
export type Answer<T> = { got: T } | { failed: number }      // the status; 0 = no answer

export type Facts = {
  server: Answer<{ version: string }>; loaded: string
  me: Answer<Me>; tenant: number; manager: boolean
  waiting: number; refused: number                            // sales made offline: not sent yet, and sent but refused or to be looked at
  till?: { pickRegister: boolean; shift?: Answer<boolean>; printer?: Level }
}

/** What the facts mean. Worst first. */
export function judge(f: Facts): Check[] {
  const out: Check[] = []
  const add = (id: string, level: Level, more: Partial<Check> = {}) => { out.push({ id, level, ...more }) }
  const up = 'got' in f.server
  add('server', up ? 'ok' : 'bad')
  if ('got' in f.me) {
    const m = f.me.got.memberships.find((x) => x.tenant_id === f.tenant)
    add('session', m ? 'ok' : 'bad')
    if (m?.tenant_status === 'read_only' || m?.tenant_status === 'suspended') add('company', 'bad')
    else if (m?.tenant_status === 'past_due' && f.manager) add('company', 'warn', { to: '/subscription' })
  } else if (f.me.failed === 401 || f.me.failed === 403) add('session', 'bad')
  if ('got' in f.server) {
    const v = f.server.got.version
    if (v && f.loaded !== 'unknown' && v !== 'unknown') add('version', v === f.loaded ? 'ok' : 'warn')
  }
  if (f.till) {
    if (f.till.pickRegister) add('register', 'bad')
    else if (f.till.shift && 'got' in f.till.shift) add('shift', f.till.shift.got ? 'ok' : 'bad', f.till.shift.got ? {} : { to: '/cash' })
    if (f.till.printer) add('printer', f.till.printer)
  }
  if (f.waiting) add('waiting', 'warn', { n: f.waiting })
  else if (f.till) add('waiting', 'ok')
  if (f.refused) add('refused', 'warn', { n: f.refused, to: '/offline-receipts' })
  return worstFirst(out)
}

const rank = { bad: 0, warn: 1, ok: 2 }
export const worstFirst = (l: Check[]) => [...l].sort((a, b) => rank[a.level] - rank[b.level])

export const ask = async <T,>(p: Promise<T>, patience = 8000): Promise<Answer<T>> => {
  const late = new Promise<Answer<T>>((done) => { setTimeout(() => done({ failed: 0 }), patience) })
  return Promise.race([p.then((got) => ({ got }), (e) => ({ failed: (e as { status?: number }).status ?? 0 })), late])
}

/** Is the receipt printer within reach? Nothing is printed. Undefined when this page cannot tell. */
export async function printerLevel(d: Device | null): Promise<Level | undefined> {
  if (!d) return undefined
  if (d.link === 'serial' || d.link === 'usb') return supports(d.link) && paired(d.id) ? undefined : 'bad'      // paired is not the same as switched on
  if (d.link !== 'bridge') return undefined
  const r = await ask(bridgePrinters().catch((e) => { if (e instanceof DeviceError) return { printers: [] as string[] }; throw e }))
  return 'got' in r && (!d.settings.printer || r.got.printers.includes(d.settings.printer)) && r.got.printers.length ? 'ok' : 'bad'
}

export async function look(o: { tenant: number; manager: boolean; waiting: number; refused: number
  till?: { branch: number; register: number | null; pickRegister: boolean; maySeeShift: boolean; printer: Device | null } }): Promise<Check[]> {
  const t = o.till
  const [server, me, shift, printer] = await Promise.all([
    ask(api<{ version: string }>('/version')), ask(api<Me>('/auth/me')),
    t?.maySeeShift ? ask(api<CashSession[]>(`/pos/sessions?branch_id=${t.branch}`).then((l) => l.some((s) => s.status === 'open' && (!t.register || s.register === t.register)))) : undefined,
    t ? printerLevel(t.printer) : undefined,
  ])
  return judge({ server, me, loaded: __APP_VERSION__, tenant: o.tenant, manager: o.manager, waiting: o.waiting, refused: o.refused, till: t && { pickRegister: t.pickRegister, shift, printer } })
}

/** "Chrome · Android · 1100x690": enough to repeat the problem, not enough to know the person. */
export function deviceName(ua = navigator.userAgent, w = window.innerWidth, h = window.innerHeight) {
  const has = (...l: [RegExp, string][]) => l.find(([r]) => r.test(ua))?.[1] ?? 'Other'
  return [has([/Edg/, 'Edge'], [/SamsungBrowser/, 'Samsung'], [/Firefox|FxiOS/, 'Firefox'], [/Chrome|CriOS/, 'Chrome'], [/Safari/, 'Safari']),
    has([/Android/, 'Android'], [/iPhone/, 'iPhone'], [/iPad/, 'iPad'], [/Windows/, 'Windows'], [/Mac OS/, 'Mac'], [/Linux/, 'Linux']), `${Math.round(w)}x${Math.round(h)}`].join(' · ')
}

export const detailsOf = (page: string, checks: Check[], errors: SeenError[]) => ({
  page, device: deviceName(), ...(/^[A-Za-z0-9.+_-]{1,40}$/.test(__APP_VERSION__) ? { version: __APP_VERSION__ } : {}),
  checks: checks.map(({ id, level }) => ({ id, level })), errors: errors.slice(0, 10).map(({ at, method, path, status, code }) => ({ at, method, path, status, code })),
})
