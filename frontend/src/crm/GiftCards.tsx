/** Gift cards: sold and spent at the till, looked after here. The full code is shown once, on the day it is made. */
import { useQuery } from '@tanstack/react-query'
import QRCode from 'qrcode'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import { useAuth } from '../auth'
import { ErrorText } from '../components/ErrorText'
import { useDebounced } from '../till/useDebounced'
import { useSave } from '../components/hooks'
import { Dialog, Head, Icon, useToast } from '../components/ui'
import { formatKWD, toFils } from '../money'
import { printReceipt } from '../print'

export type Card = { id: number; last4: string; digital: boolean; amount: string; balance: string; status: 'active' | 'blocked' | 'void'; expires_on: string | null; expired: boolean; customer_name: string; recipient: string; message: string; created_at: string; code?: string }
export type NewCard = { key: string; amount: string; code: string; expires_on: string; recipient: string; message: string }
type Entry = { kind: 'sold' | 'spent' | 'refund' | 'returned' | 'moved'; amount: string; invoice: string; by: string; at: string }

export const cardReady = (c: NewCard) => { try { return toFils(c.amount) > 0n } catch { return false } }
export const cardBody = (c: NewCard) => ({ gift_card: { amount: c.amount, code: c.code.trim(), expires_on: c.expires_on || null, recipient: c.recipient.trim(), message: c.message.trim() } })

/** The paper given to the buyer: amount, code, QR. */
function Slip({ card }: { card: Card }) {
  const { t, i18n } = useTranslation()
  const { membership } = useAuth()
  const [qr, setQr] = useState('')
  useEffect(() => { if (card.code) QRCode.toDataURL(card.code, { width: 180, margin: 1 }).then(setQr).catch(() => setQr('')) }, [card.code])
  return <><div className="rc"><div><b>{membership?.tenant_name}</b></div><div><b>{t('gift.card')}</b></div>{card.recipient && <div>{t('gift.for', { name: card.recipient })}</div>}{card.message && <div>{card.message}</div>}</div><hr />
    <div className="r"><span>{t('gift.balance')}</span><b className="money">{formatKWD(card.balance, i18n.language as 'ar' | 'en')}</b></div>
    {card.expires_on && <div className="r"><span>{t('gift.validTo')}</span><bdi>{card.expires_on}</bdi></div>}
    <div className="rc">{card.code ? <>{qr && <img src={qr} alt="" width={150} height={150} style={{ display: 'block', margin: '6px auto' }} />}<b><bdi dir="ltr">{card.code}</bdi></b></> : <bdi dir="ltr">****{card.last4}</bdi>}</div></>
}

/** Cards just made. The code cannot be read again after a day, so it must be printed or copied now. */
export function CardSlips({ cards, error, onClose }: { cards: Card[] | null; error?: unknown; onClose: () => void }) {
  const { t } = useTranslation()
  const toast = useToast()
  const [printing, setPrinting] = useState(false)
  useEffect(() => {
    if (!printing) return
    const done = () => setPrinting(false)
    window.addEventListener('afterprint', done, { once: true })
    window.print()
    return () => window.removeEventListener('afterprint', done)
  }, [printing])
  const body = <div id="receipt">{cards?.map((c, i) => <div key={c.id}>{i > 0 && <hr />}<Slip card={c} /></div>)}</div>
  return <><Dialog open title={t('gift.card')} onClose={onClose}>
    <ErrorText error={error} />{!cards && !error && <p className="muted">{t('common.loading')}</p>}
    {cards && <>{body}{cards.some((c) => c.code) && <div className="notice"><Icon name="alert" />{t('gift.onceOnly')}</div>}
      <div className="row"><button type="button" className="btn primary" onClick={() => printReceipt(() => setPrinting(true)).catch(() => undefined)}><Icon name="printer" />{t('inv.print')}</button>
        {cards.some((c) => c.code) && <button type="button" className="btn" onClick={() => navigator.clipboard?.writeText(cards.map((c) => c.code).filter(Boolean).join('\n')).then(() => toast(t('usr.copied')))}><Icon name="copy" />{t('gift.copy')}</button>}</div></>}
  </Dialog><div id="printArea" hidden={!printing}>{printing && body}</div></>
}

/** The cards an invoice sold, after it is paid. */
export function InvoiceCards({ invoice, onClose }: { invoice: number; onClose: () => void }) {
  const q = useQuery({ queryKey: ['invoice-cards', invoice], staleTime: 0, gcTime: 0, queryFn: () => api<Card[]>(`/pos/invoices/${invoice}/gift-cards`, { method: 'POST' }) })
  return <CardSlips cards={q.data ?? null} error={q.error} onClose={onClose} />
}

