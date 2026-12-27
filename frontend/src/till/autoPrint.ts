import { useRef } from 'react'
import type { Invoice } from '../api/client'
import { direct, openDrawer, type Device } from '../hardware/hardware'
import { inApp, printReceipt } from '../print'

/** What the till does by itself once the receipt of a new sale is on the screen, as the printer's settings say. The tablet app prints its own way. */
export function useAutoPrint(p: Device | null) {
  const handled = useRef(0)
  return (inv: Invoice) => {
    if (handled.current === inv.id) return      // one receipt, one print, one opening of the drawer
    handled.current = inv.id
    const cash = inv.payments.some((x) => x.method === 'cash' && x.direction === 'in')
    if (inApp() || !direct(p)) return
    if (p.settings.auto) printReceipt(() => undefined, { drawer: cash }).catch(() => undefined)
    else if (p.settings.drawer && cash) openDrawer(p).catch(() => undefined)
  }
}
