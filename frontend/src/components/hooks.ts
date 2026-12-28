import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useRef, useState } from 'react'
import { api, ApiError } from '../api/client'
import { nextKey, signature, type Req, type Unanswered } from './idempotency'

/** A save action: keeps the last error for <ErrorText>, refreshes the given queries on success.
 *  Call reset() when a dialog opens: it also ends the previous submission (see idempotency.ts). */
export function useSave<T>(invalidate: (string | number)[][], onDone?: (r: T) => void) {
  const qc = useQueryClient()
  const [error, setError] = useState<unknown>(null)
  const unanswered = useRef<Unanswered | null>(null)
  const refresh = () => invalidate.forEach((k) => qc.invalidateQueries({ queryKey: k }))
  const m = useMutation({
    mutationFn: async (req: Req) => {
      const key = nextKey(req, unanswered.current)
      try {
        const r = await api<T>(req.path, { method: req.method ?? 'POST', body: req.body, idempotencyKey: key, headers: req.headers })
        unanswered.current = null
        return r
      } catch (e) {
        // no answer: the server may have saved it, so remember the key; an answer of any kind settles it
        unanswered.current = e instanceof ApiError && e.status > 0 && e.status < 500 ? null : { sig: signature(req), key, closed: false }
        throw e
      }
    },
    onMutate: () => setError(null),
    onError: (e) => { setError(e); if (unanswered.current) refresh() },
    onSuccess: (r) => { refresh(); onDone?.(r) },
  })
  const reset = () => { setError(null); if (unanswered.current) unanswered.current.closed = true }
  return { save: m.mutate, saveAsync: m.mutateAsync, busy: m.isPending, error, reset }
}
