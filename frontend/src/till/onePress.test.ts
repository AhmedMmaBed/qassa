import { expect, it } from 'vitest'
import { paymentsBody } from './cart'
import { asksNumber, knetNumber, oneRow } from './onePress'

it('takes only a number typed for KNET', () => {
  expect([knetNumber('knet', ' 123 '), knetNumber('transfer', '123'), knetNumber('custom:4', '9'), knetNumber('cash', '')]).toEqual(['123', '', '', ''])
})

it('asks for the number before selling, and only where the shop wants one', () => {
  expect([asksNumber('knet', true, ''), asksNumber('knet', true, '123'), asksNumber('knet', false, ''), asksNumber('cash', true, '')]).toEqual([true, false, false, false])
})

it('pays all of it with one method', () => {
  expect(paymentsBody(oneRow('cash', '123'), 1005n)).toEqual([{ method: 'cash', amount: '1.005', reference: '' }])
  expect(paymentsBody(oneRow('knet', '123'), 1005n)).toEqual([{ method: 'knet', amount: '1.005', reference: '123' }])
})
