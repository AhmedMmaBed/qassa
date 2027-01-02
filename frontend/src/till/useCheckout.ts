import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState, useSyncExternalStore } from 'react'
import { api, type Invoice } from '../api/client'
import type { Req } from '../components/idempotency'
import { deliver, getVersion, listen, sentList, subscribe, type Sent } from './sent'

export const post = (x: Sent, headers?: Record<string, string>) => api<Invoice>(x.path, { method: 'POST', body: x.body, idempotencyKey: x.key, headers })
export function useSent(place: string) {
  useSyncExternalStore(subscribe, getVersion)
  return sentList(place)
}

/** Paying at the till. Like useSave, but a sale whose answer is lost stays on the device and nothing else can be sold from this
 *  screen until it is settled: <LostAnswer> asks the server again with the same key and the answer comes back here. */
export function useCheckout(place: string, invalidate: string[][], onDone: (inv: Invoice) => void) {
  const qc = useQueryClient()
  const [error, setError] = useState<unknown>(null)
  const waiting = useSent(place).some((x) => !x.parked)
  const finish = (inv: Invoice) => { setError(null); invalidate.forEach((k) => qc.invalidateQueries({ queryKey: k })); onDone(inv) }
  const latest = useRef(finish); latest.current = finish
  useEffect(() => listen(place, { sold: (inv) => latest.current(inv), refused: setError }), [place])
  const saveAsync = async (req: Req & { idempotencyKey: string }, total: string, secret = false) => {
    if (sentList(place).some((x) => !x.parked)) return
    setError(null)
    try {
      const inv = await deliver(place, { key: req.idempotencyKey, path: req.path, body: req.body, at: Date.now(), total }, post, { headers: req.headers, secret })
      if (inv) latest.current(inv)
    } catch (e) { setError(e); throw e }
  }
  const save = (...a: Parameters<typeof saveAsync>) => { saveAsync(...a).catch(() => undefined) }
  return { save, saveAsync, busy: waiting, error, reset: () => setError(null) }
}
