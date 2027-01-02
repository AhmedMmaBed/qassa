import { beforeEach, expect, test, vi } from 'vitest'
import type { CashSession } from '../api/client'
import ar from '../i18n/ar.json'
import en from '../i18n/en.json'
import { detailsOf } from './checks'
import { judgePage, lookPage, monthToCheck, type PageQuestion } from './pages'

const asked: string[] = []
let answers: Record<string, unknown[]> = {}
const serve = (a: Record<string, unknown[]>) => { answers = a }      // each address: its answers in turn, the last one repeated
beforeEach(() => {
  asked.length = 0; answers = {}
  vi.stubGlobal('document', { cookie: '' }); vi.stubGlobal('window', { dispatchEvent: () => true, location: { pathname: '/' } })
  vi.stubGlobal('fetch', async (url: string, init?: RequestInit) => {
    const path = url.split('/api/v1')[1]
    asked.push(`${init?.method ?? 'GET'} ${path}`)
    const l = answers[path]
    if (!l) return new Response(JSON.stringify({ error: { code: 'server_error' } }), { status: 500 })
    return new Response(JSON.stringify(l.length > 1 ? l.shift() : l[0]))
  })
})
const who = (page: string, perms: string[], more: Partial<PageQuestion> = {}): PageQuestion => ({ page, branch: 2, entity: 7, can: (p) => perms.includes(p), has: () => true, allBranches: true, receipt: null, label: null, ...more })
const names = (l: { id: string; level: string }[]) => l.map((c) => `${c.id}:${c.level}`)
const years = [{ periods: [{ id: 31, start_date: '2020-01-01', end_date: '2020-01-31', status: 'closed' }, { id: 32, start_date: '2020-02-01', end_date: '2020-02-29', status: 'open' }] }]
const ACC = ['accounting.view', 'accounting.period.close'], LIST = '/accounting/periods?legal_entity_id=7', CHECK = '/accounting/periods/32/checklist'

test('nothing is asked that the person may not see, or that the page is not about', async () => {
  await lookPage(who('/stock', []))
  await lookPage(who('/stock', ['inventory.view'], { has: () => false }))
  await lookPage(who('/accounting/journal', ['accounting.view']))
  await lookPage(who('/accounting/journal', ACC, { allBranches: false }))
  await lookPage(who('/cash', []))
  await lookPage(who('/customers', [...ACC, 'inventory.view', 'cash.session.open']))
  expect(asked).toEqual([])
})

test('the check only reads', async () => {
  serve({ '/stock/alerts': [{ low: 0 }], [LIST]: [years], [CHECK]: [[{ code: 'draft_entries', count: 1 }]], '/pos/sessions?branch_id=2': [[]], '/whatsapp/ready': [{ ready: true }] })
  for (const p of ['/stock', '/products/:x', '/purchasing', '/accounting/periods', '/cash', '/bookings', '/whatsapp']) await lookPage(who(p, [...ACC, 'inventory.view', 'cash.session.open']))
  expect(asked.length).toBeGreaterThan(7)
  expect(asked.filter((a) => !a.startsWith('GET '))).toEqual([])
})

test('stock: what needs attention, or one line that all is well', async () => {
  serve({ '/stock/alerts': [{ expired: 1, near: 0, held: 2, low: 3, transfers: 0, counts: 1 }, { low: 0 }] })
  expect(names(await lookPage(who('/products/:x', ['inventory.view'])))).toEqual(['expired:bad', 'held:warn', 'low:warn', 'counts:warn'])
  expect(names(await lookPage(who('/stock', ['inventory.view'])))).toEqual(['stock:ok'])
})

