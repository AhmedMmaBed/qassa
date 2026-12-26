import { expect, it } from 'vitest'
import { overCashLimit } from './cashLimit'

it('limits the sale, and only when a limit is set', () => {
  expect(overCashLimit('10.001', '10.000')).toBe(true)
  expect(overCashLimit('10.000', '10.000')).toBe(false)
  for (const none of [undefined, '', '0', '0.000']) expect(overCashLimit('500.000', none)).toBe(false)
  expect(overCashLimit(undefined, '10.000')).toBe(false)
})
