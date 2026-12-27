/** The shop till without internet: prices, scans, offers and totals from the saved snapshot, by the server's own rules
 *  (inventory/services/pricing.py, barcodes.py, loyalty/services/promotions.py). The server checks every receipt again. */
import { fromFils, toFils } from '../money'
import type { RProduct } from '../pages/Products'
import type { CartLine } from '../till/cart'
import { trimQty } from '../till/cart'
import { benefits, type Bundle } from './engine'

type Step = [string, string, 1?]                    // from this quantity, price, 1 = a special price
type Prices = Record<string, Step[]>                // '' = the product's own unit, otherwise the packing's id
export type ShopProduct = {
  id: number; sku: string; name_ar: string; name_en: string; type: string; open_price: boolean; category: number | null; brand: number | null; parent: number | null
  fav: boolean; plu: string; tax: string; stocked: boolean; stock: string | null; unit_name: string; unit_name_en: string; decimals: number; floor: string | null; max_disc: string | null
  units: { id: number; name_ar: string; name_en: string; factor: string; decimals: number }[]
  codes: [string, number | null][]; prices: Prices; group_prices?: Record<string, Prices>; serial?: boolean; restricted?: boolean
}
type Row = { p: number | null; c: number | null; b: number | null }
export type ShopOffer = { id: number; name_ar: string; name_en: string; kind: 'percent' | 'amount' | 'price'; value: string; priority: number; from: string | null; to: string | null
  days: number[]; t_from: string | null; t_to: string | null; special: boolean; under: boolean; in: Row[]; out: Row[] }
export type Shop = {
  products: ShopProduct[]; categories: { id: number; parent: number | null; name_ar: string; name_en: string }[]
  scales: { prefix: string; item: number; value: number; decimals: number; holds: 'weight' | 'price' }[]
  offers: ShopOffer[]; offers_online_only: { name_ar: string; name_en: string }[]
  methods: { id: number; name_ar: string; name_en: string; needs_reference: boolean }[]
  tax: { number: string; default: string; rates: Record<string, string> } | null
}

const safe = (v: string | undefined | null) => { try { return toFils(v ?? '') } catch { return 0n } }
const half = (a: bigint, b: bigint) => (a * 2n + b) / (2n * b)              // half-up, for amounts that are not negative
const up = (a: bigint, b: bigint) => (a + b - 1n) / b

// ---------- finding a product ----------
export type Index = { byId: Map<number, ShopProduct>; byCode: Map<string, [ShopProduct, number | null]>; bySku: Map<string, ShopProduct>; byPlu: Map<string, ShopProduct>; parents: Map<number, number | null> }
export function index(s: Shop): Index {
  const x: Index = { byId: new Map(), byCode: new Map(), bySku: new Map(), byPlu: new Map(), parents: new Map(s.categories.map((c) => [c.id, c.parent])) }
  for (const p of s.products) {
    x.byId.set(p.id, p)
    for (const [code, unit] of p.codes) x.byCode.set(code, [p, unit])
    if (p.sku) x.bySku.set(p.sku.toLowerCase(), p)
    if (p.plu) x.byPlu.set(p.plu, p)
  }
  return x
}

export function checkDigit(body: string): string {
  let sum = 0
  for (let i = 0; i < body.length; i++) sum += Number(body[body.length - 1 - i]) * (i % 2 === 0 ? 3 : 1)
  return String((10 - (sum % 10)) % 10)
}
export const validGs1 = (code: string) => /^\d+$/.test(code) && [8, 12, 13].includes(code.length) && checkDigit(code.slice(0, -1)) === code.slice(-1)

export type Scan = { product: ShopProduct; unit_id: number | null; qty: string | null; label: string | null }
/** What a scanned code means, or null. A scale label gives the weight, or its printed price. */
export function scan(s: Shop, x: Index, raw: string): Scan | null {
  const code = raw.trim()
  const tries = [code]
  if (code.length === 13 && code[0] === '0' && validGs1(code)) tries.push(code.slice(1))
  else if (code.length === 12 && validGs1(code)) tries.push('0' + code)
  for (const c of tries) { const hit = x.byCode.get(c); if (hit) return { product: hit[0], unit_id: hit[1], qty: null, label: null } }
  if (code.length === 13 && validGs1(code)) for (const f of s.scales) {
    const end = f.prefix.length + f.item
    if (!code.startsWith(f.prefix) || end + f.value !== 12) continue
    const plu = code.slice(f.prefix.length, end)
    const p = x.byPlu.get(plu) ?? x.byPlu.get(plu.replace(/^0+/, ''))
    if (!p) continue
    const value = BigInt(code.slice(end, 12)) * 10n ** BigInt(3 - f.decimals)
    if (value <= 0n) return null
    return f.holds === 'weight' ? { product: p, unit_id: null, qty: trimQty(fromFils(value)), label: null } : { product: p, unit_id: null, qty: null, label: code }
  }
  const p = x.bySku.get(code.toLowerCase())
  return p ? { product: p, unit_id: null, qty: null, label: null } : null
}

