import { expect, test } from 'vitest'
import { branchValue, inForce } from './branchTill'

test('a branch follows the company except where it decided', () => {
  const company = { till_card: true, till_quick_cash: false }
  expect(inForce(company)).toEqual(company)
  expect(inForce(company, { id: 1, name_ar: '', name_en: '', own: { till_card: false } })).toEqual({ till_card: false, till_quick_cash: false })
})

test('back to what the company has is not a decision of the branch', () => {
  expect(branchValue({ till_card: true }, 'till_card', false)).toBe(false)
  expect(branchValue({ till_card: true }, 'till_card', true)).toBe(null)
  expect(branchValue({}, 'till_card', false)).toBe(null)
  expect(branchValue({ till_shift_end: '8' }, 'till_shift_end', '')).toBe('')
  expect(branchValue({ till_variance_limit: '0.500' }, 'till_variance_limit', '0.500')).toBe(null)
})
