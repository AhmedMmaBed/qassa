/** Cash to the nearest 5 fils (D-024), where the company switched it on. The invoice stays as it is: a cash row carries the money that
 *  really moves and, apart, how much of it is rounding. The server works both out again (pos/services/rounding.py). */
import { fromFils, safeFils } from '../money'

type Row = { method: string; amount: string }
const nearest = (v: bigint) => ((v + 2n) / 5n) * 5n
const inCash = (rows: Row[]) => rows.filter((r) => r.method === 'cash').reduce((a, r) => a + safeFils(r.amount), 0n)

/** What rounding adds to (or takes from) the cash of these rows. Nothing unless they pay all of what is due. */
export function cashExtra(rows: Row[], due: bigint, on?: boolean): bigint {
  const cash = inCash(rows)
  return on && cash >= 5n && rows.reduce((a, r) => a + safeFils(r.amount), 0n) === due ? nearest(cash) - cash : 0n
}

/** The rows as they are sent: the largest cash row carries the rounding. */
export function roundCash<T extends Row>(rows: T[], due: bigint, on?: boolean): (T & { rounding?: string })[] {
  const extra = cashExtra(rows, due, on)
  if (!extra) return rows
  const big = rows.filter((r) => r.method === 'cash').reduce((a, r) => (safeFils(r.amount) > safeFils(a.amount) ? r : a))
  return rows.map((r) => (r === big ? { ...r, amount: fromFils(safeFils(r.amount) + extra), rounding: fromFils(extra) } : r))
}

export type Paid = { method: string; direction: string; amount: string; rounding?: string }
/** What a payment settles of its invoice. */
export const settled = (p: Paid) => safeFils(p.amount) - safeFils(p.rounding ?? '0')
/** The rounding of what was paid, one line of a receipt. A refund shows its own, next to the cash given back. */
export const roundingOf = (payments: Paid[]) => payments.reduce((a, p) => a + (p.direction === 'in' ? safeFils(p.rounding ?? '0') : 0n), 0n)

/** The cash to hand over when `due` goes back in cash: the server's own rule, so that the cashier sees it before pressing. */
export function cashBack(payments: Paid[], due: bigint, tip: string, on?: boolean): bigint {
  if (due <= 0n || (!on && !payments.some((p) => safeFils(p.rounding ?? '0') !== 0n))) return due
  const sum = (dir: string, of: (p: Paid) => bigint, cashOnly = true) => payments.filter((p) => p.direction === dir && (!cashOnly || p.method === 'cash')).reduce((a, p) => a + of(p), 0n)
  const amount = (p: Paid) => safeFils(p.amount)
  const given = sum('out', amount), all = sum('out', settled) + due
  let cash = nearest(all) - given
  if (payments.every((p) => p.method === 'cash')) {
    const left = sum('in', amount) - given
    cash = safeFils(tip) === 0n && all === sum('in', settled, false) ? left : cash < left ? cash : left
  }
  if (cash < 0n) cash = 0n
  const off = cash - due
  return off < 5n && off > -5n ? cash : due
}
