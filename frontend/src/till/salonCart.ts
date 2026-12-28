/** The salon till's cart kept on the device, so that a reload or a closed page does not lose the invoice being prepared.
 *  Numbers and the coupon's code only: the customer and the booking are asked for again, no name or phone stays on a shared computer. */
export type KeptLine = { key: string; kind: 'service' | 'product' | 'package'; id: number; staff_id: number | null; qty: number; discount: string; redeem_package_id: number | null; unit_price?: string }
/** `key` is the idempotency key: if the sale went through and only its answer was lost, paying again gives the same invoice. */
export type KeptCart = { at: number; key: string; lines: KeptLine[]; customer: number | null; beneficiary: number | null; appointment: number | null; coupon: string; points: string; tip: string; tipStaff: number | null; invStaff: number | null }

export const KEEP_FOR = 12 * 3600e3      // yesterday's cart is not today's customer

export const cartKey = (tenant: number | undefined, branch: number | undefined, user: number | undefined) => `qassa.salon-cart.${tenant}.${branch}.${user}`

export function readCart(raw: string | null, now: number): KeptCart | null {
  try {
    const c = JSON.parse(raw ?? 'null') as KeptCart | null
    return c && typeof c.key === 'string' && Array.isArray(c.lines) && c.lines.length > 0 && now - c.at < KEEP_FOR && c.at <= now + 60e3 ? c : null
  } catch { return null }
}

export const loadCart = (place: string) => { try { return readCart(localStorage.getItem(place), Date.now()) } catch { return null } }
export const storeCart = (place: string, c: Omit<KeptCart, 'at'>) => {
  try { if (c.lines.length) localStorage.setItem(place, JSON.stringify({ at: Date.now(), ...c })); else localStorage.removeItem(place) } catch { /* private mode */ }
}
export const dropCart = (place: string) => { try { localStorage.removeItem(place) } catch { /* private mode */ } }

/** A package or points belong to a customer: without them the lines go back to their price. */
export const withoutCustomer = (c: KeptCart): KeptCart => ({ ...c, customer: null, beneficiary: null, points: '', lines: c.lines.map((l) => ({ ...l, redeem_package_id: null })) })