/** Selling a card at the till. */
export function NewCardDialog({ onAdd, onClose }: { onAdd: (c: NewCard) => void; onClose: () => void }) {
  const { t, i18n } = useTranslation()
  const [f, setF] = useState<NewCard>(() => ({ key: crypto.randomUUID(), amount: '', code: '', expires_on: '', recipient: '', message: '' }))
  const [printed, setPrinted] = useState(false)
  return <Dialog open title={t('gift.sell')} onClose={onClose} submitLabel={t('gift.addToCart')} onSubmit={() => { if (cardReady(f)) onAdd(printed ? f : { ...f, code: '' }) }}>
    <div className="row">{['5.000', '10.000', '20.000', '50.000'].map((v) => <button type="button" key={v} className={`btn ${f.amount === v ? 'primary' : ''}`} onClick={() => setF({ ...f, amount: v })}>{formatKWD(v, i18n.language as 'ar' | 'en')}</button>)}</div>
    <label className="field">{t('gift.amount')}<input className="input" dir="ltr" inputMode="decimal" autoFocus required value={f.amount} onChange={(e) => setF({ ...f, amount: e.target.value.replace(/[^\d.]/g, '') })} /></label>
    <label className="chk"><span>{t('gift.printed')}<small>{t('gift.printedHelp')}</small></span><input type="checkbox" className="sw" checked={printed} onChange={(e) => setPrinted(e.target.checked)} /></label>
    {printed && <label className="field">{t('gift.number')}<input className="input" dir="ltr" autoComplete="off" required minLength={10} maxLength={40} value={f.code} onChange={(e) => setF({ ...f, code: e.target.value })} onKeyDown={(e) => { if (e.key === 'Enter') e.preventDefault() }} /><span className="cap muted">{t('gift.randomHint')}</span></label>}
    <div className="two"><label className="field">{t('gift.recipient')}<input className="input" maxLength={120} value={f.recipient} onChange={(e) => setF({ ...f, recipient: e.target.value })} /></label>
      <label className="field">{t('gift.validTo')}<input className="input" type="date" value={f.expires_on} onChange={(e) => setF({ ...f, expires_on: e.target.value })} /></label></div>
    <label className="field">{t('gift.message')}<input className="input" maxLength={300} value={f.message} onChange={(e) => setF({ ...f, message: e.target.value })} /></label>
  </Dialog>
}

export const checkCard = (code: string) => api<Pick<Card, 'id' | 'last4' | 'balance' | 'status' | 'expires_on' | 'expired'>>('/gift-cards/check', { method: 'POST', body: { code } })

export default function GiftCards() {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const [text, setText] = useState('')
  const [status, setStatus] = useState('')
  const [page, setPage] = useState(1)
  const [open, setOpen] = useState<number | null>(null)
  const q = useDebounced(text.trim(), 300)
  const list = useQuery({ queryKey: ['gift-cards', q, status, page], placeholderData: (d) => d, queryFn: () => api<{ results: Card[]; count: number; outstanding: Record<string, string> }>(`/gift-cards?q=${encodeURIComponent(q)}&status=${status}&page=${page}`) })
  return <>
    <Head title={t('gift.title')} sub={t('gift.sub')}><input className="input" type="search" style={{ width: 220 }} placeholder={t('gift.search')} aria-label={t('gift.search')} value={text} onChange={(e) => { setText(e.target.value); setPage(1) }} />
      <select className="input" style={{ width: 'auto' }} aria-label={t('org.status')} value={status} onChange={(e) => { setStatus(e.target.value); setPage(1) }}><option value="">{t('ret.all')}</option>{['active', 'blocked', 'void'].map((s) => <option key={s} value={s}>{t(`gift.st.${s}`)}</option>)}</select></Head>
    <ErrorText error={list.error} />
    {Object.entries(list.data?.outstanding ?? {}).map(([name, v]) => <div className="notice info" key={name}><Icon name="info" /><span className="grow">{t('gift.outstanding', { name })}</span><b className="money">{formatKWD(v, lang)}</b></div>)}
    <div className="tw"><table><thead><tr><th>{t('gift.number')}</th><th>{t('gift.who')}</th><th className="n">{t('gift.amount')}</th><th className="n">{t('gift.balance')}</th><th>{t('gift.validTo')}</th><th>{t('org.status')}</th></tr></thead>
      <tbody>{list.data?.results.map((c) => <tr key={c.id} className="click" onClick={() => setOpen(c.id)}><td><bdi dir="ltr">****{c.last4}</bdi></td><td>{c.recipient || c.customer_name || '—'}</td><td className="n money">{formatKWD(c.amount, lang)}</td><td className="n money"><b>{formatKWD(c.balance, lang)}</b></td><td className="num">{c.expires_on ?? '—'}</td>
        <td><span className={`pill ${c.expired ? 'warn' : c.status === 'active' ? 'good' : 'mute'}`}>{c.expired && c.status === 'active' ? t('gift.st.expired') : t(`gift.st.${c.status}`)}</span></td></tr>)}
        {list.data?.results.length === 0 && <tr><td colSpan={6} className="empty">{t('gift.none')}</td></tr>}</tbody></table></div>
    <div className="row" style={{ marginTop: 8 }}><button className="btn sm" disabled={page === 1} onClick={() => setPage(page - 1)}>{t('common.back')}</button><button className="btn sm" disabled={!list.data || page * 50 >= list.data.count} onClick={() => setPage(page + 1)}>{t('promo.more')}</button></div>
    {open && <CardFile id={open} onClose={() => setOpen(null)} />}
  </>
}

