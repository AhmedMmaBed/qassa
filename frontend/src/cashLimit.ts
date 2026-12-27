import { fromFils, toFils } from './money'

/** A sale above the limit takes no cash at all, not even part of it. No limit, or 0, means any amount. */
export function overCashLimit(total?: string, limit?: string) {
  const max = limit ? toFils(limit) : 0n
  return max > 0n && toFils(total ?? '0') > max
}

export type CashRule = { mode: 'none' | 'whole' | 'part'; amount: string }

/** The shop's rules (the server decides; this warns the cashier first): an error code and its amount, or null. The strictest speaks. */
export function cashProblem(rules: CashRule[] | undefined, total: bigint, cash: bigint): { code: string; limit?: string } | null {
  if (!rules?.length || cash <= 0n) return null
  if (rules.some((r) => r.mode === 'none')) return { code: 'cash_not_accepted' }
  const least = (mode: string) => rules.filter((r) => r.mode === mode).map((r) => toFils(r.amount)).reduce<bigint | null>((a, b) => (a === null || b < a ? b : a), null)
  const whole = least('whole'), part = least('part')
  if (whole !== null && total > whole) return { code: 'cash_over_limit', limit: fromFils(whole) }
  return part !== null && cash > part ? { code: 'cash_part_over_limit', limit: fromFils(part) } : null
}
