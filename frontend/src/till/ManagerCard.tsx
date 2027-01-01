/** The manager's card at the till (D-019): the cashier asks, the manager scans the card, and the server decides. */
import { useQuery } from '@tanstack/react-query'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { useTranslation } from 'react-i18next'
import { api, ApiError } from '../api/client'
import { useAuth } from '../auth'
import { ErrorText } from '../components/ErrorText'
import { useSave } from '../components/hooks'
import { Dialog, Icon, useToast } from '../components/ui'
import { barPath, bars } from '../hardware/barcode'
import { useSalonSettings } from '../pages/Settings'
import { cardDigits, cardPin, cardRule, type CardAction, type CardHeaders } from './cardRules'

/** `ask` runs the action at once for whoever may do it alone; for anyone else it opens the window for the card first.
 *  An action that answers with a promise keeps the window open until the server has agreed. */
export function useManagerCard(branchId: number | undefined) {
  const { can } = useAuth()
  const settings = useSalonSettings(branchId).data
  const [want, setWant] = useState<{ action: CardAction; run: (h: CardHeaders) => void | Promise<unknown>; detail?: string } | null>(null)
  const rule = (a: CardAction) => cardRule(a, settings, can)
  const ask = (action: CardAction, run: (h: CardHeaders) => void | Promise<unknown>, detail?: string) => { if (rule(action) === 'card') setWant({ action, run, detail }); else void run({}) }
  const dialog: ReactNode = want && <CardDialog action={want.action} detail={want.detail} pin={cardPin(want.action, settings)} run={want.run} onClose={() => setWant(null)} />
  return { ask, rule, dialog, open: !!want }
}

function CardDialog({ action, detail, pin, run, onClose }: { action: CardAction; detail?: string; pin: boolean; run: (h: CardHeaders) => void | Promise<unknown>; onClose: () => void }) {
  const { t } = useTranslation()
  const [card, setCard] = useState('')
  const [code, setCode] = useState('')
  const [err, setErr] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)
  const pinRef = useRef<HTMLInputElement>(null)
  const cardRef = useRef<HTMLInputElement>(null)
  useEffect(() => { const h = window.setTimeout(() => cardRef.current?.focus(), 50); return () => window.clearTimeout(h) }, [])
  const go = async () => {
    if (busy || !card) return
    if (pin && code.length < 4) { pinRef.current?.focus(); return }
    setBusy(true); setErr(null)
    try { await run({ 'X-Manager-Card': card, ...(pin ? { 'X-Manager-Pin': code } : {}) }); onClose() }
    catch (e) {
      setErr(e); setCode(''); setBusy(false)
      const again = e instanceof ApiError && ['card_pin_wrong', 'card_pin_needed'].includes(e.code)
      if (!again) setCard('')
      window.setTimeout(() => (again ? pinRef : cardRef).current?.focus(), 50)
    }
  }
  return <Dialog open title={t('mcard.title')} onClose={onClose} onSubmit={go} submitLabel={t('till.approve')} busy={busy || !card || (pin && code.length < 4)}>
    <div className="notice info"><Icon name="shield" /><span>{t(`mcard.for.${action}`)}{detail && <><br /><b>{detail}</b></>}</span></div>
    <label className="field">{t('mcard.scan')}<input ref={cardRef} className="input" dir="ltr" type="password" inputMode="numeric" autoComplete="off" name="manager-card" value={card}
      onChange={(e) => setCard(cardDigits(e.target.value))} onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); void go() } }} /></label>
    {pin && <label className="field">{t('till.pin')}<input ref={pinRef} className="input" dir="ltr" type="password" inputMode="numeric" autoComplete="off" name="manager-pin" maxLength={6} value={code}
      onChange={(e) => setCode(e.target.value.replace(/\D/g, ''))} onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); void go() } }} /></label>}
    <ErrorText error={err} />
  </Dialog>
}

type Card = { id: number; name: string; role_ar: string; role_en: string; branches_ar: string[]; branches_en: string[]; version: number; stopped: boolean; has_pin: boolean; two_step: boolean; locked: boolean; code?: string }

