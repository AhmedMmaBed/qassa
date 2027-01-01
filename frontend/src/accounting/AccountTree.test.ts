import { describe, expect, it } from 'vitest'
import { nextCode, renumbered } from './AccountTree'

const a = (id: number, code: string, parent: number | null = null) => ({ id, code, parent })
describe('nextCode', () => {
  const tree = [a(1, '1'), a(2, '11', 1), a(3, '1102', 2), a(4, '1150', 2), a(5, '2')]
  it('goes on after the last account of the group', () => { expect(nextCode(tree, 2)).toBe('1151'); expect(nextCode(tree, null)).toBe('3') })
  it('starts a new group from its own number', () => { expect(nextCode(tree, 3)).toBe('110201'); expect(nextCode(tree, 5)).toBe('21') })
  it('steps over a number used elsewhere', () => { expect(nextCode([...tree, a(9, '1151', 5)], 2)).toBe('1152') })
})

describe('renumbered', () => {
  const tree = [a(1, '1'), a(2, '11', 1), a(3, '1102', 2), a(4, '77', 2), a(5, '110201', 3), a(6, '2')]
  it('shows everything under it, and moves what carries its number', () => {
    expect(renumbered(tree, 1, '1', '100').map((x) => [x.a.code, x.code])).toEqual([['11', '1001'], ['1102', '100102'], ['110201', '10010201'], ['77', '77']])
  })
})
