import { beforeEach, expect, test, vi } from 'vitest'
import { ApiError, type Invoice } from '../api/client'
import { deliver, dismiss, noAnswer, park, read, refused, sentList, type Sent } from './sent'

const disk = new Map<string, string>()
beforeEach(() => { disk.clear(); vi.stubGlobal('localStorage', { getItem: (k: string) => disk.get(k) ?? null, setItem: (k: string, v: string) => disk.set(k, v), removeItem: (k: string) => disk.delete(k) }) })
const sale = (key: string): Sent => ({ key, path: '/pos/checkout', body: { lines: [1] }, at: 1, total: '2.500' })
const inv = { id: 7 } as Invoice
const lost = () => Promise.reject(new ApiError(0, 'network'))

test('a lost answer keeps the sale, and asking again sends the same key and body', async () => {
  expect(await deliver('a', sale('k1'), lost, {})).toBeUndefined()
  expect(read(disk.get('a')!)).toEqual([sale('k1')])
  const post = vi.fn((_: Sent) => Promise.resolve(inv))
  expect(await deliver('a', sentList('a')[0], post)).toBe(inv)
  expect(post.mock.calls[0][0]).toEqual(sale('k1'))
  expect(sentList('a')).toEqual([])
})
test('it is written down before it is sent', async () => {
  let seen = ''
  await deliver('b', sale('k2'), () => { seen = disk.get('b') ?? ''; return Promise.resolve(inv) }, {})
  expect(read(seen)).toHaveLength(1)
})
test('a refusal frees the cart; one at the door does not settle a sale sent before', async () => {
  await expect(deliver('c', sale('k3'), () => Promise.reject(new ApiError(422, 'no_open_session')), {})).rejects.toThrow()
  expect(sentList('c')).toEqual([])
  await deliver('c', sale('k4'), lost, {})
  for (const e of [new ApiError(401, 'not_authenticated'), new ApiError(429, 'throttled'), new ApiError(409, 'idempotency_in_progress'), new ApiError(502, 'x')])
    expect(await deliver('c', sentList('c')[0], () => Promise.reject(e))).toBeUndefined()
  expect(sentList('c')).toHaveLength(1)
})
test('a sale put aside and then refused stays until it was read', async () => {
  await deliver('d', sale('k5'), lost, {})
  park('d', sentList('d')[0])
  dismiss('d', sentList('d')[0])
  expect(sentList('d')).toHaveLength(1)
  await expect(deliver('d', sentList('d')[0], () => Promise.reject(new ApiError(422, 'insufficient_stock')))).rejects.toThrow()
  expect(sentList('d')[0].error).toBe('insufficient_stock')
  dismiss('d', sentList('d')[0])
  expect(sentList('d')).toEqual([])
})
test('a gift card sale is never written on the device', async () => {
  await deliver('e', sale('k6'), lost, { secret: true })
  expect(disk.size).toBe(0)
  expect(sentList('e')).toHaveLength(1)
})
test('which answers say what', () => {
  expect(noAnswer(new TypeError('x'))).toBe(true)
  expect(refused(new ApiError(422, 'idempotency_key_mismatch'))).toBe(false)
  expect(refused(new ApiError(422, 'price_changed'))).toBe(true)
})
