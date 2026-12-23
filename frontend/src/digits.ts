/** Arabic keyboards type ١٢٫٥٠٠: number fields accept it and show 12.500, which is what the money code and the API read. */
export const latinDigits = (s: string) => s
  .replace(/[٠-٩]/g, (d) => String(d.charCodeAt(0) - 0x660))
  .replace(/[۰-۹]/g, (d) => String(d.charCodeAt(0) - 0x6f0))
  .replace(/٫/g, '.')
  .replace(/٬/g, '')

/** Rewrites the field before React reads it. The prototype's setter is used so that React still sees a change. */
export function acceptArabicDigits(doc: Document) {
  doc.addEventListener('input', (e) => {
    const el = e.target
    if (!(el instanceof HTMLInputElement) || !['decimal', 'numeric'].includes(el.inputMode)) return
    const v = latinDigits(el.value)
    if (v === el.value) return
    const caret = (el.selectionStart ?? v.length) - (el.value.length - v.length)
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(el, v)
    el.setSelectionRange(caret, caret)
  }, true)
}
