import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Dialog, Icon, useToast } from '../components/ui'
import { formatKWD } from '../money'
import { deliver, dismiss, hasListener, isFlying, listener, park, type Sent } from './sent'
import { post, useSent } from './useCheckout'

const EVERY = 10_000, ASK_ALONE = 10 * 60_000      // after that the cashier says when: the customer may have left
const time = (x: Sent, lang: string) => new Date(x.at).toLocaleTimeString(lang === 'ar' ? 'ar-KW' : 'en-GB', { hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Kuwait' })

/** Over the till while the last sale's answer is missing: it asks again by itself, and the cashier can go on to the next customer. */
export function LostAnswer({ place, onPark }: { place: string; onPark: () => void }) {
  const { t, i18n } = useTranslation()
  const [n, setN] = useState(0)
  const x = useSent(place).find((s) => !s.parked && !s.error)
  const key = x?.key, busy = !!key && isFlying(key), lost = !!x && !busy, ready = hasListener(place)
  const [asked, setAsked] = useState('')      // keeps the window still while it asks again
  const again = async () => {
    if (!x || !ready) return
    setAsked(x.key)
    const to = listener(place)
    try { const inv = await deliver(place, x, post); if (inv) (listener(place) ?? to)?.sold(inv) } catch (e) { (listener(place) ?? to)?.refused(e) }
  }
  const latest = useRef(again); latest.current = again
  const at = x?.at ?? 0
  useEffect(() => {
    if (!key || !ready) return
    const id = window.setInterval(() => { if (Date.now() - at < ASK_ALONE && !isFlying(key)) latest.current() }, EVERY)
    return () => window.clearInterval(id)
  }, [key, at, ready])
  if (!x || !(lost || asked === x.key)) return null
  return <Dialog key={n} open title={t('lost.title')} onClose={() => setN(n + 1)}>
    <div className="notice bad"><Icon name="alert" /><span>{t('lost.what')}</span></div>
    <p><b className="money">{formatKWD(x.total, i18n.language as 'ar' | 'en')}</b> · <bdi>{time(x, i18n.language)}</bdi></p>
    <p className="muted">{t('lost.safe')}</p>
    <div className="row"><button type="button" className="btn primary" disabled={busy || !ready} onClick={again}>{busy ? t('common.loading') : t('lost.again')}</button>
      <button type="button" className="btn" disabled={busy} onClick={() => { park(place, x); onPark() }}>{t('lost.next')}</button></div>
    <p className="cap muted">{t('lost.nextHint')}</p>
  </Dialog>
}

/** Sales put aside without an answer: asked about until each is settled. One that was refused stays until somebody has read it. */
export function ParkedSales({ place, online }: { place: string; online: boolean }) {
  const { t, i18n } = useTranslation()
  const toast = useToast()
  const list = useSent(place).filter((x) => x.parked)
  const open = list.filter((x) => !x.error)
  const run = async () => { for (const x of open) await deliver(place, x, post).then((inv) => { if (inv) toast(t('lost.saved', { n: inv.number })) }).catch(() => undefined) }
  const latest = useRef(run); latest.current = run
  const any = open.length > 0
  useEffect(() => {
    if (!online || !any) return
    latest.current()
    const id = window.setInterval(() => latest.current(), 30_000)
    return () => window.clearInterval(id)
  }, [online, any])
  return <>{list.map((x) => <div key={x.key} className={`notice ${x.error ? 'bad' : ''}`} style={{ margin: '12px 16px 0' }}><Icon name="alert" />
    <span className="grow">{t(x.error ? 'lost.refused' : 'lost.waiting', { total: formatKWD(x.total, i18n.language as 'ar' | 'en'), time: time(x, i18n.language) })}{x.error && ` ${t(i18n.exists(`errors.${x.error}`) ? `errors.${x.error}` : 'errors.unknown')}`}</span>
    {x.error && <button className="btn sm" onClick={() => dismiss(place, x)}>{t('lost.read')}</button>}</div>)}</>
}
