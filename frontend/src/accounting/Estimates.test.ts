import { expect, it } from 'vitest'
import { stand } from './Estimates'

it('a reversed entry puts the estimate back to waiting for an answer', () => {
  const answer = { entry: 'JE-2026-000001', reversed: false, note: '', by: 'x', created_at: '' }
  expect([stand({ key: 'k', asked: false, answer }), stand({ key: 'k', asked: true, answer: null }), stand({ key: 'k', asked: true, answer: { ...answer, reversed: true } }), stand({ key: 'k', asked: true, answer })])
    .toEqual(['notAsked', 'waiting', 'reversed', 'done'])
})
