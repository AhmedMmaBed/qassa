import { describe, expect, it } from 'vitest'
import { leadSource, mergeVisit, readVisit } from './leadSource'

const none = { page: '', referrer: '', campaign: '' }

describe('lead source', () => {
  it('names the article, or else the page of the form', () => {
    expect(leadSource(readVisit('?from=blog%2Fen%2Fno-shows', '', 'kuw1.com'), '/en').source_page).toBe('/blog/en/no-shows')
    for (const q of ['', '?from=https://evil.example', '?from=blog/<b>', '?from=blog/../admin']) expect(leadSource(readVisit(q, '', 'kuw1.com'), '/barber-pos').source_page).toBe('/barber-pos')
  })
  it('keeps only the name of another site', () => {
    expect(readVisit('', 'https://www.google.com/search?q=private', 'kuw1.com').referrer).toBe('google.com')
    expect(readVisit('', 'https://www.kuw1.com/en', 'kuw1.com')).toEqual(none)
    expect(readVisit('', '', 'kuw1.com')).toEqual(none)
  })
  it('reads the campaign and shortens it', () => {
    expect(readVisit('?utm_source=instagram&utm_campaign=ramadan', '', 'kuw1.com').campaign).toBe('instagram / ramadan')
    expect(readVisit(`?utm_source=${'x'.repeat(500)}&utm_medium=${'y'.repeat(500)}&utm_campaign=${'z'.repeat(500)}`, '', 'kuw1.com').campaign.length).toBeLessThanOrEqual(160)
  })
  it('remembers how the visit began until a new article or campaign', () => {
    const google = { ...none, referrer: 'google.com' }, ad = { ...none, campaign: 'instagram' }
    expect(mergeVisit(null, google, '/ar/hardware')).toEqual({ ...google, landing: '/ar/hardware' })
    expect(mergeVisit(google, none)).toBe(google)
    expect(mergeVisit(google, ad)).toMatchObject(ad)
    expect(leadSource({ ...google, landing: '/ar/hardware' }, '/ar/demo')).toMatchObject({ source_page: '/ar/demo', source_landing: '/ar/hardware' })
  })
})