export function search(s: Shop, term: string, max = 24): ShopProduct[] {
  const words = term.trim().toLowerCase().split(/\s+/).filter(Boolean)
  const out: ShopProduct[] = []
  for (const p of s.products) {
    const text = `${p.name_ar} ${p.name_en} ${p.sku}`.toLowerCase()
    if (words.every((w) => text.includes(w))) { out.push(p); if (out.length >= max) break }
  }
  return out
}

// ---------- prices ----------
export function priceOf(p: ShopProduct, qty: bigint, unit: number | null, group?: number | null): { price: bigint; special: boolean } | null {
  const key = String(unit ?? '')
  const steps = (group ? p.group_prices?.[group]?.[key] : undefined) ?? p.prices[key]
  if (!steps?.length) return null
  let hit = steps[0]
  for (const s of steps) if (toFils(s[0]) <= qty) hit = s
  return { price: toFils(hit[1]), special: hit[2] === 1 }
}

/** The cart keeps one shape online and offline, so a cart begun with internet goes on without it. */
export function cartProduct(p: ShopProduct): RProduct {
  return { id: p.id, sku: p.sku, name_ar: p.name_ar, name_en: p.name_en, type: p.type, kind: 'retail', parent: p.parent, attributes: {}, category: p.category, category_name: '', category_name_en: '', brand: p.brand, brand_name: '',
    base_unit: null, unit_name: p.unit_name, unit_name_en: p.unit_name_en, decimals: p.decimals, sale_price: p.prices['']?.[0]?.[1] ?? null, open_price: p.open_price, is_active: true, stocked: p.stocked, stock: p.stock,
    reorder_level: null, image_url: '', barcodes: [], variant_count: 0, track_batch: false, track_serial: !!p.serial,
    units: p.units.map((u) => ({ id: u.id, unit: 0, name_ar: u.name_ar, name_en: u.name_en, factor: u.factor, decimals: u.decimals, price: p.prices[String(u.id)]?.[0]?.[1] ?? null, for_sale: true, for_purchase: false })) }
}

// ---------- offers ----------
/** Whether the offer is open at this moment, by the clock on the shop's wall. A window past midnight still belongs to the evening before. */
export function isOpen(o: ShopOffer, now: Date): boolean {
  const f = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Kuwait', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' })
  const part = Object.fromEntries(f.formatToParts(now).map((x) => [x.type, x.value]))
  const time = `${part.hour}:${part.minute}`
  let day = new Date(`${part.year}-${part.month}-${part.day}T00:00:00Z`)
  if (o.t_from && o.t_to) {
    if (o.t_from <= o.t_to) { if (!(o.t_from <= time && time < o.t_to)) return false }
    else if (time < o.t_to) day = new Date(day.getTime() - 86400000)
    else if (time < o.t_from) return false
  }
  const iso = day.toISOString().slice(0, 10)
  return (!o.from || o.from <= iso) && (!o.to || iso <= o.to) && (!o.days.length || o.days.includes((day.getUTCDay() + 6) % 7))
}

type Item = { i: number; p: ShopProduct; qty: bigint; factor: bigint; net: bigint; room: bigint | null; special: boolean; cats: number[] }
const matches = (rows: Row[], it: Item) => rows.some((r) => (r.p !== null && (r.p === it.p.id || r.p === it.p.parent)) || (r.c !== null && it.cats.includes(r.c)) || (r.b !== null && r.b === it.p.brand))

/** Offers that share no piece with another: the best of the highest priority first, each taking its lines whole. */
function giveOffers(offers: ShopOffer[], items: Item[]): Map<number, { offer: ShopOffer; amount: bigint }> {
  const got = new Map<number, { offer: ShopOffer; amount: bigint }>()
  let waiting = [...offers]
  while (waiting.length) {
    const top = Math.max(...waiting.map((o) => o.priority))
    const tried = waiting.filter((o) => o.priority === top).map((o) => ({ o, plan: plan(o, items.filter((it) => !got.has(it.i))) })).filter((x) => x.plan.some(([, a]) => a > 0n))
    if (!tried.length) { waiting = waiting.filter((o) => o.priority !== top); continue }
    const worth = (x: (typeof tried)[number]) => x.plan.reduce((a, [, v]) => a + v, 0n)
    const best = tried.reduce((a, b) => (worth(b) > worth(a) || (worth(b) === worth(a) && b.o.id < a.o.id) ? b : a))
    waiting = waiting.filter((o) => o !== best.o)
    for (const [it, amount] of best.plan) got.set(it.i, { offer: best.o, amount })      // taken even when its share is zero
  }
  return got
}

