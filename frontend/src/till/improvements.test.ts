import { expect, it } from 'vitest'
import { notes } from './notes'
import { KEEP_FOR, readCart, withoutCustomer, type KeptCart } from './salonCart'

it('offers the notes that cover the bill, never less and never the exact amount twice', () => {
  expect(notes(3500n)).toEqual([5000n, 10000n, 20000n])
  expect(notes(5000n)).toEqual([10000n, 20000n])
  expect(notes(7250n)).toEqual([10000n, 20000n])
  expect(notes(23000n)).toEqual([25000n, 30000n, 40000n])
  expect(notes(20000n)).toEqual([])
  expect(notes(0n)).toEqual([])
  for (let d = 1n; d < 60000n; d += 137n) for (const n of notes(d)) expect(n > d).toBe(true)
})

const cart: KeptCart = { at: 1_000_000, key: 'k', customer: 4, beneficiary: 5, appointment: null, coupon: '', points: '10', tip: '', tipStaff: null, invStaff: null,
  lines: [{ key: 'a', kind: 'service', id: 1, staff_id: 2, qty: 1, discount: '0', redeem_package_id: 9 }] }

it('reads back a cart of today only, and nothing from a broken note', () => {
  const raw = JSON.stringify(cart)
  expect(readCart(raw, cart.at + 1000)).toEqual(cart)
  expect(readCart(raw, cart.at + KEEP_FOR)).toBeNull()
  expect(readCart(JSON.stringify({ ...cart, lines: [] }), cart.at)).toBeNull()
  expect(readCart('{', cart.at)).toBeNull()
  expect(readCart(null, cart.at)).toBeNull()
})

it('a cart whose customer is gone keeps no package and no points', () => {
  const c = withoutCustomer(cart)
  expect([c.customer, c.beneficiary, c.points, c.lines[0].redeem_package_id, c.key]).toEqual([null, null, '', null, 'k'])
})
