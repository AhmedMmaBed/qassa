import { expect, it } from 'vitest'
import { bars } from '../hardware/barcode'
import { cardDigits, cardPin, cardRule, sellsLess } from './cardRules'

const cashier = () => false, boss = () => true
it('changes nothing until the card is switched on', () => {
  for (const s of [undefined, {}, { till_card_void: true, till_card_close: true }])
    expect((['return', 'discount', 'void', 'close'] as const).map((a) => cardRule(a, s, cashier))).toEqual(['no', 'no', 'free', 'free'])
})
it('asks for the card where the shop wants it, never from whoever may do it alone', () => {
  expect(cardRule('return', { till_card: true }, cashier)).toBe('card')
  expect(cardRule('void', { till_card: true }, cashier)).toBe('free')
  expect(cardRule('void', { till_card: true, till_card_void: true }, cashier)).toBe('card')
  expect(cardRule('close', { till_card: true, till_card_close: true }, cashier)).toBe('card')
  expect(cardRule('close', { till_card: true, till_card_close: true }, boss)).toBe('free')
})
it('asks for the PIN wherever money moves, once it is switched on', () => {
  const all = ['return', 'close', 'discount', 'void'] as const
  expect(all.map((a) => cardPin(a, { till_card_pin: true }))).toEqual([true, true, true, false])
  expect(all.map((a) => cardPin(a, {}))).toEqual([false, false, false, false])
})
it('a smaller unit is also less', () => {
  expect(sellsLess({ qty: 1000n, factor: 12000n }, { qty: 1000n, factor: 1000n })).toBe(true)
  expect(sellsLess({ qty: 1000n, factor: 12000n }, { qty: 12000n, factor: 1000n })).toBe(false)
  expect(sellsLess({ qty: 2000n, factor: 1000n }, { qty: 3000n, factor: 1000n })).toBe(false)
})
it('reads the card from any keyboard and prints it as a barcode', () => {
  expect(cardDigits('٠١٢9 \n')).toBe('0129')
  expect(bars('00000012123456789012')).toBeTruthy()
})
