/** Tells the customer's screen what is on the counter: a second window of this browser at once, and other screens through the server.
 *  Only names, quantities and money go out. Who the customer or the cashier is never does. */
import { useQuery } from '@tanstack/react-query'
import { useEffect, useRef } from 'react'
import { api } from '../api/client'
import { useAuth } from '../auth'
import { useBranch } from '../branch'
import { useFeatures } from '../features'

export type Shown = { status: 'idle' | 'cart' | 'paid'; lines: { name: string; qty: string; unit: string; price: string; total: string }[]; offers: { name: string; amount: string }[]
  subtotal: string; discount: string; total: string; paid: string; change: string }
export const NOTHING: Shown = { status: 'idle', lines: [], offers: [], subtotal: '0.000', discount: '0.000', total: '0.000', paid: '0.000', change: '0.000' }
export type Display = { id: number; branch: number; register: number | null; name: string; last_seen_at: string | null }
export const channel = (tenant: number, branch: number) => `qassa.display.${tenant}.${branch}`

export function useDisplay(shown: Shown, online = true) {
  const { membership } = useAuth()
  const { branch } = useBranch()
  const { has } = useFeatures(branch?.id)
  const on = has('customer_display') && !!branch && !!membership
  const screens = useQuery({ queryKey: ['displays'], enabled: on && online, staleTime: 300000, retry: false, queryFn: () => api<Display[]>('/pos/displays') })
  const remote = online && (screens.data ?? []).some((d) => d.branch === branch?.id)
  const text = JSON.stringify(shown)
  const now = useRef(text); now.current = text
  useEffect(() => {
    if (!on || typeof BroadcastChannel === 'undefined') return
    const c = new BroadcastChannel(channel(membership.tenant_id, branch.id))
    const say = () => c.postMessage({ shop: membership.tenant_name, branch_ar: branch.name_ar, branch_en: branch.name_en, state: JSON.parse(now.current) })
    c.onmessage = (e) => { if (e.data === 'hello') say() }       // a screen that has just opened
    say()
    return () => c.close()
  }, [on, membership, branch, text])
  useEffect(() => {
    if (!on || !remote || !branch) return
    const h = window.setTimeout(() => { api('/pos/display-state', { method: 'POST', body: { branch_id: branch.id, ...(JSON.parse(text) as Shown) } }).catch(() => undefined) }, 250)
    return () => window.clearTimeout(h)
  }, [on, remote, branch, text])
}
