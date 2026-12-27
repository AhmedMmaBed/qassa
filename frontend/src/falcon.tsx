/** KUW1's falcon: one on a screen, in the pose of the work at hand. It is decoration, so screen readers skip it, and it stands still for
 *  those who ask their device for less motion. The pictures are the website's own (frontend/site/assets/falcon). */
import dark from './assets/kuw1-dark.svg'
import logo from './assets/kuw1.svg'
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

const POSES = { face, grocery, loyalty, reports, retail, stock, success, support, till, warning }
export type Pose = keyof typeof POSES

const OF_MODULE: Record<string, Pose> = { sales: 'till', stock: 'stock', buying: 'retail', customers: 'loyalty', staff: 'support', books: 'reports', reports: 'reports', setup: 'success' }
export const poseOf = (module?: string, path?: string): Pose => (path === '/support' ? 'support' : path === '/devices' ? 'till' : (module && OF_MODULE[module]) || 'till')
const FOOD = ['grocery', 'minimarket', 'supermarket', 'hypermarket', 'convenience', 'bakery']
/** The falcon that greets a shop holds what the shop sells. */
export const poseOfShop = (activity?: string): Pose => (activity ? (FOOD.includes(activity) ? 'grocery' : 'retail') : 'till')

/** A new pose is a new picture (key), so it hops in again. */
export function Falcon({ pose, size, className = '' }: { pose: Pose; size: number; className?: string }) {
  return <span className={`falcon ${className}`} aria-hidden="true" style={{ width: size, height: size }}><img key={pose} src={POSES[pose]} alt="" draggable={false} /></span>
}

export function Kuw1Logo() {
  return <picture className="kuw1"><source srcSet={dark} media="(prefers-color-scheme: dark)" /><img src={logo} alt="KUW1" width={83} height={26} /></picture>
}