test('books: a passing difference is not reported, a lasting one is, and an ordinary open month is fine', async () => {
  const lasting = { code: 'invoice_without_entry', count: 2 }, passing = { code: 'account_differs', role: 'AR_CUSTOMERS', count: null }
  serve({ [LIST]: [years], [CHECK]: [[lasting, passing], [lasting]] })
  const l = await lookPage(who('/accounting/journal', ACC))
  expect(l).toEqual([{ id: 'books_broken', level: 'bad', n: 2, to: '/accounting/periods' }])
  serve({ [LIST]: [years], [CHECK]: [['open_drawers', 'period_not_ended', 'depreciation_missing', 'not_settled', 'expenses_unpaid'].map((code) => ({ code, count: 1 }))] })
  expect(names(await lookPage(who('/accounting/journal', ACC)))).toEqual(['books:ok'])
  serve({ [LIST]: [[{ periods: [years[0].periods[0]] }]] })
  expect(await lookPage(who('/accounting/journal', ACC))).toEqual([])
})

test('no answer is never called fine', async () => {
  expect(names(await lookPage(who('/stock', ['inventory.view'])))).toEqual(['unchecked:warn'])
  expect(names(await lookPage(who('/accounting/tax', ACC)))).toEqual(['unchecked:warn'])
})

test('the month checked is the oldest one still to be closed, else the one we are in', () => {
  const p = (id: number, m: string, status = 'open') => ({ id, start_date: `2027-${m}-01`, end_date: `2027-${m}-28`, status })
  expect(monthToCheck([{ periods: [p(3, '03'), p(2, '02'), p(1, '01', 'closed')] }], '2027-03-10')?.id).toBe(2)
  expect(monthToCheck([{ periods: [p(4, '04'), p(3, '03'), p(2, '02', 'closed')] }], '2027-03-10')?.id).toBe(3)
  expect(monthToCheck([{ periods: [p(4, '04')] }], '2027-03-10')).toBeUndefined()
})

test('drawers and WhatsApp', () => {
  const s = (x: Partial<CashSession>) => ({ status: 'open', variance_status: 'none', opening_status: 'none', close_due_at: null, ...x }) as CashSession
  const now = Date.parse('2027-01-02T12:00:00Z')
  expect(names(judgePage({ manager: false, drawers: { got: [s({ close_due_at: '2027-01-02T11:00:00Z' }), s({ status: 'closed', variance_status: 'pending', close_due_at: '2027-01-01T11:00:00Z' })] } }, now))).toEqual(['drawer_waiting:warn', 'shift_due:warn'])
  expect(names(judgePage({ manager: false, drawers: { got: [s({ close_due_at: '2027-01-02T13:00:00Z' })] } }, now))).toEqual(['drawers:ok'])
  expect(judgePage({ manager: false, whatsapp: { got: false } })).toEqual([{ id: 'whatsapp', level: 'warn' }])
  expect(judgePage({ manager: true, whatsapp: { got: false } })[0].to).toBe('/whatsapp')
})

test('every result has its words in both languages, and a ticket takes no figures', () => {
  const one = (code: string) => ({ code, count: 1 })
  const all = [...judgePage({ manager: true, stock: { got: { expired: 1, near: 1, held: 1, low: 1, transfers: 1, counts: 1 } }, whatsapp: { got: false }, printer: 'bad', drawers: { failed: 500 },
    books: { got: ['unbalanced_entries', 'account_differs', 'offline_not_posted', 'late_cash_waiting'].map(one) } }),
    ...judgePage({ manager: true, stock: { got: { low: 0 } }, books: { got: [] }, drawers: { got: [] }, whatsapp: { got: true }, printer: 'ok' }),
    { id: 'drawer_waiting', level: 'warn' as const }, { id: 'shift_due', level: 'warn' as const }]
  for (const l of [ar, en]) for (const c of all) {
    const words = (l.help.c as Record<string, Record<string, string>>)[c.id]
    expect(words?.[c.level], `${c.id}.${c.level}`).toBeTruthy()
    if (c.level !== 'ok') expect(words[`${c.level}Do`], `${c.id}.${c.level}Do`).toBeTruthy()
  }
  for (const c of detailsOf('/stock', all, []).checks) { expect(Object.keys(c)).toEqual(['id', 'level']); expect(c.id).toMatch(/^[a-z0-9_.-]{1,60}$/) }
})
