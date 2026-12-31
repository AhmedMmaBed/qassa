/** KUW1's falcon: it brings each page in. The picture and the symbols around it are the page's own. Decoration only: the page loads behind
 *  it, a touch sends it away, screen readers skip it, and it stays out for those who ask their device for less motion.
 *  The pictures are the website's own (frontend/site/assets/falcon). */
import { useEffect, useState } from 'react'
import logo from './assets/kuw1-dark.svg'   // the bar it sits on is always dark
import face from './assets/falcon/face.webp'
import grocery from './assets/falcon/grocery.webp'
import loyalty from './assets/falcon/loyalty.webp'
import reports from './assets/falcon/reports.webp'
import retail from './assets/falcon/retail.webp'
import stock from './assets/falcon/stock.webp'
import success from './assets/falcon/success.webp'
import support from './assets/falcon/support.webp'
import till from './assets/falcon/till.webp'
import warning from './assets/falcon/warning.webp'
import { Icon } from './components/ui'

const POSES = { face, grocery, loyalty, reports, retail, stock, success, support, till, warning }
export type Pose = keyof typeof POSES
/** A page without a picture of its own takes its module's. */
const OF_PAGE: Record<string, Pose> = {
  '/home': 'face', '/company': 'face', '/pos': 'till', '/invoices': 'success', '/products': 'grocery', '/customers': 'support', '/gift-cards': 'retail', '/feedback': 'success',
  '/offline-receipts': 'warning', '/devices': 'till', '/till-settings': 'till', '/whatsapp': 'support', '/support': 'support', '/subscription': 'success', '/online-payments': 'till',
}
const OF_MODULE: Record<string, Pose> = { sales: 'till', till: 'till', stock: 'stock', buying: 'retail', customers: 'loyalty', staff: 'support', books: 'reports', reports: 'reports', setup: 'face' }
export const poseOf = (path: string, module?: string): Pose => OF_PAGE[path] ?? OF_MODULE[module ?? ''] ?? 'face'

export const ENTRANCE_MS = 1150
const still = () => matchMedia('(prefers-reduced-motion: reduce)').matches

/** Plays when `at` changes, not when the app opens, nor on the way back to a page still open (`quiet`). It is drawn together with the new page, so the page is never seen before it. */
export function Entrance({ at, quiet, pose, icon, label }: { at: string; quiet?: boolean; pose: Pose; icon: string; label: string }) {
  const [last, setLast] = useState(at)
  const [on, setOn] = useState(false)
  if (at !== last) { setLast(at); setOn(!quiet && !still()) }
  useEffect(() => {
    if (!on) return
    const id = setTimeout(() => setOn(false), ENTRANCE_MS)
    return () => clearTimeout(id)
  }, [on, at])
  useEffect(() => { Object.values(POSES).forEach((src) => { new Image().src = src }) }, [])   // ready before they are needed
  if (!on) return null
  return <div className="enter" key={at} aria-hidden="true" onPointerDown={() => setOn(false)}>
    <div className="enter-in">
      {[0, 1, 2, 3, 4, 5].map((i) => <span key={i} className={`enter-s s${i}`}><Icon name={icon} /></span>)}
      <img src={POSES[pose]} alt="" draggable={false} />
      <b className="enter-l"><Icon name={icon} />{label}</b>
    </div>
  </div>
}

export function Kuw1Logo() {
  return <span className="kuw1"><img src={logo} alt="KUW1" width={83} height={26} /></span>
}
/** On the first page of a shop and beside the sign-in form. */
export const Falcon = ({ pose = 'face' }: { pose?: Pose }) => <img className="falcon" src={POSES[pose]} alt="" draggable={false} />
