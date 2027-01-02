import { beforeEach, expect, it, vi } from 'vitest'
import { daysLeft, EMPTY, load, loadForm, save, saveForm, stepOf, suggest } from './steps'

beforeEach(() => {
  const kept = new Map<string, string>()
  vi.stubGlobal('sessionStorage', { getItem: (k: string) => kept.get(k) ?? null, setItem: (k: string, v: string) => kept.set(k, v), removeItem: (k: string) => kept.delete(k) })
})

it('keeps the place on the page, and forgets it', () => {
  save({ token: 'a', phone: '55512345', step: 'code' })
  expect(load()).toEqual({ token: 'a', phone: '55512345', step: 'code' })
  save(null)
  expect(load()).toBeNull()
})
it('ignores something that is not ours', () => {
  sessionStorage.setItem('kuw1.signup', '{"step":"done"}')
  expect(load()).toBeNull()
  sessionStorage.setItem('kuw1.signup', 'x')
  expect(load()).toBeNull()
})
it('counts the days of the trial', () => {
  expect(daysLeft('2027-01-29', '2026-12-30')).toBe(30)
  expect(daysLeft('2026-12-30', '2026-12-30')).toBe(0)
  expect(daysLeft('2026-12-29', '2026-12-30')).toBe(-1)
})
it('suggests an address from an English name only', () => {
  expect(suggest('Coffee House & Co.')).toBe('coffee-house-co')
  expect(suggest('بيت القهوة')).toBe('')
  expect(suggest('A1')).toBe('')
})
it('brings back what was typed, and only what it knows', () => {
  expect(loadForm()).toEqual(EMPTY)
  const f = { ...EMPTY, business_name: 'بيت القهوة', tools_off: ['offers' as const] }
  saveForm(f)
  expect(loadForm()).toEqual(f)
  sessionStorage.setItem('kuw1.signup.form', '{"phone":5,"tools_off":["offers","social_marketing"],"password":"x"}')
  expect(loadForm()).toEqual({ ...EMPTY, tools_off: ['offers'] })
  saveForm(null)
  expect(loadForm()).toEqual(EMPTY)
})
it('goes back to the field that was refused', () => {
  expect(stepOf('activity_unknown')).toBe(0)
  expect(stepOf('name_invalid', 'business_name')).toBe(1)
  expect(stepOf('name_invalid', 'full_name')).toBe(3)
  expect(stepOf('signup_kuwait_only')).toBe(3)
})
