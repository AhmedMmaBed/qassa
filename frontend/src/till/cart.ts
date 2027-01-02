/** The retail cart. Prices and totals always come from the server's quote; this only holds what was asked for. */
import { fromFils, toFils } from '../money'
import type { RProduct } from '../pages/Products'

export type CartProduct = Pick<RProduct, 'id' | 'sku' | 'name_ar' | 'name_en' | 'sale_price' | 'open_price' | 'image_url' | 'decimals' | 'unit_name' | 'unit_name_en' | 'units' | 'stock' | 'stocked' | 'attributes' | 'type' | 'track_serial'>
export type CartLine = { key: string; product: CartProduct; unit_id: number | null; qty: string; discount: string; unit_price?: string; override_price?: string; barcode?: string; serials?: string[] }
export type Payment = { key: string; method: string; amount: string | null; reference: string }     // amount null: whatever is left
export type Totals = { paid: bigint; left: bigint; change: bigint }

const safe = (v: string | null | undefined) => { try { return toFils(v ?? '') } catch { return 0n } }
/** "2", "1.250": quantities have three decimals like money, so the same exact arithmetic serves. */
export const trimQty = (v: string) => (v.includes('.') ? v.replace(/\.?0+$/, '') : v)
export const addQty = (a: string, b: string) => trimQty(fromFils(safe(a) + safe(b)))
export const goodQty = (v: string, decimals: number) => new RegExp(decimals > 0 ? `^\\d{1,9}(\\.\\d{1,${decimals}})?$` : '^\\d{1,9}$').test(v) && safe(v) > 0n

const slim = (p: RProduct | CartProduct): CartProduct => ({ id: p.id, sku: p.sku, name_ar: p.name_ar, name_en: p.name_en, sale_price: p.sale_price, open_price: p.open_price, image_url: p.image_url,
  decimals: p.decimals, unit_name: p.unit_name, unit_name_en: p.unit_name_en, units: p.units, stock: p.stock, stocked: p.stocked, attributes: p.attributes, type: p.type, track_serial: p.track_serial })

/** The same product in the same unit raises its quantity. A price label from a scale, a typed price or an open price stays its own line. */
export function addProduct(lines: CartLine[], p: RProduct | CartProduct, o: { unit_id?: number | null; qty?: string; label?: string; serial?: string } = {}, key: string = crypto.randomUUID()): CartLine[] {
  const unit_id = o.unit_id ?? null
  const qty = trimQty(o.qty ?? '1')
  const same = !o.label && !p.open_price ? lines.find((l) => l.product.id === p.id && l.unit_id === unit_id && !l.barcode && l.override_price === undefined) : undefined
  if (p.track_serial) {        // sold piece by piece: the quantity is the number of pieces scanned
    const mine = o.serial ? [o.serial] : []
    if (same) return lines.map((l) => (l === same ? withSerials(l, [...new Set([...(l.serials ?? []), ...mine])]) : l))
    return [...lines, { key, product: slim(p), unit_id, qty: '1', discount: '', serials: mine, ...(p.open_price ? { unit_price: '' } : {}) }]
  }
  if (same) return lines.map((l) => (l === same ? { ...l, qty: addQty(l.qty, qty) } : l))
  return [...lines, { key, product: slim(p), unit_id, qty, discount: '', ...(p.open_price ? { unit_price: '' } : {}), ...(o.label ? { barcode: o.label } : {}) }]
}

export const withSerials = (l: CartLine, serials: string[]): CartLine => ({ ...l, serials, ...(l.product.track_serial && !l.unit_id ? { qty: String(Math.max(serials.length, 1)) } : {}) })
/** Pieces still to be named before the line can be sold. A held cart from before tracking has none yet. */
export const piecesMissing = (l: CartLine) => { if (!l.product.track_serial) return 0; const f = l.unit_id ? Number(l.product.units.find((u) => u.id === l.unit_id)?.factor ?? 1) : 1; return Number(l.qty) * f - (l.serials?.length ?? 0) }

