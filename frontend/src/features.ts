/** What the company (or the branch being worked in) can use. A hint for the screens; the server checks every request. */
import { useQuery } from '@tanstack/react-query'
import { api, getTenant } from './api/client'
import { useAuth } from './auth'

export type PosMode = 'salon' | 'fast' | 'touch' | 'fashion' | 'electronics' | 'wholesale'
export type FeatureInfo = { activity: { code: string; name_ar: string; name_en: string } | null; pos_mode: PosMode; features: string[]; cash_rules?: import('./cashLimit').CashRule[] }

export function useFeatures(branchId?: number) {
  const { membership } = useAuth()
  const q = useQuery({
    queryKey: ['features', getTenant(), branchId ?? 0], staleTime: 60_000, enabled: !!membership,
    queryFn: () => api<FeatureInfo>(`/features${branchId ? `?branch_id=${branchId}` : ''}`),
  })
  // Until it answers (or offline): the company's own list, so menus do not jump.
  const list = q.data?.features ?? membership?.features
  return { has: (code: string) => (list ? list.includes(code) : false), mode: q.data?.pos_mode ?? 'salon', ready: !q.isPending, activity: q.data?.activity ?? null, cashRules: q.data?.cash_rules }
}
