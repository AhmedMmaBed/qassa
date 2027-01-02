import { describe, expect, it } from 'vitest'
import type { RProduct } from '../pages/Products'
import { addProduct, addQty, allowedKey, badAmount, balanced, goodQty, keyName, lineBody, lineReady, paymentsBody, piecesMissing, settle, withSerials, type Payment } from './cart'

const p = (id: number, o: Partial<RProduct> = {}) => ({ id, sku: `S${id}`, name_ar: 'x', name_en: '', sale_price: '1.000', open_price: false, image_url: '', decimals: 0, unit_name: '', unit_name_en: '',
  units: [{ id: 9, unit: 1, name_ar: 'كرتون', name_en: 'Carton', factor: '12', decimals: 0, price: null, for_sale: true, for_purchase: true }], stock: '5', stocked: true, attributes: {}, ...o }) as RProduct
const pay = (method: string, amount: string | null = null): Payment => ({ key: method, method, amount, reference: '' })

describe('retail cart', () => {
  it('raises the quantity when the same thing is scanned again', () => {
    let c = addProduct(addProduct([], p(1)), p(1))
    expect(c.map((l) => l.qty)).toEqual(['2'])
    c = addProduct(c, p(1), { unit_id: 9 })               // the carton is another line
    expect(c.map((l) => [l.unit_id, l.qty])).toEqual([[null, '2'], [9, '1']])
  })
  it('keeps scale price labels, typed prices and open prices apart', () => {
    const w = p(2, { decimals: 3 })
    expect(addProduct(addProduct([], w, { qty: '0.250', label: '21' }), w, { qty: '0.100', label: '22' })).toHaveLength(2)
    expect(addProduct([{ ...addProduct([], p(1))[0], override_price: '0.500' }], p(1))).toHaveLength(2)
    const open = addProduct([], p(3, { open_price: true }))
    expect(lineReady(open[0])).toBe(false)
    expect(lineBody({ ...open[0], unit_price: '2' })).toMatchObject({ product_id: 3, unit_price: '2', discount: '0' })
  })
  it('adds weights exactly', () => { expect(addQty('0.1', '0.2')).toBe('0.3'); expect(addQty('1.250', '0.750')).toBe('2'); expect(addQty('10', '10')).toBe('20') })
  it('checks quantities against the unit', () => {
    expect([goodQty('1.5', 0), goodQty('1.5', 3), goodQty('0', 3), goodQty('', 0), goodQty('1.2345', 3)]).toEqual([false, true, false, false, false])
  })
  it('splits a payment, the open row taking the rest', () => {
    const rows = [pay('cash', '2.500'), pay('knet')]
    expect(settle(rows, 10000n).map((x) => x.fils)).toEqual([2500n, 7500n])
    expect(paymentsBody(rows, 10000n).map((x) => x.amount)).toEqual(['2.500', '7.500'])
    expect(balanced([pay('cash', '9.999')], 10000n)).toBe(false)
    expect(balanced([pay('cash', '12')], 10000n)).toBe(false)
  })
  it('sends credit as unpaid and custom methods by id', () => {
    expect(paymentsBody([pay('cash', '1'), pay('credit')], 5000n)).toEqual([{ method: 'cash', amount: '1.000', reference: '' }])
    expect(paymentsBody([pay('custom:4')], 5000n)[0]).toMatchObject({ method: 'custom', method_id: 4, amount: '5.000' })
  })
  it('names keys and refuses the ones needed for typing', () => {
    const e = (key: string, o = {}) => ({ key, ctrlKey: false, altKey: false, metaKey: false, shiftKey: false, ...o })
    expect([keyName(e('F2')), keyName(e('k', { ctrlKey: true })), keyName(e('Shift'))]).toEqual(['F2', 'Ctrl+K', ''])
    expect([allowedKey('F2'), allowedKey('Ctrl+K'), allowedKey('K'), allowedKey('Enter')]).toEqual([true, true, false, false])
  })
})

describe('products sold piece by piece', () => {
  const phone = p(77, { track_serial: true })
  it('counts the pieces that were scanned, each once', () => {
    let c = addProduct([], phone, { serial: 'A1' }, 'k')
    c = addProduct(c, phone, { serial: 'A2' })
    c = addProduct(c, phone, { serial: 'A2' })
    expect(c.length).toBe(1)
    expect(c[0].qty).toBe('2')
    expect(lineBody(c[0]).serials).toEqual(['A1', 'A2'])
    expect(piecesMissing(c[0])).toBe(0)
  })
  it('waits for a number when the product barcode was scanned', () => {
    const [l] = addProduct([], phone, {}, 'k')
    expect(piecesMissing(l)).toBe(1)
    expect(piecesMissing(withSerials(l, ['B', 'C']))).toBe(0)
    expect(withSerials(l, ['B', 'C']).qty).toBe('2')
  })
})

it('an amount that cannot be read stops the payment, and the other method does not fill itself in', () => {
  const split = (v: string): Payment[] => [{ key: 'a', method: 'cash', amount: v, reference: '' }, { key: 'b', method: 'knet', amount: null, reference: '1' }]
  for (const v of ['-1', 'abc', '1.0005']) {
    expect(badAmount(v)).toBe(true)
    expect(balanced(split(v), 4000n)).toBe(false)
    expect(settle(split(v), 4000n)[1].fils).toBe(0n)
  }
  for (const v of ['', '0', '1.5']) { expect(badAmount(v)).toBe(false); expect(balanced(split(v), 4000n)).toBe(true) }
})