export const lineBody = (l: CartLine) => ({ product_id: l.product.id, unit_id: l.unit_id, qty: l.qty, discount: l.discount || '0', ...(l.barcode ? { barcode: l.barcode } : {}), ...(l.serials?.length ? { serials: l.serials } : {}),
  ...(l.unit_price !== undefined ? { unit_price: l.unit_price || null } : {}), ...(l.override_price ? { override_price: l.override_price } : {}) })

export const lineReady = (l: CartLine) => goodQty(l.qty, l.unit_id ? l.product.units.find((u) => u.id === l.unit_id)?.decimals ?? 0 : l.product.decimals)
  && (l.unit_price === undefined || safe(l.unit_price) > 0n) && (l.override_price === undefined || safe(l.override_price) > 0n)

/** What each payment row comes to, in fils; the row without an amount takes the rest. "credit" is money not paid yet. */
/** Typed, and not an amount that can be paid: a word, a minus, a fourth decimal. Empty is simply not typed yet. */
export const badAmount = (v: string | null) => { if (!v?.trim()) return false; try { return toFils(v) < 0n } catch { return true } }

export function settle(pays: Payment[], total: bigint): (Payment & { fils: bigint })[] {
  const fixed = pays.reduce((a, p) => a + (p.amount === null ? 0n : safe(p.amount)), 0n)
  // with one that cannot be read, nobody knows what is left: the other method must not fill itself in
  const rest = total > fixed && !pays.some((p) => badAmount(p.amount)) ? total - fixed : 0n
  let given = false
  return pays.map((p) => { if (p.amount !== null) return { ...p, fils: safe(p.amount) }; const fils = given ? 0n : rest; given = true; return { ...p, fils } })
}

export function paymentsBody(pays: Payment[], total: bigint) {
  return settle(pays, total).filter((p) => p.fils > 0n && p.method !== 'credit').map((p) => ({
    ...(p.method.startsWith('custom:') ? { method: 'custom', method_id: Number(p.method.slice(7)) } : { method: p.method }), amount: fromFils(p.fils), reference: p.reference.trim() }))
}

/** Settled when the rows come to exactly the total. */
export const balanced = (pays: Payment[], total: bigint) => !pays.some((p) => badAmount(p.amount)) && settle(pays, total).reduce((a, p) => a + p.fils, 0n) === total

export type Action = 'scan' | 'customer' | 'hold' | 'held' | 'invoices' | 'pay' | 'cash' | 'knet' | 'removeLast' | 'clear'
export const DEFAULT_KEYS: Record<Action, string> = { scan: 'F2', customer: 'F3', hold: 'F4', held: 'F6', invoices: 'F7', cash: 'F8', knet: 'F9', pay: 'F10', removeLast: 'Ctrl+Backspace', clear: 'Ctrl+Delete' }
const KEYS = 'qassa.till.keys'

export function loadKeys(): Record<Action, string> {
  try { return { ...DEFAULT_KEYS, ...(JSON.parse(localStorage.getItem(KEYS) ?? '{}') as Partial<Record<Action, string>>) } } catch { return DEFAULT_KEYS }
}
export const saveKeys = (k: Record<Action, string>) => { try { localStorage.setItem(KEYS, JSON.stringify(k)) } catch { /* private mode */ } }
export function keyName(e: { key: string; ctrlKey: boolean; altKey: boolean; metaKey: boolean; shiftKey: boolean }): string {
  if (['Control', 'Alt', 'Shift', 'Meta'].includes(e.key)) return ''
  return [e.ctrlKey || e.metaKey ? 'Ctrl' : '', e.altKey ? 'Alt' : '', e.shiftKey && e.key.length > 1 ? 'Shift' : '', e.key.length === 1 ? e.key.toUpperCase() : e.key].filter(Boolean).join('+')
}
/** Keys a cashier needs for typing cannot be shortcuts. */
export const allowedKey = (k: string) => /^F\d{1,2}$/.test(k) || /^(Ctrl|Alt)\+/.test(k)
