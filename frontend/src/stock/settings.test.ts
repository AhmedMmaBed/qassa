import { expect, test } from 'vitest'
import type { Warehouse } from './common'
import { dayChoices, receivingPlace } from './settings'

const w = (id: number, receives: boolean, is_active = true): Warehouse => ({ id, branch: 1, branch_name: '', branch_name_en: '', name: `w${id}`, kind: 'storage', is_active, receives })

test('goods go to the receiving warehouse, or to the shop floor', () => {
  expect(receivingPlace(undefined)).toBe('')
  expect(receivingPlace([w(1, false)])).toBe('')
  expect(receivingPlace([w(1, false), w(2, true)])).toBe('2')
  expect(receivingPlace([w(2, true, false)])).toBe('')
})

test("the shop's own days are among the choices, once and in order", () => {
  expect(dayChoices(30)).toEqual([7, 30, 60, 90, 180])
  expect(dayChoices(45)).toEqual([7, 30, 45, 60, 90, 180])
})
