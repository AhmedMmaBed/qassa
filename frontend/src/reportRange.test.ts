import { expect, it } from 'vitest'
import { chartBars, rangeError, rangeOf } from './reportRange'

it('gives the dates of each ready period, across a year and a leap February', () => {
  expect(rangeOf('today', '2027-01-01')).toEqual({ from: '2027-01-01', to: '2027-01-01' })
  expect(rangeOf('yesterday', '2027-01-01')).toEqual({ from: '2026-12-31', to: '2026-12-31' })
  expect(rangeOf('week', '2027-01-03')).toEqual({ from: '2026-12-28', to: '2027-01-03' })
  expect(rangeOf('month', '2027-01-15')).toEqual({ from: '2027-01-01', to: '2027-01-15' })
  expect(rangeOf('lastMonth', '2027-01-01')).toEqual({ from: '2026-12-01', to: '2026-12-31' })
  expect(rangeOf('lastMonth', '2028-03-31')).toEqual({ from: '2028-02-01', to: '2028-02-29' })
})

it('refuses the dates the server refuses, and the future', () => {
  const today = '2027-01-15'
  expect(rangeError({ from: '2026-12-01', to: '2026-12-31' }, today)).toBeNull()
  expect(rangeError({ from: today, to: today }, today)).toBeNull()
  expect(rangeError({ from: '', to: today }, today)).toBe('missing')
  expect(rangeError({ from: '2027-01-02', to: '2027-01-01' }, today)).toBe('order')
  expect(rangeError({ from: '2027-01-02', to: '2027-01-16' }, today)).toBe('future')
  expect(rangeError({ from: '2026-01-14', to: today }, today)).toBeNull()     // 366 days apart: the server's limit
  expect(rangeError({ from: '2026-01-13', to: today }, today)).toBe('long')
})

it('charts every day of a long period, by month', () => {
  const days = Array.from({ length: 62 }, (_, i) => ({ date: new Date(Date.UTC(2026, 6, 1 + i)).toISOString().slice(0, 10), total: '0.100' }))
  expect(chartBars(days.slice(0, 31))).toHaveLength(31)
  expect(chartBars(days)).toEqual([{ key: '2026-07', label: '07/26', total: 3.1 }, { key: '2026-08', label: '08/26', total: 3.1 }])
})
