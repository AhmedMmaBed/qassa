import { expect, it } from 'vitest'
import type { RProduct } from '../pages/Products'
import { addTo, baseQty, costFor, inUnit, lineTotal, looksLikeCode, packed, paperTotal, pieceCost, plus, totalOf } from './buy'

const carton = { id: 5, unit: 2, name_ar: 'كرتونة', name_en: 'Carton', factor: '12', decimals: 0, price: null, for_sale: true, for_purchase: true }
const box = { ...carton, id: 6, factor: '6', for_purchase: false }
const p = { id: 1, sku: 'A', name_ar: 'بسكويت', name_en: '', units: [carton, box], purchase_price: '0.060' } as unknown as RProduct

it('takes a carton code as one carton, at the price of a carton', () => {
  const l = packed(p, { unit: carton })
  expect(l).toMatchObject({ unit_id: '5', qty: '1', unit_cost: '0.720' })
  expect(baseQty(l)).toBe('12')
})
it('counts the pieces of a packing that is not bought', () => expect(packed(p, { unit: box })).toMatchObject({ unit_id: '', qty: '6', unit_cost: '0.060' }))
it('takes the weight on a scale label', () => expect(packed(p, { qty: '0.350' }).qty).toBe('0.350'))
it('adds one more for the same packing and a line for another one', () => {
  let ls = addTo([], p, { unit: carton }, 'a')
  ls = addTo(ls, p, { unit: carton }, 'b')
  ls = addTo(ls, p, undefined, 'c')
  expect(ls.map((l) => [l.key, l.unit_id, l.qty])).toEqual([['a', '5', '2'], ['c', '', '1']])
})
it('works out the piece from the carton, and loses nothing in the total', () => {
  const l = { ...packed(p, { unit: carton }), qty: '10', unit_cost: '0.725' }
  expect(pieceCost(l)).toBe('0.060417')
  expect(lineTotal(l)).toBe('7.250')
  expect(totalOf([l, { ...l, unit_id: '', qty: '3', unit_cost: '0.0605' }], '0.100')).toBe('7.532')      // 0.1815 rounds up, as on the server
  expect(pieceCost({ ...l, unit_cost: '' })).toBe('')
})
it('moves the suggested price with the packing and clears a typed one', () => {
  const l = packed(p)
  expect(inUnit(l, '5').unit_cost).toBe('0.720')
  expect(inUnit(inUnit(l, '5'), '').unit_cost).toBe('0.060')
  expect(inUnit({ ...l, unit_cost: '0.900' }, '5').unit_cost).toBe('')
  expect(costFor('', carton)).toBe('')
})
it('adds quantities exactly', () => { expect(plus('0.1', '0.2')).toBe('0.3'); expect(plus('9', '1')).toBe('10'); expect(plus('', '100')).toBe('100') })
it('knows a code from a name', () => { expect(looksLikeCode('6291041500213')).toBe(true); expect(looksLikeCode('Tea 500')).toBe(false) })

it('adds up a supplier invoice in fils', () => {
  const line = (qty: string, unit_cost: string, discount = '') => ({ units: [], unit_id: '', qty, unit_cost, piece_cost: '', discount })
  expect(paperTotal([line('3', '3.333', '0.001'), line('2', '0.1')], { discount: '0.5', delivery: '1', tax: '' })).toBe(10698n)
  expect(paperTotal([line('', '')], { discount: '', delivery: '', tax: '' })).toBe(0n)
})
