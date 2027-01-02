import { describe, expect, it } from 'vitest'
import { goodsOf, restockOf } from './goodsBack'

const line = (qty: number | string, line_total: string, more = {}) => ({ kind: 'product', qty, line_total, returned: '0.000', ...more })

describe('goods that come back with a return', () => {
  it('follows the returned amount', () => {
    expect(goodsOf(line(1, '2.750'), '2.750')).toBe('1')
    expect(goodsOf(line(3, '8.250'), '5.500')).toBe('2')
    expect(goodsOf(line(10, '5.000'), '5')).toBe('10')
    expect(goodsOf(line('1.250', '2.500'), '2.500')).toBe('1.25')
  })
  it('allows for the fils lost in dividing', () => {
    expect(goodsOf(line(3, '10.000'), '3.333')).toBe('1')
    expect(goodsOf(line(3, '10.000', { returned: '6.667' }), '3.334')).toBe('1')
    expect(goodsOf(line(3, '10.000'), '6.667')).toBe('2')
  })
  it('asks when the amount is not a number of pieces', () => {
    for (const x of ['', '0', 'x', '1.000', '2.749', '9.000']) expect(goodsOf(line(1, '2.750'), x === '2.749' ? '2.700' : x)).toBe('')
    expect(goodsOf(line('1.250', '2.500'), '1.000')).toBe('')
  })
  it('never leaves the stock out silently', () => {
    const one = line(1, '2.750')
    expect(restockOf(one, '2.750', undefined, false, [])).toBe('1')
    expect(restockOf(one, '1.000', undefined, false, [])).toBeNull()
    for (const x of ['', '0', 'x']) expect(restockOf(one, '2.750', x, false, [])).toBeNull()
    expect(restockOf(one, '2.750', undefined, true, [])).toBe('0')
    expect(restockOf(line(3, '9.000'), '9.000', '2', false, [])).toBe('2')
    expect(restockOf({ ...one, kind: 'service' }, '2.750', undefined, false, [])).toBe('0')
  })
  it('counts the pieces that are named', () => {
    const phone = line(2, '200.000', { serials: [{}, {}] })
    expect(restockOf(phone, '100.000', undefined, false, [])).toBeNull()
    expect(restockOf(phone, '100.000', undefined, false, ['A'])).toBe('1')
    expect(restockOf(phone, '100.000', undefined, true, ['A'])).toBe('0')
  })
})
