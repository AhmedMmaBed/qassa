import { expect, it } from 'vitest'
import { inWords, midYear } from './Policies'

it('warns about a change inside the financial year only', () => {
  const y = { start: '2026-07-01', next_start: '2027-07-01' }
  expect(['2026-07-01', '2027-07-01', '2028-07-01', '2026-12-30', '2027-08-01'].map((d) => midYear(d, y))).toEqual([false, false, false, true, true])
})

it('says what is in force and what is decided for later', () => {
  const c = { value: 'a', values: { a: ['أ', 'A'], b: ['ب', 'B'] } as Record<string, [string, string]>, next: [['2027-01-01', 'b']] as [string, string][] }
  expect(inWords(c, (x) => x[1], (d) => `from ${d}`)).toBe('A · from 2027-01-01: B')
})
