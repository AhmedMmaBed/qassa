import { describe, expect, it } from 'vitest'
import { catTree, splitValues } from './Products'

const c = (id: number, parent: number | null) => ({ id, parent, name_ar: String(id), name_en: '', sort: 0, is_active: true })

describe('retail catalogue helpers', () => {
  it('orders categories under their parents', () => {
    expect(catTree([c(1, null), c(2, null), c(3, 1), c(4, 3)]).map((x) => [x.id, x.depth])).toEqual([[1, 0], [3, 1], [4, 2], [2, 0]])
  })
  it('splits variant values on Arabic and Latin commas, once each', () => {
    expect(splitValues('S، M, L,,S ')).toEqual(['S', 'M', 'L'])
  })
})
