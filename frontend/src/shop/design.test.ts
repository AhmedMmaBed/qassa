import { describe, expect, it } from 'vitest'
import ar from '../i18n/ar.json'
import { asked, blank, move, wear, type Draft, type Field, type Theme } from './design'

const theme = (name: string, colour: string, font: string): Theme => ({ name, name_ar: name, name_en: name, for_ar: '', for_en: '', look: { colour, font, corners: 'soft' }, options: [], suited: false })
const themes = [theme('a', '#aaaaaa', 'plain'), theme('b', '#bbbbbb', 'modern')]
const draft = (colour: string, font: string): Draft => ({ theme: 'a', look: { colour, font, corners: 'soft' }, options: { a: { x: 'y' } }, sections: [blank('text', [], 's1')] })

describe('the designer', () => {
  it('moves a section and refuses a place that is not there', () => {
    expect(move([1, 2, 3], 0, 2)).toEqual([2, 3, 1])
    expect(move([1, 2, 3], 2, 0)).toEqual([3, 1, 2])
    const same = [1, 2, 3]
    for (const [a, b] of [[0, 0], [0, -1], [2, 3], [5, 0]]) expect(move(same, a, b)).toBe(same)
  })
  it('a new theme brings its look only where the old one\'s was kept', () => {
    expect(wear(draft('#AAAAAA', 'plain'), themes[1], themes).look).toEqual({ colour: '#bbbbbb', font: 'modern', corners: 'soft' })
    const mine = wear(draft('#123456', 'classic'), themes[1], themes)
    expect(mine.look).toEqual({ colour: '#123456', font: 'classic', corners: 'soft' })
    expect([mine.theme, mine.options, mine.sections.length]).toEqual(['b', { a: { x: 'y' } }, 1])
  })
  it('a new section has every field, and asks only what matters', () => {
    const fields: Field[] = [{ key: 'title', kind: 'words' }, { key: 'source', kind: 'choice', values: ['new', 'category'] }, { key: 'category', kind: 'category', when: ['source', 'category'] }, { key: 'pictures', kind: 'pictures' }]
    const s = blank('products', fields)
    expect(s.values).toEqual({ title: { ar: '', en: '' }, source: 'new', category: null, pictures: [] })
    expect(s.id).toMatch(/^[a-z0-9]{8}$/)
    expect(asked(fields[2], s)).toBe(false)
    expect(asked(fields[2], { ...s, values: { ...s.values, source: 'category' } })).toBe(true)
  })
  it('has a name for every kind of section', () => {
    expect(Object.keys(ar.design.k).sort()).toEqual(['banner', 'brands', 'categories', 'contact', 'gallery', 'hero', 'perks', 'products', 'text'])
  })
})
