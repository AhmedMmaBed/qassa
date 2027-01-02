import { expect, it } from 'vitest'
import { stand } from './Estimates'

it('a reversed entry puts the estimate back to waiting for an answer', () => {
  const answer = { entry: 'JE-2026-000001', reversed: false, note: '', by: 'x', created_at: '', lines: [] }
  expect([stand({ key: 'k', balance: null, asked: false, answer }), stand({ key: 'k', balance: null, asked: true, answer: null }), stand({ key: 'k', balance: null, asked: true, answer: { ...answer, reversed: true } }), stand({ key: 'k', balance: null, asked: true, answer })])
    .toEqual(['notAsked', 'waiting', 'reversed', 'done'])
})
