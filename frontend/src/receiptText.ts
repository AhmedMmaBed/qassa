/** Fields the salon may put in the printed receipt's top and bottom text. Unknown {words} are left as typed. */
export const RECEIPT_FIELDS = ['salon', 'branch', 'customer', 'number', 'date', 'total', 'cr'] as const
export type ReceiptValues = Partial<Record<(typeof RECEIPT_FIELDS)[number], string>>

export function fillReceipt(text: string | undefined, v: ReceiptValues): string {
  return (text ?? '').replace(/\{(\w+)\}/g, (m, k: string) => (k in v ? (v as Record<string, string>)[k] ?? '' : m)).trim()
}
