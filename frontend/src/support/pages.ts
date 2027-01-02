/** What the help button looks at besides the general check, by page. Only figures the system already works out, read through the same
 *  requests and permissions as the pages that show them; nothing is repaired or changed. Counts stay on this screen: a ticket carries
 *  the name of each result and its level only. */
import { api, type CashSession } from '../api/client'
import { ask, printerLevel, type Answer, type Check, type Level } from './checks'
import type { Device } from '../hardware/hardware'

export type StockFacts = { expired?: number; near?: number; held?: number; low: number; transfers?: number; counts?: number }
export type Finding = { code: string; role?: string; count: number | null }
export type PageFacts = { stock?: Answer<StockFacts>; books?: Answer<Finding[]>; drawers?: Answer<CashSession[]>; whatsapp?: Answer<boolean>; printer?: Level; manager: boolean }

const SHELVES = ['stock', 'products', 'inventory', 'purchasing'], PRINTS = ['devices', 'labels', 'invoices'], MESSAGES = ['bookings', 'whatsapp']
const first = (page: string) => page.split('/')[1] ?? ''

// entries are posted in the same step that makes them: a draft that stayed behind is a fault too, not work somebody left
const BROKEN = (code: string) => code === 'draft_entries' || code === 'unbalanced_entries' || code === 'entry_outside_period' || code.endsWith('_without_entry')
/** What a month still to be closed has and ought not to have. An open drawer or this month's depreciation is an ordinary day. */
const books = (rows: Finding[]): Check[] => {
  const n = (is: (c: string) => boolean) => rows.filter((r) => is(r.code)).reduce((s, r) => s + (r.count ?? 1), 0)
  const to = '/accounting/periods'
  const found: Check[] = [
    { id: 'books_broken', level: 'bad', n: n(BROKEN), to },
    { id: 'books_differ', level: 'warn', n: n((c) => c === 'account_differs' || c === 'returned_more_than_sold' || c.startsWith('stock_')), to },
    { id: 'books_offline', level: 'bad', n: n((c) => c === 'offline_not_posted'), to: '/offline-receipts' },
    { id: 'books_late_cash', level: 'warn', n: n((c) => c === 'late_cash_waiting'), to: '/offline-receipts' },
  ]
  return found.filter((c) => c.n)
}
const shelves = (a: StockFacts): Check[] => {
  const batches = '/stock?tab=batches'
  const found: Check[] = [
    { id: 'expired', level: 'bad', n: a.expired, to: batches }, { id: 'held', level: 'warn', n: a.held, to: batches }, { id: 'near', level: 'warn', n: a.near, to: batches },
    { id: 'low', level: 'warn', n: a.low, to: '/stock' }, { id: 'transfers', level: 'warn', n: a.transfers, to: '/stock?tab=transfers' }, { id: 'counts', level: 'warn', n: a.counts, to: '/stock?tab=counts' },
  ]
  return found.filter((c) => c.n)
}
const drawers = (l: CashSession[], now: number): Check[] => {
  const waiting = l.filter((s) => s.variance_status === 'pending' || s.opening_status === 'pending').length
  const due = l.filter((s) => s.status === 'open' && s.close_due_at && Date.parse(s.close_due_at) < now).length
  return [...(waiting ? [{ id: 'drawer_waiting', level: 'warn' as const, n: waiting }] : []), ...(due ? [{ id: 'shift_due', level: 'warn' as const, n: due }] : [])]
}

export function judgePage(f: PageFacts, now = Date.now()): Check[] {
  const out: Check[] = []
  let silent = false
  const part = <T,>(a: Answer<T> | undefined, id: string, wrong: (got: T) => Check[]) => {
    if (!a) return
    if (!('got' in a)) { silent = true; return }
    const found = wrong(a.got)
    out.push(...(found.length ? found : [{ id, level: 'ok' as const }]))
  }
  part(f.stock, 'stock', shelves)
  part(f.books, 'books', books)
  part(f.drawers, 'drawers', (l) => drawers(l, now))
  part(f.whatsapp, 'whatsapp', (ready) => ready ? [] : [{ id: 'whatsapp', level: 'warn', ...(f.manager ? { to: '/whatsapp' } : {}) }])
  if (f.printer) out.push({ id: 'printer', level: f.printer, ...(f.printer === 'ok' ? {} : { to: '/devices' }) })
  if (silent) out.push({ id: 'unchecked', level: 'warn' })      // never "all is fine" about something that did not answer
  return out
}

type Year = { periods: { id: number; start_date: string; end_date: string; status: string }[] }

/** The oldest month that is open and has ended, or the month we are in. Undefined when every month is closed. */
export function monthToCheck(years: Year[], today: string) {
  const open = years.flatMap((y) => y.periods).filter((p) => p.status === 'open' && p.start_date <= today).sort((a, b) => a.start_date.localeCompare(b.start_date))
  return open.find((p) => p.end_date < today) ?? open[0]
}

async function readBooks(entity: number): Promise<Finding[] | undefined> {
  const month = monthToCheck(await api<Year[]>(`/accounting/periods?legal_entity_id=${entity}`), new Date().toLocaleDateString('en-CA', { timeZone: 'Asia/Kuwait' }))
  if (!month) return undefined
  const read = () => api<Finding[]>(`/accounting/periods/${month.id}/checklist`)
  const rows = await read()
  if (!books(rows).length) return rows
  // a sale saved while the figures were being added up looks like a difference: only what is there both times is reported
  const key = (r: Finding) => `${r.code}:${r.role ?? ''}`, again = new Set((await read()).map(key))
  return rows.filter((r) => again.has(key(r)))
}

export type PageQuestion = { page: string; branch?: number; entity?: number; can: (perm: string) => boolean; has: (feature: string) => boolean; allBranches: boolean; receipt: Device | null; label: Device | null }

export async function lookPage(o: PageQuestion): Promise<Check[]> {
  const at = first(o.page), manager = o.can('org.manage')
  const booksToo = at === 'accounting' && o.allBranches && o.entity && o.can('accounting.view') && o.can('accounting.period.close')
  const [stock, found, sessions, ready, printer] = await Promise.all([
    SHELVES.includes(at) && o.has('product_catalogue') && o.can('inventory.view') ? ask(api<StockFacts>('/stock/alerts')) : undefined,
    booksToo ? ask(readBooks(o.entity!), 30_000) : undefined,
    at === 'cash' && o.branch && (o.can('cash.session.open') || o.can('cash.variance.approve')) ? ask(api<CashSession[]>(`/pos/sessions?branch_id=${o.branch}`)) : undefined,
    MESSAGES.includes(at) ? ask(api<{ ready: boolean }>('/whatsapp/ready').then((r) => r.ready)) : undefined,
    PRINTS.includes(at) ? printerLevel(at === 'labels' ? o.label : o.receipt) : undefined,
  ])
  const known = found && 'got' in found ? (found.got ? { got: found.got } : undefined) : found
  return judgePage({ stock, books: known, drawers: sessions, whatsapp: ready, printer, manager })
}
