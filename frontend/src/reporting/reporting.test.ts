import { describe, expect, it } from 'vitest'
import { show, type Col } from './common'
import { span } from './RetailReports'

const col = (type: Col['type']): Col => ({ key: 'k', type, ar: 'ع', en: 'e' })
describe('retail reports', () => {
  it('starts the business day at four in the morning, Kuwait time', () => {
    expect(span('today', new Date('2026-03-01T00:30:00Z'))).toEqual({ from: '2026-02-28', to: '2026-02-28' })   // 03:30 there
    expect(span('today', new Date('2026-03-01T01:30:00Z'))).toEqual({ from: '2026-03-01', to: '2026-03-01' })
  })
  it('knows its periods', () => {
    const now = new Date('2026-03-15T12:00:00Z')
    expect(span('week', now)).toEqual({ from: '2026-03-09', to: '2026-03-15' })
    expect(span('month', now).from).toBe('2026-03-01')
    expect(span('last', now)).toEqual({ from: '2026-02-01', to: '2026-02-28' })
    expect(span('quarter', now).from).toBe('2025-12-16')
    expect(span('year', now).from).toBe('2026-01-01')
    expect(span('last', new Date('2026-01-10T12:00:00Z'))).toEqual({ from: '2025-12-01', to: '2025-12-31' })
  })
  it('shows values exactly, and nothing for a missing one', () => {
    expect(show(col('money'), '1234567.050', 'en')).toBe('1,234,567.050')
    expect(show(col('money'), '-3.100', 'en', true)).toBe('-3.100 KWD')
    expect(show(col('percent'), '12.5', 'ar')).toBe('12.5%')
    expect(show(col('name'), ['شاي', 'Tea'], 'en')).toBe('Tea')
    expect(show(col('int'), 0, 'en')).toBe('0')
    expect(show(col('qty'), null, 'en')).toBe('')
  })
})
