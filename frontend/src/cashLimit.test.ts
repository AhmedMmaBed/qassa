import { expect, it } from 'vitest'
import { cashProblem, overCashLimit } from './cashLimit'

it('limits the sale, and only when a limit is set', () => {
  expect(overCashLimit('10.001', '10.000')).toBe(true)
  expect(overCashLimit('10.000', '10.000')).toBe(false)
  for (const none of [undefined, '', '0', '0.000']) expect(overCashLimit('500.000', none)).toBe(false)
  expect(overCashLimit(undefined, '10.000')).toBe(false)
})

it('follows the strictest of the shop rules', () => {
  const rule = (mode: 'none' | 'whole' | 'part', amount = '0.000') => ({ mode, amount })
  expect(cashProblem([rule('part', '50.000')], 80_000n, 50_000n)).toBeNull()
  expect(cashProblem([rule('part', '50.000'), rule('part', '200.000')], 80_000n, 50_001n)).toEqual({ code: 'cash_part_over_limit', limit: '50.000' })
  expect(cashProblem([rule('whole', '10.000')], 10_001n, 1n)?.code).toBe('cash_over_limit')
  expect(cashProblem([rule('whole', '10.000'), rule('none')], 1n, 1n)?.code).toBe('cash_not_accepted')
  expect(cashProblem([rule('none')], 1n, 0n)).toBeNull()
  expect(cashProblem(undefined, 1n, 1n)).toBeNull()
})
