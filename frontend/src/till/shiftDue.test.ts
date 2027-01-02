import { expect, test } from 'vitest'
import { isDue } from './shiftDue'

test('a shift is due from its time on, and never when no time was set', () => {
  const at = '2026-12-30T19:00:00Z', t = Date.parse(at)
  expect([isDue(at, t - 1), isDue(at, t), isDue(null, t), isDue(undefined, t)]).toEqual([false, true, false, false])
})
