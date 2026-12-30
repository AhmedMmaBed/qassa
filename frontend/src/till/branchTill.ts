/** A branch keeps only what it decided for itself; the rest follows the company, now and when the company changes it. */
import type { TillSwitch } from '../pages/Settings'

/** Settings that are not on or off: a choice, or an amount as text. */
export type TillChoice = 'till_shift_end' | 'till_variance_limit'
export type Switches = Partial<Record<TillSwitch, boolean> & Record<TillChoice, string>>
export type BranchTill = { id: number; name_ar: string; name_en: string; own: Switches }

export const inForce = (company: Switches, b?: BranchTill): Switches => ({ ...company, ...b?.own })
/** What to save for a branch: null when it is again what the company has. */
export const branchValue = <T extends boolean | string>(company: Switches, k: TillSwitch | TillChoice, v: T): T | null => (v === (company[k] ?? (typeof v === 'string' ? '' : false)) ? null : v)
