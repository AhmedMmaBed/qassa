import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, ApiError } from '../api/client'
import { here } from '../base'
import { LangToggle } from '../components/ErrorText'
import { Icon, useBizTheme } from '../components/ui'
import { Falcon } from '../falcon'
import { formatKWD } from '../money'
import { trimQty } from '../till/cart'
import { NOTHING, type Shown } from './publish'

type Info = { shop: string; branch_ar: string; branch_en: string; state: Partial<Shown> & { status: Shown['status'] } }

/** What the customer sees: /display/<key> on a separate tablet, or /display?channel=... in a second window of the till. */
export default function CustomerDisplay() {
  const { t, i18n } = useTranslation()
  useBizTheme('retail')      // only the shops' till has this screen
  const lang = i18n.language as 'ar' | 'en'
  const token = here().split('/')[2] || ''
  const name = new URLSearchParams(window.location.search).get('channel') ?? ''
  const [info, setInfo] = useState<Info | null>(null)
  const [gone, setGone] = useState(false)
  const [lost, setLost] = useState(false)
  const list = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!token) {
      if (!name.startsWith('qassa.display.')) { setGone(true); return }
      const c = new BroadcastChannel(name)
      c.onmessage = (e) => { if (e.data?.state) setInfo(e.data as Info) }
      c.postMessage('hello')
      return () => c.close()
    }
    let h = 0, alive = true
    const ask = async () => {
      let wait = 1500
      try { const r = await api<Info>(`/public/display/${encodeURIComponent(token)}`); if (alive) { setInfo(r); setLost(false); setGone(false) } }
      catch (e) { if (alive) { if (e instanceof ApiError && e.status === 404) { setGone(true); wait = 30000 } else { setLost(true); wait = 5000 } } }
      if (alive) h = window.setTimeout(ask, wait)
    }
    ask()
    return () => { alive = false; window.clearTimeout(h) }
  }, [token, name])
  useEffect(() => {      // a customer's screen does not go to sleep
    let lock: { release: () => Promise<void> } | null = null
    const keep = () => { if (document.visibilityState === 'visible') (navigator as unknown as { wakeLock?: { request: (x: string) => Promise<typeof lock> } }).wakeLock?.request('screen').then((l) => { lock = l }).catch(() => undefined) }
    keep(); document.addEventListener('visibilitychange', keep)
    return () => { document.removeEventListener('visibilitychange', keep); lock?.release().catch(() => undefined) }
  }, [])
  const s: Shown = { ...NOTHING, ...info?.state }
  const n = s.lines.length
  useEffect(() => { list.current?.scrollTo({ top: list.current.scrollHeight }) }, [n])
  const branch = info && ((lang === 'en' && info.branch_en) || info.branch_ar)
  return <div className={`cdisp ${s.status}`}>
    <header><div><b>{info?.shop ?? t('app.name')}</b><span>{branch}</span></div>
      <div className="row"><LangToggle className="btn sm ghost" /><button type="button" className="btn sm ghost" aria-label={t('cdisp.full')} title={t('cdisp.full')} onClick={() => { if (document.fullscreenElement) document.exitFullscreen(); else document.documentElement.requestFullscreen?.() }}><Icon name="maximize" /></button></div></header>
    {gone ? <main className="hello"><h1>{t('cdisp.gone')}</h1><p>{t('cdisp.goneHelp')}</p></main>
      : s.status === 'paid' ? <main className="hello"><Falcon pose="success" /><h1>{t('cdisp.thanks')}</h1><p className="money big">{formatKWD(s.total, lang)}</p>
        {s.change !== '0.000' && <p>{t('pos.change')}: <b className="money">{formatKWD(s.change, lang)}</b></p>}</main>
      : s.status === 'cart' && n > 0 ? <main className="bill"><div className="lines" ref={list}>{s.lines.map((l, i) => <div className="l" key={i}><div><b>{l.name}</b><span><bdi>{trimQty(l.qty)}</bdi> <bdi>{l.unit}</bdi> × <span className="money">{formatKWD(l.price, lang)}</span></span></div><b className="money">{formatKWD(l.total, lang)}</b></div>)}</div>
        <aside>{s.offers.map((o, i) => <div className="o" key={i}><span><Icon name="tag" /> {o.name}</span><span className="money">-{formatKWD(o.amount, lang)}</span></div>)}
          {s.discount !== '0.000' && <><div className="o"><span>{t('pos.subtotal')}</span><span className="money">{formatKWD(s.subtotal, lang)}</span></div><div className="o"><span>{t('pos.discount')}</span><span className="money">-{formatKWD(s.discount, lang)}</span></div></>}
          <div className="t"><span>{t('pos.total')}</span><b className="money" aria-live="polite">{formatKWD(s.total, lang)}</b></div></aside></main>
      : <main className="hello"><Falcon pose="till" /><h1>{t('cdisp.welcome', { shop: info?.shop ?? '' })}</h1><p>{t('cdisp.welcomeSub')}</p></main>}
    {lost && <footer><Icon name="alert" /> {t('cdisp.lost')}</footer>}
  </div>
}
