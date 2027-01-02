import { beforeEach, expect, test, vi } from 'vitest'
import type { Me } from '../api/client'
import { api, setTenant } from '../api/client'
import ar from '../i18n/ar.json'
import en from '../i18n/en.json'
import { detailsOf, deviceName, judge, type Facts } from './checks'
import { forget, plain, remember, seenOn } from './errorLog'

beforeEach(() => { forget(); vi.unstubAllGlobals() })
const me = (tenant_status = 'active') => ({ got: { memberships: [{ tenant_id: 4, tenant_status }] } as unknown as Me })
const facts = (more: Partial<Facts> = {}): Facts => ({ server: { got: { version: '1.0' } }, loaded: '1.0', me: me(), tenant: 4, manager: false, waiting: 0, refused: 0, ...more })
const found = (f: Facts) => judge(f).filter((c) => c.level !== 'ok').map((c) => `${c.id}:${c.level}`)

test('an address is kept as words only', () => {
  expect(plain('/customers/96555512345?phone=55512345#x')).toBe('/customers/:x')
  expect(plain('/pay/AbCdEfGh/receipt')).toBe('/pay/:x/receipt')
  expect(plain('/catalog/أحمد')).toBe('/catalog/:x')
  expect(plain('')).toBe('/')
})

test('what is remembered has no data of anyone in it, and repeats count once', () => {
  for (let i = 0; i < 3; i++) remember('POST', '/pos/invoices/17?customer=55512345', 409, 'no_open_session')
  remember('GET', '/customers', 500, 'Secret Value 1')
  remember('GET', '/auth/me', 401, 'x'); remember('GET', '/version', 0, 'network')
  expect(seenOn('/').map(({ path, code }) => [path, code])).toEqual([['/customers', 'unknown'], ['/pos/invoices/:x', 'no_open_session']])
  expect(seenOn('/pos')).toEqual([])
  expect(seenOn('/', Date.now() + 31 * 60_000)).toEqual([])
})

test('a failed request is remembered without what was sent or answered, and another company starts with none', async () => {
  vi.stubGlobal('document', { cookie: 'csrftoken=t0ken' }); vi.stubGlobal('window', { dispatchEvent: () => true, location: { pathname: '/' } })
  vi.stubGlobal('fetch', async () => new Response(JSON.stringify({ error: { code: 'bad_pin', message: 'for Ahmed', details: { phone: '55512345' } } }), { status: 403 }))
  setTenant(4)
  await expect(api('/users/9/pin', { method: 'POST', body: { pin: '1234' } })).rejects.toMatchObject({ status: 403, code: 'bad_pin', details: { phone: '55512345' } })
  const kept = JSON.stringify(detailsOf('/', [], seenOn('/')))
  expect(kept).toContain('/users/:x/pin')
  for (const s of ['1234', '55512345', 'Ahmed', 't0ken']) expect(kept).not.toContain(s)
  setTenant(4)
  expect(seenOn('/')).toHaveLength(1)
  setTenant(5)
  expect(seenOn('/')).toEqual([])
})

test('the check says what is wrong, worst first, and nothing it does not know', () => {
  expect(found(facts())).toEqual([])
  expect(judge(facts()).map((c) => c.id)).toEqual(['server', 'session', 'version'])
  expect(found(facts({ server: { failed: 0 }, me: { failed: 0 }, waiting: 2 }))).toEqual(['server:bad', 'waiting:warn'])      // no internet does not mean signed out
  expect(found(facts({ me: { failed: 401 } }))).toEqual(['session:bad'])
  expect(found(facts({ me: me('read_only') }))).toEqual(['company:bad'])
  expect(found(facts({ me: me('past_due') }))).toEqual([])
  expect(found(facts({ me: me('past_due'), manager: true }))).toEqual(['company:warn'])
  expect(found(facts({ loaded: '0.9' }))).toEqual(['version:warn'])
  expect(found(facts({ loaded: 'unknown' }))).toEqual([])
  expect(found(facts({ loaded: '0.9', till: { pickRegister: false, shift: { got: false }, printer: 'bad' } }))).toEqual(['shift:bad', 'printer:bad', 'version:warn'])
  expect(found(facts({ till: { pickRegister: true, shift: { got: false } } }))).toEqual(['register:bad'])
  expect(judge(facts({ till: { pickRegister: false, shift: { failed: 500 } } })).map((c) => c.id)).not.toContain('shift')
})

test('every result has its words in both languages, and a way out when something is wrong', () => {
  const worst = { server: { failed: 0 }, me: { failed: 401 }, waiting: 1, refused: 1, till: { pickRegister: true, printer: 'bad' as const } }
  const all = [facts(), facts(worst), facts({ loaded: '2', me: me('past_due'), manager: true }), facts({ me: me('read_only'), till: { pickRegister: false, shift: { got: false }, printer: 'ok' } }), facts({ till: { pickRegister: false, shift: { got: true } } })].flatMap(judge)
  for (const l of [ar, en]) for (const c of all) {
    const words = (l.help.c as Record<string, Record<string, string>>)[c.id]
    expect(words[c.level], `${c.id}.${c.level}`).toBeTruthy()
    if (c.level !== 'ok') expect(words[`${c.level}Do`], `${c.id}.${c.level}Do`).toBeTruthy()
  }
})

test('the device is its kind, not the whole browser line', () => {
  expect(deviceName('Mozilla/5.0 (Linux; Android 14; SM-X200) AppleWebKit/537.36 Chrome/130.0 Safari/537.36', 1100, 690)).toBe('Chrome · Android · 1100x690')
  expect(deviceName('Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Version/18.0 Safari/604.1', 390, 844)).toBe('Safari · iPhone · 390x844')
})