/** Every manager's card, ready to print; with a branch, only those that work there. Shown on the till settings screen once the card is switched on. */
export function ManagerCards({ pin, branchId }: { pin: boolean; branchId?: number }) {
  const { t, i18n } = useTranslation()
  const en = i18n.language === 'en'
  const toast = useToast()
  const { membership } = useAuth()
  const q = useQuery({ queryKey: ['manager-cards', branchId], queryFn: () => api<Card[]>(`/manager-cards${branchId ? `?branch_id=${branchId}` : ''}`) })
  const [shown, setShown] = useState<Card | null>(null)
  const [renew, setRenew] = useState<Card | null>(null)
  const [printing, setPrinting] = useState(false)
  const s = useSave<Card>([['manager-cards']], (c) => { setRenew(null); if (c.code) setShown(c); else toast(t('common.saved')) })
  useEffect(() => {
    if (!printing) return
    const done = () => setPrinting(false)
    document.body.classList.add('labels')      // only the card goes on the paper, as with the labels
    window.addEventListener('afterprint', done, { once: true })
    window.print()
    return () => { window.removeEventListener('afterprint', done); document.body.classList.remove('labels') }
  }, [printing])
  const act = (c: Card, a: string) => s.save({ path: `/manager-cards/${c.id}/${a}` })
  const places = (c: Card) => (en ? c.branches_en : c.branches_ar).join('، ') || t('mcard.allBranches')
  const line = shown?.code ? bars(shown.code) : null
  const face = shown && line && <div id="receipt"><div className="rc"><b>{membership?.tenant_name}</b><div>{t('mcard.title')}</div></div>
    <div className="rc"><b style={{ fontSize: 18 }}>{shown.name}</b><div className="cap">{en ? shown.role_en : shown.role_ar} · {places(shown)}</div></div>
    <svg role="img" aria-label={t('mcard.title')} viewBox={`-10 0 ${line.length + 20} 40`} style={{ width: '100%', background: '#fff', display: 'block', margin: '10px 0' }} shapeRendering="crispEdges"><path d={barPath(line, 40)} fill="#000" /></svg>
    <div className="rc cap">{t('mcard.no', { id: shown.id, n: shown.version })}</div></div>
  return <div className="card" style={{ maxWidth: 620, marginTop: 14 }}>
    <h3>{t('mcard.cards')}</h3><p className="small muted">{t('mcard.cardsHelp')}</p>
    <ErrorText error={q.error || (renew ? null : s.error)} />
    <div className="list">{q.data?.map((c) => <div className="li" key={c.id} style={{ flexWrap: 'wrap' }}><div className="grow"><b>{c.name}</b> {c.stopped && <span className="pill bad">{t('mcard.stopped')}</span>}
      <div className="cap muted">{en ? c.role_en : c.role_ar} · {places(c)}</div>
      {c.two_step ? <div className="cap muted">{t('mcard.twoStep')}</div> : pin && !c.has_pin && <span className="pill warn">{t('mcard.noPin')}</span>}</div>
      {c.locked && !c.two_step && <span className="cap muted">{t('mcard.locked')}</span>}
      {!c.two_step && !c.locked && <>
        {!c.stopped && <button type="button" className="btn sm primary" disabled={s.busy} onClick={() => act(c, 'print')}><Icon name="printer" />{t('mcard.print')}</button>}
        <button type="button" className="btn sm" disabled={s.busy} onClick={() => { s.reset(); setRenew(c) }}>{t('mcard.renew')}</button>
        <button type="button" className="btn sm ghost" disabled={s.busy} onClick={() => act(c, c.stopped ? 'start' : 'stop')}>{t(c.stopped ? 'mcard.start' : 'mcard.stop')}</button></>}</div>)}</div>
    {q.data?.length === 0 && <div className="empty">{t('mcard.none')}</div>}
    <Dialog open={!!renew} title={t('mcard.renew')} onClose={() => setRenew(null)} onSubmit={() => act(renew!, 'renew')} submitLabel={t('mcard.renew')} busy={s.busy}><p>{t('mcard.renewHelp', { name: renew?.name ?? '' })}</p><ErrorText error={s.error} /></Dialog>
    {shown && <Dialog open title={t('mcard.title')} onClose={() => setShown(null)}>{face}<div className="notice">{t('mcard.keepSafe')}</div>
      <div className="row"><button type="button" className="btn primary" onClick={() => setPrinting(true)}><Icon name="printer" />{t('inv.print')}</button></div></Dialog>}
    {printing && createPortal(<div className="labsheet"><div style={{ width: '72mm', margin: '0 auto', color: '#000' }}>{face}</div></div>, document.body)}
  </div>
}
