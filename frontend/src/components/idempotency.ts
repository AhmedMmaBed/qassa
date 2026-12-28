export type Req = { path: string; method?: string; body?: unknown; idempotencyKey?: string; headers?: Record<string, string> }
/** A submission whose answer never arrived; `closed` once its dialog was opened again. */
export type Unanswered = { sig: string; key: string; closed: boolean }

export const signature = (r: Req) => JSON.stringify([r.method ?? 'POST', r.path, r.body ?? null])

/** The Idempotency-Key for a submission. The same request again after a lost answer keeps its key, so the server replays
 *  it instead of saving twice. A different request keeps the caller's key while the same dialog is open (the server then
 *  refuses the change, because the first one may be saved) and gets a new key once the dialog was opened again. */
export function nextKey(req: Req, last: Unanswered | null): string {
  if (last && last.sig === signature(req)) return last.key
  if (req.idempotencyKey && !(last?.closed && last.key === req.idempotencyKey)) return req.idempotencyKey
  return crypto.randomUUID()
}