function plan(o: ShopOffer, items: Item[]): [Item, bigint][] {
  const mine = items.filter((it) => it.net > 0n && (o.special || !it.special) && !matches(o.out, it) && (!o.in.length || matches(o.in, it)))
    // "this price": only what costs more than it
    .filter((it) => o.kind !== 'price' || it.net * 1000000n > safe(o.value) * it.factor * it.qty)
  if (!mine.length) return []
  // exact, in fils x 1,000,000, rounded once at the end like the server
  const flat = (it: Item) => safe(o.value) * it.factor * it.qty
  const exact = mine.reduce((a, it) => a + (o.kind === 'percent' ? it.net * safe(o.value) * 10n : o.kind === 'amount' ? (flat(it) < it.net * 1000000n ? flat(it) : it.net * 1000000n) : it.net * 1000000n - flat(it)), 0n)
  const shares = allocate(half(exact, 1000000n), mine.map((it) => it.net))
  return mine.map((it, n) => {
    let v = shares[n] < it.net ? shares[n] : it.net
    if (!o.under && it.room !== null && v > it.room) v = it.room
    return [it, v > 0n ? v : 0n]
  })
}

export function allocate(total: bigint, weights: bigint[]): bigint[] {
  const sum = weights.reduce((a, w) => a + w, 0n)
  let run = 0n, done = 0n
  return weights.map((w, i) => {        // cumulative, like core/money.allocate: no share is below zero or above its line
    run += w
    const upto = i === weights.length - 1 || sum === 0n ? total : total * run / sum
    const part = upto - done
    done = upto
    return part
  })
}

// ---------- the bill ----------
export type BillLine = { key: string; product: ShopProduct | undefined; unit: string; qty: string; price: bigint; gross: bigint; manual: bigint; offer: { offer: ShopOffer; amount: bigint } | null; label: bigint; total: bigint; tax: bigint; special: boolean; problem: string }
export type Bill = { lines: BillLine[]; subtotal: bigint; discount: bigint; coupon: bigint; points: number; pointsDisc: bigint; total: bigint; tax: bigint | null; problems: string[] }

