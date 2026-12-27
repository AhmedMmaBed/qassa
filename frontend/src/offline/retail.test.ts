import { describe, expect, it } from 'vitest'
import { fromFils, toFils } from '../money'
import type { CartLine } from '../till/cart'
import type { Bundle } from './engine'
import parity from './parity.json'      // written by backend/tests/test_retail_offline.py with PARITY_OUT
import { bill, cartProduct, checkDigit, index, inside, isOpen, priceOf, receiptLines, scan, search, takeStock, type ShopOffer, type ShopProduct } from './retail'

const b = parity.bundle as unknown as Bundle
const x = index(b.retail!)
const opts = { coupon: '', points: 0, customerPoints: 0, boss: true }
const line = (p: ShopProduct, qty: string, o: Partial<CartLine> = {}): CartLine => ({ key: `${p.id}${qty}`, product: cartProduct(p), unit_id: null, qty, discount: '', ...o })

describe('shop till without internet', () => {
  it('reaches the same numbers as the server on sixty carts', () => {
    for (const c of parity.carts) {
      const cart = c.lines.map((l) => line(x.byId.get(l.product_id)!, l.qty, { unit_id: l.unit_id, discount: l.discount }))
      const got = bill(cart, b, x, { ...opts, group: c.group, coupon: c.coupon })
      expect(got.problems).toEqual([])
      expect({ subtotal: fromFils(got.subtotal), discount_total: fromFils(got.discount), total: fromFils(got.total), tax_total: fromFils(got.tax!), each: got.lines.map((l) => fromFils(l.total)) })
        .toEqual({ ...c.quote, each: c.each })
    }
  })

  const p = (o: Partial<ShopProduct>): ShopProduct => ({ id: 1, sku: 'A1', name_ar: 'جبن', name_en: 'Cheese', type: 'simple', open_price: false, category: null, brand: null, parent: null, fav: false, plu: '', tax: '', stocked: true, stock: '10', unit_name: 'قطعة', unit_name_en: 'Piece',
    decimals: 0, floor: null, max_disc: null, units: [], codes: [], prices: { '': [['1', '2.000']] }, ...o })
  const shop = (products: ShopProduct[], offers: ShopOffer[] = []) => ({ ...b, discount_limit_percent: '10', retail: { ...b.retail!, products, offers, tax: null, scales: [{ prefix: '21', item: 5, value: 5, decimals: 3, holds: 'price' as const }, { prefix: '20', item: 5, value: 5, decimals: 3, holds: 'weight' as const }] } })

  it('reads barcodes, packings, UPC with a leading zero, and scale labels', () => {
    const s = shop([p({ codes: [['012345678905', 7]], plu: '12345', units: [{ id: 7, name_ar: 'كرتون', name_en: '', factor: '12', decimals: 0 }] })])
    const i = index(s.retail!)
    expect(scan(s.retail!, i, '0012345678905')).toMatchObject({ unit_id: 7 })
    const w = '201234501250', m = '211234501000'
    expect(scan(s.retail!, i, w + checkDigit(w))).toMatchObject({ qty: '1.25', label: null })
    expect(scan(s.retail!, i, m + checkDigit(m))).toMatchObject({ qty: null, label: m + checkDigit(m) })
    expect(scan(s.retail!, i, 'a1')?.product.id).toBe(1)
    expect(scan(s.retail!, i, '999')).toBeNull()
    expect(search(s.retail!, 'che')).toHaveLength(1)
  })

  it('charges what the scale printed', () => {
    const s = shop([p({ type: 'weighted', decimals: 3, plu: '12345', prices: { '': [['0.001', '3.700']] } })])
    const code = '211234501000' + checkDigit('211234501000')
    const cart = [line(s.retail!.products[0], '1', { barcode: code })]
    const got = bill(cart, s, index(s.retail!), opts)
    expect([got.lines[0].qty, fromFils(got.total)]).toEqual(['0.271', '1.000'])
    expect(receiptLines(cart, got)[0]).toMatchObject({ qty: '0.271', unit_price: '3.700', barcode: code })
  })

  it('refuses what needs the server, and discounts above the limit', () => {
    const s = shop([p({}), p({ id: 2, serial: true })])
    const i = index(s.retail!)
    expect(bill([line(s.retail!.products[1], '1')], s, i, opts).problems).toEqual(['offline_serial'])
    expect(bill([line({ ...s.retail!.products[1], restricted: true }, '1')], (() => { const z = structuredClone(s); z.retail!.products[1].restricted = true; return z })(), index({ ...s.retail!, products: s.retail!.products.map((p, n) => (n === 1 ? { ...p, restricted: true } : p)) }), opts).problems).toEqual(['offline_restricted'])
    expect(bill([line(s.retail!.products[0], '1', { override_price: '1.000' })], s, i, opts).problems).toEqual(['offline_price_change'])
    expect(bill([line(s.retail!.products[0], '1.5')], s, i, opts).problems).toEqual(['qty_invalid'])
    expect(bill([line(s.retail!.products[0], '1', { discount: '0.201' })], s, i, { ...opts, boss: false }).problems).toEqual(['discount_over_limit'])
    expect(bill([line(s.retail!.products[0], '1', { discount: '0.200' })], s, i, { ...opts, boss: false }).problems).toEqual([])
    expect(bill([line(p({ id: 99 }), '1')], s, i, opts).problems).toEqual(['product_unknown'])
  })

  it('never goes under the minimum price with an offer, and lowers the local stock', () => {
    const o: ShopOffer = { id: 5, name_ar: 'عرض', name_en: '', kind: 'percent', value: '50.000', priority: 1, from: null, to: null, days: [], t_from: null, t_to: null, special: true, under: false, in: [], out: [] }
    const s = shop([p({ floor: '1.500', units: [{ id: 7, name_ar: 'كرتون', name_en: '', factor: '3', decimals: 0 }], prices: { '': [['1', '2.000']], 7: [['1', '6.000']] } })], [o])
    const cart = [line(s.retail!.products[0], '2'), line(s.retail!.products[0], '1', { key: 'c', unit_id: 7 })]
    const got = bill(cart, s, index(s.retail!), opts)
    expect(got.lines.map((l) => fromFils(l.total))).toEqual(['3.000', '4.500'])
    takeStock(s, cart, got)
    expect(s.retail!.products[0].stock).toBe('5')
  })

  it('knows offer hours past midnight, days and dates (Kuwait time)', () => {
    const o = { from: '2026-12-24', to: '2026-12-24', days: [3], t_from: '22:00', t_to: '02:00' } as unknown as ShopOffer      // a Thursday
    expect(isOpen(o, new Date('2026-12-24T19:30:00Z'))).toBe(true)       // 22:30
    expect(isOpen(o, new Date('2026-12-24T22:30:00Z'))).toBe(true)       // 01:30 on Friday, still that evening
    expect(isOpen(o, new Date('2026-12-23T22:30:00Z'))).toBe(false)      // 01:30 on Thursday belongs to Wednesday
    expect(isOpen(o, new Date('2026-12-24T18:30:00Z'))).toBe(false)
  })

  it('steps and tax', () => {
    const q = p({ prices: { '': [['1', '2.000'], ['6', '1.800', 1]] }, group_prices: { 4: { '': [['1', '1.500', 1]] } } })
    expect(priceOf(q, toFils('5.999'), null)?.price).toBe(2000n)
    expect(priceOf(q, toFils('6'), null)).toEqual({ price: 1800n, special: true })
    expect(priceOf(q, toFils('6'), null, 4)?.price).toBe(1500n)
    expect(inside(1100n, '10.00')).toBe(100n)
  })
})
