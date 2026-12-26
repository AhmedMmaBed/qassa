import { toFils } from './money'

/** A sale above the limit takes no cash at all, not even part of it. No limit, or 0, means any amount. */
export function overCashLimit(total?: string, limit?: string) {
  const max = limit ? toFils(limit) : 0n
  return max > 0n && toFils(total ?? '0') > max
}
