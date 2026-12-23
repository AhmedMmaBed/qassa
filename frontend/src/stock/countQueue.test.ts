import { describe, expect, it, vi } from 'vitest'
import { flush, type Entry, type Result } from './countQueue'

const rows = (n: number): Entry[] => Array.from({ length: n }, (_, i) => ({ client_id: `c${i}`, code: String(i) }))
const ok = (lot: Entry[]): Result[] => lot.map((e) => ({ client_id: e.client_id, ok: true, new: true }))

describe('scans waiting to be sent', () => {
  it('go in order and in lots', async () => {
    const send = vi.fn(async (lot: Entry[]) => ok(lot)), left: number[] = []
    await flush(rows(120), send, (l) => left.push(l.length))
    expect(send.mock.calls.map(([l]) => l.length)).toEqual([50, 50, 20])
    expect(send.mock.calls[1][0][0].client_id).toBe('c50')
    expect(left).toEqual([70, 20, 0])
  })
  it('stay when the connection drops half way', async () => {
    let n = 0, left = rows(70)
    await expect(flush(left, async (lot) => { if (n++) throw new Error('network'); return ok(lot) }, (l) => { left = l })).rejects.toThrow('network')
    expect(left.length).toBe(20)
  })
  it('a refused scan is answered, not sent again', async () => {
    const seen: Result[] = []
    await flush(rows(1), async (lot) => [{ client_id: lot[0].client_id, ok: false, code: 'barcode_unknown' }], (_, d) => seen.push(...d))
    expect(seen[0].code).toBe('barcode_unknown')
  })
  it('never loops when the server answers nothing', async () => {
    await expect(flush(rows(1), async () => [], () => undefined)).rejects.toThrow()
  })
})
