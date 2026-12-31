/** Paying with one press (D-023): the whole amount in cash, exactly, or on the KNET machine. */
import type { Payment } from './cart'

export type Quick = 'cash' | 'knet'

/** The approval number already typed for KNET. A transfer's or another card's number is never taken for it. */
export const knetNumber = (method: string, reference: string) => (method === 'knet' ? reference.trim() : '')

/** The shop's approval number must be typed first: the press opens its box and sells nothing. */
export const asksNumber = (m: Quick, needed: boolean, number: string) => m === 'knet' && needed && !number

/** The one payment row the press stands for. No amount: whatever the invoice comes to. */
export const oneRow = (m: Quick, number: string, key: string = crypto.randomUUID()): Payment[] => [{ key, method: m, amount: null, reference: m === 'knet' ? number : '' }]

export const askNumber = () => window.setTimeout(() => document.getElementById('knet-ref')?.focus(), 30)      // once its box is on the screen