function CardFile({ id, onClose }: { id: number; onClose: () => void }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const toast = useToast()
  const q = useQuery({ queryKey: ['gift-card', id], queryFn: () => api<Card & { entries: Entry[] }>(`/gift-cards/${id}`) })
  const [step, setStep] = useState<'block' | 'reopen' | 'replace' | 'extend' | null>(null)
  const [reason, setReason] = useState('')
  const [code, setCode] = useState('')
  const [day, setDay] = useState('')
  const [slip, setSlip] = useState<Card | null>(null)
  const [err, setErr] = useState<unknown>(null)
  const show = async (c: Card) => { setErr(null); try { setSlip({ ...c, code: (await api<{ code: string }>(`/gift-cards/${c.id}/code`, { method: 'POST' })).code }) } catch (e) { setErr(e) } }
  const { save, busy, error, reset } = useSave<Card>([['gift-cards'], ['gift-card']], (c) => { toast(t('common.saved')); const was = step; setStep(null); setReason(''); setCode(''); if (was === 'replace' && c.digital) show(c); else if (was === 'replace') onClose() })
  const c = q.data
  if (slip) return <CardSlips cards={[slip]} onClose={onClose} />
  if (!c) return <Dialog open title={t('common.loading')} onClose={onClose}><ErrorText error={q.error} /></Dialog>
  return <Dialog open wide title={`${t('gift.card')} ****${c.last4}`} onClose={onClose} busy={busy} submitLabel={step ? t(`gift.${step}`) : undefined} onSubmit={step ? () => save({ path: `/gift-cards/${id}/${step}`, idempotencyKey: crypto.randomUUID(), body: { reason, code, ...(step === 'extend' && { expires_on: day || null }) } }) : undefined}>
    <div className="tot big"><span>{t('gift.balance')}</span><span className="money">{formatKWD(c.balance, lang)}</span></div>
    <div className="list">{c.entries.map((e, i) => <div className="li" key={i}><div className="grow">{t(`gift.e.${e.kind}`)} {e.invoice && <span className="code">{e.invoice}</span>}<div className="cap muted">{new Date(e.at).toLocaleString(lang === 'ar' ? 'ar-KW' : 'en-GB', { dateStyle: 'short', timeStyle: 'short', timeZone: 'Asia/Kuwait' })} · {e.by}</div></div><b className="money">{formatKWD(e.amount, lang)}</b></div>)}</div>
    {!step && c.status !== 'void' && <div className="row"><button type="button" className="btn" onClick={() => { reset(); setStep(c.status === 'blocked' ? 'reopen' : 'block') }}>{t(c.status === 'blocked' ? 'gift.reopen' : 'gift.block')}</button>
      {toFils(c.balance) > 0n && <button type="button" className="btn" onClick={() => { reset(); setStep('replace') }}>{t('gift.replace')}</button>}{c.expires_on && <button type="button" className="btn" onClick={() => { reset(); setDay(''); setStep('extend') }}>{t('gift.extend')}</button>}{c.digital && c.status === 'active' && <button type="button" className="btn ghost" onClick={() => show(c)}>{t('gift.showCode')}</button>}</div>}
    {step && <><label className="field">{t('book.reason')}<input className="input" autoFocus required maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} /></label>
      {step === 'extend' && <label className="field">{t('gift.newLastDay')}<input type="date" className="input" dir="ltr" min={c.expires_on ?? undefined} value={day} onChange={(e) => setDay(e.target.value)} /><span className="cap muted">{t('gift.extendHelp')}</span></label>}
      {step === 'replace' && <><div className="small muted">{t('gift.replaceHelp')}</div><label className="field">{t('gift.newNumber')}<input className="input" dir="ltr" autoComplete="off" maxLength={40} value={code} onChange={(e) => setCode(e.target.value)} /></label></>}</>}
    <ErrorText error={error || err} />
  </Dialog>
}
