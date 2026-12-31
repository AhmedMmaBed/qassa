import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import { Icon, nameOf } from '../components/ui'
import { formatKWD } from '../money'
import type { RProduct } from '../pages/Products'
import { either, ProductPick, scanned } from '../stock/common'
import { baseQty, inUnit, pieceCost, plus, unitOf, type Packed } from './buy'

export type Supplier = { id: number; code: string; name: string; phone: string; is_active: boolean; email: string; contact: string; tax_number: string; address: string; credit_days: number | null; credit_limit: string | null; notes: string }
export type Named = { product_id: number; sku: string; name_ar: string; name_en: string; unit: string; track_batch: boolean; track_expiry: boolean; track_serial: boolean }
export type Unit = { id: number; name_ar: string; name_en: string; factor: string; for_purchase: boolean }
export type Want = { product_id: number; sku: string; name_ar: string; name_en: string; unit: string; qty: string }
export type Bill = { id: number; supplier_ref: string; amount: string }
export type Order = {
  id: number; number: string; branch_id: number; branch: string; warehouse_id: number | null; warehouse: string | null; supplier_id: number; supplier: string
  status: 'draft' | 'submitted' | 'approved' | 'partial' | 'received' | 'closed' | 'cancelled'; expected_on: string | null; late: boolean; total: string; at: string
  match: { state: 'none' | 'waiting' | 'different' | 'ok'; ordered: string; received: string; billed: string }
}
type Step = { by: string; at: string } | null
export type FullOrder = Order & {
  discount: string; note: string; reason: string; supplier_phone: string; supplier_email: string; request: { id: number; number: string } | null; rfq: { id: number; number: string } | null
  created: Step; submitted: Step; approved: Step; closed: Step
  lines: (Named & { id: number; units: Unit[]; unit_name: string; unit_factor: string; qty: string; base_qty: string; unit_cost: string; discount: string; net: string; received: string; left: string })[]
  receipts: { id: number; number: string; received_on: string; total: string; bill: Bill | null }[]
}
export const TONE: Record<string, string> = { draft: 'mute', submitted: 'info', approved: 'info', partial: 'warn', received: 'good', closed: 'mute', cancelled: 'mute', requested: 'info', rejected: 'bad', ordered: 'good', open: 'info', awarded: 'good' }

/** A unit cost has six decimals; the last three are shown only when they say something. */
export const costText = (v: string, lang: 'ar' | 'en') => formatKWD(v.replace(/(\.\d{3}\d*?)0+$/, '$1'), lang)

export const useSuppliers = () => useQuery({ queryKey: ['suppliers'], queryFn: () => api<Supplier[]>('/inventory/suppliers') }).data ?? []
/** A supplier's own number. Empty: the system gives the next free one. */
export function SupplierNo({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const { t } = useTranslation()
  return <label className="field">{t('inv2.supNo')}<input className="input" dir="ltr" inputMode="numeric" pattern="[1-9][0-9]{1,5}" maxLength={6} placeholder={t('ret.auto')} title={t('inv2.supNoHelp')} value={value} onChange={(e) => onChange(e.target.value.trim())} />
    <span className="cap muted">{t('inv2.supNoHelp')}</span></label>
}
export function SupplierPick({ value, onChange, label }: { value: string; onChange: (v: string) => void; label?: string }) {
  const { t } = useTranslation()
  const rows = useSuppliers()
  return <label className="field">{label ?? t('inv2.supplier')}<select className="input" value={value} onChange={(e) => onChange(e.target.value)} required><option value="">—</option>
    {rows.filter((s) => s.is_active || String(s.id) === value).map((s) => <option key={s.id} value={s.id}>{s.code} · {s.name}</option>)}</select></label>
}
export const wanted = (p: RProduct, qty = '1'): Want => ({ product_id: p.id, sku: p.sku, name_ar: p.name_ar, name_en: p.name_en, unit: p.unit_name, qty })

/** How many, in which packing, and what one of that packing costs. */
export function PackFields({ line, onChange }: { line: Packed; onChange: (v: Packed) => void }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en', units = line.units.filter((u) => u.for_purchase), u = unitOf(line)
  return <>
    <label className="cap muted">{t('inv2.qty')}<input className="input" dir="ltr" inputMode="decimal" style={{ width: 80 }} value={line.qty} onChange={(e) => onChange({ ...line, qty: e.target.value })} required /></label>
    {units.length > 0 && <label className="cap muted">{t('inv2.unit')}<select className="input" style={{ width: 145 }} value={line.unit_id} onChange={(e) => onChange(inUnit(line, e.target.value))}><option value="">{t('pur.single')}</option>{units.map((x) => <option key={x.id} value={x.id}>{either(x.name_ar, x.name_en, lang)} ×{x.factor}</option>)}</select></label>}
    <label className="cap muted">{u ? t('pur.unitPrice', { u: either(u.name_ar, u.name_en, lang) }) : t('inv2.unitCost')}<input className="input" dir="ltr" inputMode="decimal" placeholder="0.000" style={{ width: 100 }} value={line.unit_cost} onChange={(e) => onChange({ ...line, unit_cost: e.target.value })} required /></label>
  </>
}
/** What the packing comes to in base units, and the cost of one of them. */
export function PackNote({ line }: { line: Packed }) {
  const { t, i18n } = useTranslation()
  if (!unitOf(line)) return null
  const n = baseQty(line), one = pieceCost(line)
  return <div className="cap muted">{n && t('pur.isPieces', { n })}{one && <> · {t('pur.eachCosts', { v: costText(one, i18n.language as 'ar' | 'en') })}</>}</div>
}

/** Products and how many of each, with a button that brings in everything at or under its reorder level. */
export function WantList({ branch, lines, onChange }: { branch: number; lines: Want[]; onChange: (v: Want[]) => void }) {
  const { t, i18n } = useTranslation()
  const low = useQuery({ queryKey: ['reorder', branch], queryFn: () => api<{ id: number; sku: string; name_ar: string; name_en: string; stock: string; reorder_level: string; max_stock: string | null }[]>(`/retail/reorder?branch_id=${branch}`) }).data ?? []
  const missing = low.filter((p) => !lines.some((l) => l.product_id === p.id))
  const fill = () => onChange([...lines, ...missing.map((p) => ({ product_id: p.id, sku: p.sku, name_ar: p.name_ar, name_en: p.name_en, unit: '',
    qty: String(Math.max(1, Math.ceil(Number(p.max_stock ?? Number(p.reorder_level) * 2) - Number(p.stock)))) }))])
  return <>
    <ProductPick branch={branch} onPick={(p, scan) => onChange(lines.some((l) => l.product_id === p.id) ? lines.map((l) => (l.product_id === p.id ? { ...l, qty: plus(l.qty, scanned(scan)) } : l)) : [...lines, wanted(p, scanned(scan))])} />
    {missing.length > 0 && <button type="button" className="btn sm" onClick={fill}><Icon name="alert" />{t('pur.fillLow', { n: missing.length })}</button>}
    <div className="list">{lines.map((l) => <div className="li" key={l.product_id}><span className="grow"><b>{nameOf(l, i18n.language)}</b> <bdi className="cap muted">{l.sku}</bdi></span>
      <input className="input" dir="ltr" inputMode="decimal" style={{ width: 90 }} aria-label={t('inv2.qty')} value={l.qty} onChange={(e) => onChange(lines.map((x) => (x === l ? { ...l, qty: e.target.value } : x)))} />
      <button type="button" className="btn ghost sm danger" aria-label={t('till.remove')} onClick={() => onChange(lines.filter((x) => x !== l))}><Icon name="close" /></button></div>)}</div></>
}
