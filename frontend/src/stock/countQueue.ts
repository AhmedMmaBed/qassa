/** Scans made while counting. Each is kept on the device until the server has it, so a weak signal in the store room loses nothing. */
export type Entry = { client_id: string; code?: string; product_id?: number; qty?: string; batch_id?: number; batch_number?: string }
export type Result = { client_id: string; ok: boolean; new?: boolean; code?: string; details?: Record<string, unknown>; line?: CountLine }
export type CountLine = { id: number; product_id: number; sku: string; name_ar: string; name_en: string; batch_id: number | null; batch: string; track_batch: boolean; track_serial: boolean; round: number
  counted: string | null; counted_at: string | null; expected?: string | null; difference?: string | null; moved?: boolean; adjusted?: string | null; value?: string }

const keyOf = (count: number) => `qassa.count.${count}`
export function load(count: number): Entry[] { try { return JSON.parse(localStorage.getItem(keyOf(count)) ?? '[]') as Entry[] } catch { return [] } }
export function store(count: number, rows: Entry[]) { try { if (rows.length) localStorage.setItem(keyOf(count), JSON.stringify(rows)); else localStorage.removeItem(keyOf(count)) } catch { /* private mode: they stay in memory */ } }

/** Sends what waits, in order and in lots; what the server answered is taken off the list. The same entry sent twice counts once. */
export async function flush(waiting: Entry[], send: (lot: Entry[]) => Promise<Result[]>, onLot: (left: Entry[], done: Result[]) => void): Promise<void> {
  let left = waiting
  while (left.length) {
    const lot = left.slice(0, 50)
    const done = await send(lot)
    const ids = new Set(done.map((d) => d.client_id))
    const rest = left.filter((e) => !ids.has(e.client_id))
    if (rest.length === left.length) throw new Error('no progress')
    left = rest
    onLot(left, done)
  }
}
