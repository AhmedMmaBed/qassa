import { fromFils, safeFils, toFils } from './money'

type Pay = { method: string; direction: string; amount: string }
export type Way = '' | 'cash' | 'store' | 'gift' | 'none'
const min = (a: bigint, b: bigint) => (a < b ? a : b)
const pos = (a: bigint) => (a > 0n ? a : 0n)

/** What to give the customer. `returned` is the return being written (0n: what earlier returns left), `balance` what the
 *  invoice asked for before it: below zero, the customer is already owed that much. */
export function refundDue(balance: string, returned: bigint, payments: Pay[]) {
  const paid = (gift: boolean) => pos(payments.filter((p) => (p.method === 'gift') === gift)
    .reduce((a, p) => a + (p.direction === 'in' ? 1n : -1n) * toFils(p.amount), 0n))
  const all = pos(returned - toFils(balance))
  const now = returned > 0n ? min(all, returned) : all    // an older debt may be on its way back online: it has its own button
  const byHand = min(now, paid(false))                    // a gift card's part never leaves the drawer
  return { now, byHand, toCard: min(now - byHand, paid(true)), cardMost: min(now, paid(true)) }
}
export type Due = ReturnType<typeof refundDue>

/** The amount the screen fills in by itself for a way of giving back. */
export const suggested = (way: Way, due: Due) => {
  const v = way === 'gift' ? due.cardMost : way === 'cash' || way === 'store' ? due.byHand : 0n
  return v > 0n ? fromFils(v) : ''
}

/** What to send: null = nothing goes back now, 'missing' = still to be chosen or typed. */
export function refundBody(way: Way, typed: string, due: Due): { method: string; amount: string; reference: string } | null | 'missing' {
  if (due.now <= 0n) return null
  const send = (method: string, amount: bigint) => ({ method, amount: fromFils(amount), reference: '' })
  // what a card paid goes back to it by itself, whatever is decided about the rest
  if (due.byHand <= 0n || way === 'none') return due.toCard > 0n ? send('gift', due.toCard) : null
  const value = safeFils(typed)
  if (!way || value <= 0n) return 'missing'
  return send(way, way !== 'gift' && value === due.byHand ? due.now : value)     // the server splits it between the drawer and the card
}
