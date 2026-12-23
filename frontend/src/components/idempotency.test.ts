import { expect, it } from 'vitest'
import { nextKey, signature, type Unanswered } from './idempotency'

const req = { path: '/accounting/expenses', body: { amount: '5.000' }, idempotencyKey: 'k1' }
const other = { ...req, body: { amount: '7.000' } }
const lost = (closed: boolean): Unanswered => ({ sig: signature(req), key: 'k1', closed })

it('a first submission uses the key it was given, or a new one', () => {
  expect(nextKey(req, null)).toBe('k1')
  expect(nextKey({ path: '/x' }, null)).not.toBe(nextKey({ path: '/x' }, null))
})
it('the same request after a lost answer keeps its key, even from a reopened dialog', () => {
  expect(nextKey(req, lost(false))).toBe('k1')
  expect(nextKey({ ...req, idempotencyKey: 'k2' }, lost(true))).toBe('k1')
  expect(nextKey({ path: req.path, body: req.body }, lost(false))).toBe('k1')
})
it('a changed request in the same dialog keeps the key, so the server refuses it', () => {
  expect(nextKey(other, lost(false))).toBe('k1')
})
it('a different request from a reopened dialog gets its own key', () => {
  expect(nextKey(other, lost(true))).not.toBe('k1')
})
