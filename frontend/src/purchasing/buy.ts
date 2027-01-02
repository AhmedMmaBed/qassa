/** Lines of goods being bought, by the piece or by the carton. Shown amounts only: the server works out what is recorded. */
import { fromFils, safeFils, timesQty } from '../money'
import type { RProduct } from '../pages/Products'
import type { Scan } from '../stock/common'
import type { Unit } from './common'

export type Fresh = { kind: 'retail' | 'supply'; sale_price: string; barcode: string }
export type Packed = { units: Unit[]; unit_id: string; qty: string; unit_cost: string; piece_cost: string }      // piece_cost: the last known price of one piece, '' when not known
export type BuyLine = Packed & { key: string; product?: RProduct; fresh?: Fresh; name_ar: string; name_en: string; sku: string }

export const unitOf = (l: Packed) => l.units.find((u) => String(u.id) === l.unit_id)
/** How many base units the line is. '' while half typed. */
export const baseQty = (l: Packed) => tidy(timesQty(unitOf(l)?.factor ?? '1', l.qty))
export const lineTotal = (l: Packed) => timesQty(l.unit_cost, l.qty, 6)
export const totalOf = (lines: Packed[], tax = '') => fromFils(lines.reduce((s, l) => s + safeFils(lineTotal(l)), safeFils(tax)))
const tidy = (v: string) => (v.includes('.') ? v.replace(/\.?0+$/, '') : v)
export const plus = (a: string, b: string) => tidy(fromFils(safeFils(a) + safeFils(b)))

/** What one piece costs when the carton costs `cost`: six decimals, as the server keeps it. '' for a single piece or a half typed price. */
export function pieceCost(l: Packed): string {
  const u = unitOf(l), m = /^(\d+)(?:\.(\d{0,6}))?$/.exec(l.unit_cost.trim()), factor = safeFils(u?.factor ?? '')
  if (!u || !m || factor <= 0n) return ''
  const micro = BigInt(m[1]) * 1000000n + BigInt((m[2] ?? '').padEnd(6, '0')), one = (micro * 2000n + factor) / (2n * factor)
  return `${one / 1000000n}.${String(one % 1000000n).padStart(6, '0')}`
}

/** The last known piece price for this packing: a carton of 12 at 0.060 a piece is 0.720. */
export const costFor = (piece: string, unit?: Unit) => (piece && unit ? timesQty(piece, unit.factor, 6) : piece)
/** Another packing was chosen. The suggested price follows it. A typed one was for the old packing, so it is cleared: a piece's price
 *  left on a carton would record the goods many times too cheap. */
export function inUnit<T extends Packed>(l: T, unit_id: string): T {
  const to = l.units.find((u) => String(u.id) === unit_id), same = !l.unit_cost.trim() || l.unit_cost === costFor(l.piece_cost, unitOf(l))
  return { ...l, unit_id, unit_cost: same ? costFor(l.piece_cost, to) : '' }
}
/** How a product that was picked or scanned starts on the page: a carton's code is one carton. */
export function packed(p: RProduct, scan?: Scan): Packed {
  const buys = p.units.filter((u) => u.for_purchase), unit = buys.find((u) => u.id === scan?.unit?.id), piece_cost = p.purchase_price ?? ''
  return { units: p.units, unit_id: unit ? String(unit.id) : '', qty: unit ? '1' : scan?.unit?.factor ?? scan?.qty ?? '1', unit_cost: costFor(piece_cost, unit), piece_cost }
}
/** Scanned again in the same packing: one more of it. Another packing of the same product is a line of its own. */
export function addTo(lines: BuyLine[], p: RProduct, scan: Scan | undefined, key: string): BuyLine[] {
  const l = packed(p, scan), at = lines.findIndex((x) => x.product?.id === p.id && x.unit_id === l.unit_id)
  if (at >= 0) return lines.map((x, i) => (i === at ? { ...x, qty: plus(x.qty, l.qty) } : x))
  return [...lines, { ...l, key, product: p, name_ar: p.name_ar, name_en: p.name_en, sku: p.sku }]
}
export const newLine = (key: string, name: string, fresh: Fresh): BuyLine => ({ key, fresh, name_ar: name, name_en: '', sku: fresh.barcode, units: [], unit_id: '', qty: '1', unit_cost: '', piece_cost: '' })
/** A scanned code, as opposed to a name somebody typed. */
export const looksLikeCode = (v: string) => /^[0-9]{6,}$/.test(v.trim())
/** What a supplier's invoice should add up to, in fils. */
export const paperTotal = (lines: (Packed & { discount: string })[], f: { discount: string; delivery: string; tax: string }) =>
  lines.reduce((s, l) => s + safeFils(lineTotal(l)) - safeFils(l.discount), safeFils(f.delivery) + safeFils(f.tax) - safeFils(f.discount))
