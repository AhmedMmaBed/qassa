/** How this shop buys and keeps stock (chosen in /buying-settings). Until it is known, the defaults the system always had. */
import { useQuery } from '@tanstack/react-query'
import { api, getTenant } from '../api/client'
import { useFeatures } from '../features'
import type { Warehouse } from './common'

export type Pay = 'later' | 'cash' | 'transfer'
export type BuyingSettings = { costing: 'average' | 'fifo' | 'mixed'; pay_first: Pay; ref_required: boolean; expiry_days: number; count_blind: boolean; base_unit: number | null; reorder_level: string | null; invoice_approval: boolean; cash_limit: string | null; cash_day_limit: string | null }
export const START: BuyingSettings = { costing: 'average', pay_first: 'later', ref_required: false, expiry_days: 30, count_blind: true, base_unit: null, reorder_level: null, invoice_approval: false, cash_limit: null, cash_day_limit: null }

export function useBuyingSettings() {
  const { has } = useFeatures()
  const q = useQuery({ queryKey: ['buying-settings', getTenant()], enabled: has('product_catalogue'), queryFn: () => api<BuyingSettings>('/stock/settings'), staleTime: 300000 })
  return { settings: q.data ?? START, ready: !!q.data, error: q.error }
}

/** Where arriving goods go unless another place is chosen: the branch's receiving warehouse, or '' for the shop floor. */
export const receivingPlace = (rows: Warehouse[] | undefined) => String(rows?.find((w) => w.receives && w.is_active)?.id ?? '')
/** The choices of days for near expiry, with the shop's own among them. */
export const dayChoices = (own: number) => [...new Set([7, 30, 60, 90, 180, own])].sort((a, b) => a - b)