export function bill(cart: CartLine[], b: Bundle, x: Index, o: { group?: number | null; coupon: string; points: number; customerPoints: number; boss: boolean; now?: Date }): Bill {
  const shop = b.retail!
  const limit = safe(b.discount_limit_percent)
  const problems: string[] = []
  const lines: BillLine[] = cart.map((l) => {
    const p = x.byId.get(l.product.id)
    const u = l.unit_id ? p?.units.find((y) => y.id === l.unit_id) : undefined
    const line: BillLine = { key: l.key, product: p, unit: u?.name_ar ?? '', qty: l.qty, price: 0n, gross: 0n, manual: 0n, offer: null, label: 0n, total: 0n, tax: 0n, special: false, problem: '' }
    if (!p || (l.unit_id && !u)) return { ...line, problem: 'product_unknown' }
    if (p.restricted) return { ...line, problem: 'offline_restricted' }
    if (p.serial || l.serials?.length) return { ...line, problem: 'offline_serial' }
    if (l.override_price !== undefined) return { ...line, problem: 'offline_price_change' }
    const got = p.open_price ? { price: safe(l.unit_price), special: false } : priceOf(p, safe(l.qty), l.unit_id, o.group)
    if (!got || got.price <= 0n) return { ...line, problem: 'price_required' }
    let qty = safe(l.qty)
    let printed: bigint | null = null
    if (l.barcode) {              // the scale printed the total: the weight follows from it
      const f = shop.scales.find((s) => l.barcode!.startsWith(s.prefix) && s.holds === 'price')
      if (!f) return { ...line, problem: 'barcode_unknown' }
      printed = BigInt(l.barcode.slice(f.prefix.length + f.item, 12)) * 10n ** BigInt(3 - f.decimals)
      qty = up(printed * 1000n, got.price)
    }
    const decimals = l.barcode ? 3 : u ? u.decimals : p.decimals
    if (qty <= 0n || qty % 10n ** BigInt(3 - decimals) !== 0n) return { ...line, problem: 'qty_invalid' }
    const gross = half(got.price * qty, 1000n)
    const manual = l.discount ? safe(l.discount) : 0n
    if (manual > gross) return { ...line, price: got.price, gross, problem: 'discount_invalid' }
    const factor = u ? toFils(u.factor) : 1000n
    const floor = p.floor === null ? null : half(half(safe(p.floor) * factor, 1000n) * qty, 1000n)
    if (manual > 0n && !o.boss) {
      if (manual * 100000n > limit * gross) problems.push('discount_over_limit')
      if ((p.max_disc !== null && manual * 100000n > safe(p.max_disc) * gross) || (floor !== null && gross - manual < floor)) problems.push('price_below_minimum')
    }
    return { ...line, qty: trimQty(fromFils(qty)), price: got.price, gross, manual, label: printed !== null && gross > printed ? gross - printed : 0n, special: got.special }
  })
  const now = o.now ?? new Date()
  const items: Item[] = []
  lines.forEach((l, i) => {
    if (l.problem || !l.product) return
    const u = cart[i].unit_id ? l.product.units.find((y) => y.id === cart[i].unit_id) : undefined
    const factor = u ? toFils(u.factor) : 1000n
    const net = l.gross - l.manual - l.label
    const floor = l.product.floor === null ? null : half(half(safe(l.product.floor) * factor, 1000n) * toFils(l.qty), 1000n)
    const cats: number[] = []
    for (let c = l.product.category; c && !cats.includes(c); c = x.parents.get(c) ?? null) cats.push(c)
    items.push({ i, p: l.product, qty: toFils(l.qty), factor, net, room: floor === null ? null : net > floor ? net - floor : 0n, special: l.special, cats })
  })
  for (const [i, v] of giveOffers(shop.offers.filter((y) => isOpen(y, now)), items)) if (v.amount > 0n) lines[i].offer = v
  for (const l of lines) l.total = l.gross - l.manual - l.label - (l.offer?.amount ?? 0n)
  const base = lines.reduce((a, l) => a + l.total, 0n)
  const more = benefits(base, b, o.coupon, o.points, o.customerPoints)
  const extra = more.coupon + more.pointsDisc
  const payable = lines.filter((l) => l.total > 0n)
  if (extra > 0n && payable.length) allocate(extra, payable.map((l) => l.total)).forEach((v, i) => { payable[i].total -= v })
  if (shop.tax) for (const l of lines) {
    const rate = shop.tax.rates[l.product?.tax ?? ''] ?? shop.tax.rates[shop.tax.default]
    l.tax = inside(l.total, rate)
  }
  const sum = (f: (l: BillLine) => bigint) => lines.reduce((a, l) => a + f(l), 0n)
  const subtotal = sum((l) => l.gross), total = sum((l) => l.total)
  return { lines, subtotal, discount: subtotal - total, coupon: more.coupon, points: more.points, pointsDisc: more.pointsDisc, total, tax: shop.tax ? sum((l) => l.tax) : null,
    problems: [...new Set([...lines.map((l) => l.problem).filter(Boolean), ...problems, ...more.problems])] }
}

/** The tax inside an amount that includes it. */
export function inside(amount: bigint, percent: string): bigint {
  const [i, f = ''] = percent.split('.')
  const scale = 10n ** BigInt(f.length), p = BigInt(i + f)
  return half(amount * p, 100n * scale + p)
}

/** The lines of the signed receipt. Quantities and money are text. */
export const receiptLines = (cart: CartLine[], bl: Bill) => cart.map((l, i) => { const r = bl.lines[i]; return {
  product_id: l.product.id, qty: r.qty, unit_price: fromFils(r.price), discount: fromFils(r.manual), ...(l.unit_id ? { unit_id: l.unit_id } : {}), ...(l.barcode ? { barcode: l.barcode } : {}),
  ...(r.offer ? { offers: [{ id: r.offer.offer.id, amount: fromFils(r.offer.amount) }] } : {}) } })

/** After a sale: this device does not offer the same goods again before the connection returns. */
export function takeStock(b: Bundle, cart: CartLine[], bl: Bill) {
  const byId = new Map(b.retail!.products.map((p) => [p.id, p]))
  cart.forEach((l, i) => {
    const p = byId.get(l.product.id)
    if (!p || p.stock === null) return
    const f = l.unit_id ? toFils(p.units.find((u) => u.id === l.unit_id)?.factor ?? '1') : 1000n
    p.stock = trimQty(fromFils(toFils(p.stock) - half(toFils(bl.lines[i].qty) * f, 1000n)))
  })
}
