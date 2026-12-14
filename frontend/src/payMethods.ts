// The salon's own payment methods (Tabby, Deema, a delivery app…) and how every screen names a payment.
import { useQuery } from '@tanstack/react-query'
import type { TFunction } from 'i18next'
import { api, getTenant } from './api/client'

export type PayMethod = { id: number; name_ar: string; name_en: string; needs_reference: boolean; is_active: boolean; sort: number }

export const usePayMethods = (enabled = true) =>
  useQuery({ queryKey: ['payment-methods', getTenant()], enabled, staleTime: 120000, queryFn: () => api<PayMethod[]>('/pos/payment-methods') })

/** A payment / report row: built-in methods are translated, the salon's own carry their name. */
export function methodLabel(row: { method: string; name_ar?: string; name_en?: string }, t: TFunction, lang: string): string {
  if (row.name_ar) return (lang === 'en' && row.name_en) || row.name_ar
  return t(`pos.m.${row.method}`)
}
