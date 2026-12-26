import { describe, expect, it } from 'vitest'
import { withLeadSource } from './leadSource'

describe('lead source', () => {
  it('adds the article to the message', () => {
    expect(withLeadSource('مرحبا', '?from=blog%2Fen%2Fno-shows')).toBe('مرحبا\n\n[المصدر: /blog/en/no-shows]')
    expect(withLeadSource('', '?from=blog/no-shows')).toBe('[المصدر: /blog/no-shows]')
  })
  it('leaves the message alone for anything else', () => {
    for (const q of ['', '?from=', '?from=https://evil.example', '?from=blog/<b>', '?from=blog/../admin', '?x=1']) expect(withLeadSource('m', q)).toBe('m')
    expect(withLeadSource('x'.repeat(1995), '?from=blog/a')).toBe('x'.repeat(1995))
  })
})
