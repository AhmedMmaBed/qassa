/** A branch keeps only what it decided for itself; the rest follows the company, now and when the company changes it. */
import type { TillSwitch } from '../pages/Settings'

export type Switches = Partial<Record<TillSwitch, boolean>>
export type BranchTill = { id: number; name_ar: string; name_en: string; own: Switches }

export const inForce = (company: Switches, b?: BranchTill): Switches => ({ ...company, ...b?.own })
/** What to save for a branch: null when it is again what the company has. */
export const branchValue = (company: Switches, k: TillSwitch, on: boolean): boolean | null => (on === !!company[k] ? null : on)
