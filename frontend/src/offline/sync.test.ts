import { beforeEach, expect, it, vi } from 'vitest'

type Sale = { payload: { uuid: string; seq: number }; signature: string; tenant: number }
const kept = new Map<string, Sale>()
const sent: number[][] = []
let server: (seqs: number[]) => { uuid: string; status?: string; rejected?: string }[]

vi.mock('./store', async (orig) => ({
  ...(await orig<object>()),
  kvGet: async () => ({ id: 7, tenant: 1, secret: 's' }),
  salesAll: async () => [...kept.values()],
  saleDel: async (uuid: string) => { kept.delete(uuid) },
}))
vi.mock('../api/client', async (orig) => ({
  ...(await orig<object>()),
  api: async (_: string, o: { body: { sales: Sale[] } }) => {
    const seqs = o.body.sales.map((s) => s.payload.seq)
    sent.push(seqs)
    return { results: server(seqs) }
  },
}))
const { syncNow } = await import('./engine')
const synced = (seqs: number[]) => seqs.map((n) => ({ uuid: `u${n}`, status: 'synced' }))

beforeEach(() => {
  kept.clear(); sent.length = 0
  for (let n = 120; n > 0; n--) kept.set(`u${n}`, { payload: { uuid: `u${n}`, seq: n }, signature: '', tenant: 1 })
})

it('sends what was not taken again before anything newer', async () => {
  const taken: number[] = []
  server = (seqs) => { const part = seqs.slice(0, 20); taken.push(...part); return synced(part) }
  const r = await syncNow(1)
  expect(taken).toEqual(Array.from({ length: 120 }, (_, i) => i + 1))
  expect([r.sent, r.left, sent[1][0]]).toEqual([120, 0, 21])
})

it('stops when nothing is taken, and keeps everything', async () => {
  server = () => []
  const r = await syncNow(1)
  expect([sent.length, r.sent, r.left]).toEqual([1, 0, 120])
})

it('a refused receipt stays in the browser and does not hold the others', async () => {
  server = (seqs) => seqs.map((n) => (n === 3 ? { uuid: 'u3', rejected: 'offline_time_invalid' } : { uuid: `u${n}`, status: 'synced' }))
  const r = await syncNow(1)
  expect([sent.length, r.sent, r.rejected, r.left]).toEqual([3, 119, 1, 1])
})

it('one sale that is still being decided does not hold the others', async () => {
  server = (seqs) => synced(seqs.filter((n) => n !== 3))
  const r = await syncNow(1)
  expect([r.sent, r.left, sent.at(-1)]).toEqual([119, 1, [3]])
})
