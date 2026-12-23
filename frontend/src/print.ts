/** Printing from the Qassa POS tablet app: inside the app, receipts go straight to the salon's receipt printer
 *  (the app draws them and sends them over Bluetooth, the network or USB); in a browser, the usual print dialog. */
export type Row = { k: 'c' | 'r' | 'hr'; t?: string; l?: string; r?: string; b?: boolean; s?: boolean }
type Bridge = { postMessage: (m: string) => void }
declare global { interface Window { QassaPrinter?: Bridge; __qassaPrinted?: (ok: boolean, msg: string) => void } }

export const inApp = () => typeof window !== 'undefined' && !!window.QassaPrinter

const txt = (e: Element) => (e.textContent ?? '').replace(/\s+/g, ' ').trim()

/** Turn the #receipt markup (.rc centred blocks, .r two-column rows, hr rules) into rows the app can print. */
export function receiptRows(root: Element): Row[] {
  const rows: Row[] = []
  const walk = (el: Element) => {
    for (const c of Array.from(el.children)) {
      if ((c as HTMLElement).hidden) continue
      const cls = c.classList
      if (c.tagName === 'HR') rows.push({ k: 'hr' })
      else if (cls.contains('r')) {
        const parts = Array.from(c.children)
        if (parts.length >= 2) rows.push({ k: 'r', l: txt(parts[0]), r: txt(parts[parts.length - 1]), b: !!c.querySelector('b'), s: cls.contains('cap') })
        else if (txt(c)) rows.push({ k: 'c', t: txt(c) })
      } else if (cls.contains('rc')) {
        const kids = Array.from(c.children)
        if (kids.length === 0 || kids.every((k) => ['BDI', 'SPAN'].includes(k.tagName))) { if (txt(c)) rows.push({ k: 'c', t: txt(c), s: cls.contains('cap') }) }
        else for (const k of kids) if (txt(k)) rows.push({ k: 'c', t: txt(k), b: k.tagName === 'B', s: k.classList.contains('cap') })
      } else if (c.tagName === 'DIV' && c.children.length && !cls.contains('notice')) walk(c)
      else if (txt(c)) rows.push({ k: 'c', t: txt(c), b: c.tagName === 'B', s: cls.contains('cap') || cls.contains('small') })
    }
  }
  walk(root)
  return rows
}

/** A printer the web page reaches by itself (USB, serial, or the shop's bridge program). Set by HardwareHost; it says what
 *  went wrong itself, and answers false so that the browser's print window takes over. */
type Direct = (rows: Row[], o: { drawer: boolean }) => Promise<boolean>
let direct: Direct | null = null
export const setDirectPrinter = (f: Direct | null) => { direct = f }

/** Print the receipt shown on screen: through the app when there is one, else a connected printer, else the browser's dialog (fallback). */
export function printReceipt(fallback: () => void, o: { drawer?: boolean } = {}): Promise<void> {
  if (!inApp()) {
    const now = document.querySelector('dialog[open] #receipt') ?? document.querySelector('.card #receipt') ?? document.querySelector('#receipt')
    if (direct && now) return direct(receiptRows(now), { drawer: !!o.drawer }).then((ok) => { if (!ok) fallback() })
    fallback(); return Promise.resolve()
  }
  const root = document.querySelector('dialog[open] #receipt') ?? document.querySelector('.card #receipt') ?? document.querySelector('#receipt')
  if (!root) return Promise.reject(new Error('no receipt'))
  return new Promise((resolve, reject) => {
    window.__qassaPrinted = (ok, msg) => (ok ? resolve() : reject(new Error(msg || 'print failed')))
    window.QassaPrinter!.postMessage(JSON.stringify({ rows: receiptRows(root) }))
  })
}
