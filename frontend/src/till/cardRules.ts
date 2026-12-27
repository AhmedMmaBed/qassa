/** Who needs the manager's card for what. The server asks again; this only decides what the screen shows. */
export type CardAction = 'return' | 'void' | 'close' | 'discount'
export type CardHeaders = Record<string, string>
type Switches = { till_card?: boolean; till_card_void?: boolean; till_card_close?: boolean }
const NEEDS: Record<CardAction, string> = { return: 'pos.return', void: 'pos.return', close: 'cash.variance.approve', discount: 'pos.discount.override' }

/** free: go on; card: a manager's card first; no: not for this person (as before the card). */
export function cardRule(a: CardAction, s: Switches | undefined, can: (p: string) => boolean): 'free' | 'card' | 'no' {
  if (can(NEEDS[a])) return 'free'
  if (a === 'void' || a === 'close') return s?.till_card && s[a === 'void' ? 'till_card_void' : 'till_card_close'] ? 'card' : 'free'
  return s?.till_card ? 'card' : 'no'
}

/** Where money moves, the manager's PIN goes with the card when the shop asks for it (WITH_PIN on the server). */
export const cardPin = (a: CardAction, s: { till_card_pin?: boolean } | undefined) => !!s?.till_card_pin && a !== 'void'

/** Whether a changed line sells less than before: the same as taking goods out of the cart. Amounts in thousandths. */
export const sellsLess = (was: { qty: bigint; factor: bigint }, now: { qty: bigint; factor: bigint }) => now.qty * now.factor < was.qty * was.factor

/** What the scanner typed, whatever the keyboard's language: only the digits. */
export const cardDigits = (v: string) => v.replace(/[٠-٩]/g, (d) => String(d.charCodeAt(0) - 0x660)).replace(/\D/g, '')
