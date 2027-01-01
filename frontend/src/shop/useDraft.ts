import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../api/client'
import type { Draft } from './design'

export type Kept = Draft & { revision: number; changed: boolean }

/** The draft on the screen, saved by itself a moment after each change, one save at a time. `saves` counts them: the preview looks again. */
export function useDraft(first: Kept) {
  const [draft, show] = useState<Draft>(first)
  const [state, setState] = useState<{ busy: boolean; waiting: boolean; changed: boolean; saves: number; error: unknown }>({ busy: false, waiting: false, changed: first.changed, saves: 0, error: null })
  const now = useRef<Draft>(first)
  const revision = useRef(first.revision)
  const dirty = useRef(false)
  const running = useRef<Promise<void> | null>(null)
  const timer = useRef(0)

  /** Resolves when everything typed is saved; rejects with the reason when it is not. */
  const flush = useCallback(async (): Promise<void> => {
    window.clearTimeout(timer.current)
    while (running.current) await running.current.catch(() => undefined)
    if (!dirty.current) return
    dirty.current = false
    setState((s) => ({ ...s, busy: true, error: null }))
    const { theme, look, options, sections } = now.current
    running.current = api<Kept>('/shop/design', { method: 'PUT', body: { theme, look, options, sections, revision: revision.current } }).then((r) => {
      revision.current = r.revision
      setState((s) => ({ ...s, busy: false, waiting: dirty.current, changed: true, saves: s.saves + 1 }))
    }, (error) => {
      dirty.current = true
      setState((s) => ({ ...s, busy: false, waiting: true, error }))
      throw error
    }).finally(() => { running.current = null })
    await running.current
    if (dirty.current) await flush()
  }, [])

  const change = useCallback((d: Draft) => {
    now.current = d
    dirty.current = true
    show(d)
    setState((s) => ({ ...s, waiting: true }))
    window.clearTimeout(timer.current)
    timer.current = window.setTimeout(() => { flush().catch(() => undefined) }, 700)
  }, [flush])

  /** What the server answered to publishing, going back or discarding takes the place of everything here. */
  const replace = useCallback((r: Kept) => {
    window.clearTimeout(timer.current)
    now.current = r
    revision.current = r.revision
    dirty.current = false
    show(r)
    setState((s) => ({ busy: false, waiting: false, changed: r.changed, saves: s.saves + 1, error: null }))
  }, [])

  useEffect(() => {
    const stay = (e: BeforeUnloadEvent) => { if (dirty.current || running.current) e.preventDefault() }
    window.addEventListener('beforeunload', stay)
    return () => { window.removeEventListener('beforeunload', stay); flush().catch(() => undefined) }      // leaving the screen keeps the last change
  }, [flush])

  return { draft, change, flush, replace, revision, ...state }
}
