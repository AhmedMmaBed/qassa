import { ApiError, type Invoice } from '../api/client'

/** Sales sent to the server, kept on this device until their answer is known. `key` is the Idempotency-Key: the same request
 *  with the same key gives the invoice made then, or makes it now, never a second one (D-021).
 *  `parked`: the cashier went on to the next customer. `error`: looked at later and refused, so nothing was sold. */
export type Sent = { key: string; path: string; body: unknown; at: number; total: string; parked?: boolean; error?: string }
type Listener = { sold: (inv: Invoice) => void; refused: (e: unknown) => void }

/** Nobody knows from this answer whether the sale was saved. */
export const noAnswer = (e: unknown) => !(e instanceof ApiError) || e.status === 0 || e.status === 408 || e.status >= 500 || e.code === 'idempotency_in_progress'
/** The sale itself was looked at and refused. A refusal at the door (signed out, too many requests) says nothing about a copy
 *  that was sent before, and neither does an answer about the key. */
export const refused = (e: unknown) => e instanceof ApiError && [400, 409, 422].includes(e.status) && !e.code.startsWith('idempotency_') && !noAnswer(e)

export const sentPlace = (tenant?: number, branch?: number) => `qassa.sent.${tenant}.${branch}`

const memory = new Map<string, Sent[]>()                 // what must not be written down, or could not be
const cache = new Map<string, { raw: string | null; mem?: Sent[]; out: Sent[] }>()
const listeners = new Map<string, Listener>()
const headers = new Map<string, Record<string, string>>()      // a manager's card: never on the disk
const flying = new Set<string>()
const sold = new Set<string>()
let version = 0
const watchers = new Set<() => void>()
const tell = () => { version++; watchers.forEach((f) => f()) }
const raw = (place: string) => { try { return localStorage.getItem(place) } catch { return null } }

export function read(text: string | null): Sent[] {
  try { const l = JSON.parse(text ?? '[]') as Sent[]; return Array.isArray(l) ? l.filter((x) => typeof x?.key === 'string' && typeof x.path === 'string' && !!x.body) : [] } catch { return [] }
}
export function sentList(place: string): Sent[] {
  const r = raw(place), mem = memory.get(place), c = cache.get(place)
  if (c && c.raw === r && c.mem === mem) return c.out
  const out = [...read(r), ...(mem ?? [])]
  cache.set(place, { raw: r, mem, out })
  return out
}
const write = (place: string, key: string, now: Sent | null, secret = false) => {
  const kept = read(raw(place)).filter((x) => x.key !== key), mem = (memory.get(place) ?? []).filter((x) => x.key !== key)
  let inMemory = secret
  if (now && !secret) kept.push(now)
  try { if (kept.length) localStorage.setItem(place, JSON.stringify(kept)); else localStorage.removeItem(place) } catch { inMemory = true }
  if (now && inMemory) mem.push(now)
  memory.set(place, mem)
  tell()
}
const isSecret = (place: string, key: string) => (memory.get(place) ?? []).some((x) => x.key === key)

export const subscribe = (f: () => void) => {
  const other = () => tell()
  watchers.add(f); window.addEventListener('storage', other)
  return () => { watchers.delete(f); window.removeEventListener('storage', other) }
}
export const getVersion = () => version
export const isFlying = (key: string) => flying.has(key)
/** This cart was already turned into an invoice. */
export const wasSold = (key: string) => sold.has(key)
export const hasListener = (place: string) => listeners.has(place)
export const listen = (place: string, l: Listener) => { listeners.set(place, l); tell(); return () => { if (listeners.get(place) === l) { listeners.delete(place); tell() } } }
export const park = (place: string, x: Sent) => write(place, x.key, { ...x, parked: true }, isSecret(place, x.key))
/** Only for one that was refused: nothing was sold. */
export const dismiss = (place: string, x: Sent) => { if (x.error) write(place, x.key, null) }

/** Send a sale, or the same one again. Resolves with the invoice, or undefined while nobody knows; throws when it was refused. */
export async function deliver(place: string, x: Sent, post: (x: Sent, headers?: Record<string, string>) => Promise<Invoice>, first?: { headers?: Record<string, string>; secret?: boolean }): Promise<Invoice | undefined> {
  if (flying.has(x.key)) return undefined
  flying.add(x.key)
  if (first) {
    if (first.headers) headers.set(x.key, first.headers)
    write(place, x.key, x, first.secret)      // written down before it is sent: the page may close at any moment
  } else tell()
  const settle = () => { headers.delete(x.key) }
  try {
    const inv = await post(x, headers.get(x.key))
    flying.delete(x.key); sold.add(x.key); settle(); write(place, x.key, null)
    return inv
  } catch (e) {
    flying.delete(x.key)
    if (first ? noAnswer(e) : !refused(e)) { tell(); return undefined }
    settle()
    if (x.parked) write(place, x.key, { ...x, error: (e as ApiError).code }, isSecret(place, x.key)); else write(place, x.key, null)
    throw e
  }
}
export const listener = (place: string) => listeners.get(place)
