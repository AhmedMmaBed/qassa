import { useQuery } from '@tanstack/react-query'
import { Fragment, useEffect, useState } from 'react'
import { fillReceipt } from '../receiptText'
import { methodLabel, usePayMethods } from '../payMethods'
import { useTranslation } from 'react-i18next'
import { useSearchParams } from 'react-router-dom'
import { api, ApiError, type Invoice } from '../api/client'
import { useAuth } from '../auth'
import { useManagerCard } from '../till/ManagerCard'
import { useBranch } from '../branch'
import { useFeatures } from '../features'
import { ErrorText } from '../components/ErrorText'
import { InvoiceCards } from '../crm/GiftCards'
import { useSave } from '../components/hooks'
import { Dialog, Head, Icon, nameOf, useToast } from '../components/ui'
import { useSalonSettings, useTraining } from './Settings'
import { TaxLines } from '../accounting/TaxLines'
import { formatKWD, fromFils, safeFils } from '../money'
import { Rounding } from '../till/Rounding'
import { cashBack, cashExtra, roundCash, roundingOf } from '../till/rounding'
import { refundBody, refundDue, suggested, type Way } from '../refund'
import { overCashLimit } from '../cashLimit'
import { printReceipt } from '../print'
import { BoughtBack, PieceChoice } from '../till/dialogs'
import { goodsOf, restockOf } from '../till/goodsBack'
import { InvoiceInstallments } from '../installments'
import { HistoryButton } from '../history/History'

const todayISO = () => new Date(Date.now() - 4 * 3600e3).toLocaleDateString('en-CA', { timeZone: 'Asia/Kuwait' })
export const dt = (iso: string, lang: string) => new Date(iso).toLocaleString(lang === 'ar' ? 'ar-KW' : 'en-GB', { dateStyle: 'short', timeStyle: 'short', timeZone: 'Asia/Kuwait' })

/** Printable receipt (72 mm), using the design's #receipt / #printArea styles. */
export function Receipt({ invoice: inv, onClose, gift = false, onOpen }: { invoice: Invoice; onClose: () => void; gift?: boolean; onOpen?: () => void }) {
  useEffect(() => { onOpen?.() }, [])   // eslint-disable-line react-hooks/exhaustive-deps -- once, when it appears: the till prints it by itself
  const [noPrices, setNoPrices] = useState(false)      // a gift receipt: what and when, not how much
  const salon = useSalonSettings()
  const { t, i18n } = useTranslation()
  const training = useTraining()
  const lang = i18n.language as 'ar' | 'en'
  const { membership } = useAuth()
  const { branch } = useBranch()
  const { has } = useFeatures(inv.branch)
  const [printing, setPrinting] = useState(false)
  const toast = useToast()
  const waReady = useQuery({ queryKey: ['wa-ready'], queryFn: () => api<{ ready: boolean }>('/whatsapp/ready'), staleTime: 60000, enabled: !!inv.customer_phone })
  const [wa, setWa] = useState<'idle' | 'sending' | 'sent' | 'fallback'>('idle')
  const [waErr, setWaErr] = useState<unknown>(null)
  const waHref = `https://wa.me/${inv.customer_phone}?text=${encodeURIComponent(t('inv.waText', { n: inv.number, total: formatKWD(inv.total, lang) }))}`
  const [link, setLink] = useState<{ payment_url: string; sent: boolean; text: string; phone: string } | null>(null)
  const [linkBusy, setLinkBusy] = useState(false)
  const payLink = async () => {
    setLinkBusy(true); setWaErr(null)
    try { const r = await api<{ payment_url: string; sent: boolean; text: string; phone: string }>(`/pos/invoices/${inv.id}/pay-link`, { method: 'POST', body: { send: true } }); setLink(r); if (r.sent) toast(t('inv.linkSent')) }
    catch (e) { setWaErr(e) } finally { setLinkBusy(false) }
  }
  const sendWa = async () => {
    setWa('sending'); setWaErr(null)
    try { await api(`/pos/invoices/${inv.id}/whatsapp`, { method: 'POST' }); setWa('sent'); toast(t('inv.waSent')) }
    catch (e) {
      if (e instanceof ApiError && e.code === 'whatsapp_unavailable') setWa('fallback')   // number disconnected: send from this device instead
      else { setWa('idle'); setWaErr(e) }
    }
  }
  useEffect(() => {
    if (!printing) return
    const done = () => setPrinting(false)
    window.addEventListener('afterprint', done, { once: true })
    window.print()
    return () => window.removeEventListener('afterprint', done)
  }, [printing])
  const sd = salon.data
  const rv = { salon: membership?.tenant_name ?? '', branch: branch ? nameOf(branch, lang) : '', customer: inv.beneficiary_name || inv.customer_name || '',
    number: inv.number, date: dt(inv.issued_at, lang), total: formatKWD(inv.total, lang), cr: sd?.commercial_registration ?? '' }
  const textLines = (x: string) => x.split('\n').filter(Boolean).map((l, i) => <div key={i} className="cap">{l}</div>)
  const top = fillReceipt(lang === 'en' ? sd?.receipt_header_en || sd?.receipt_header_ar : sd?.receipt_header_ar, rv)
  const bottom = fillReceipt(lang === 'en' ? sd?.receipt_footer_en : sd?.receipt_footer_ar, rv) || t('inv.thanks')
  const body = (
    <div id="receipt">
      <div className="rc"><b>{membership?.tenant_name}</b>{training && <b>{t('train.receipt')}</b>}<div>{branch ? nameOf(branch, lang) : ''}</div>{textLines(top)}<div className="cap">{inv.number} · {dt(inv.issued_at, lang)}</div></div>
      <hr />
      {inv.lines.map((l) => <div className="r" key={l.id}><span>{(l.qty > 1 || l.unit_name) && <><bdi>{l.qty}</bdi>{l.unit_name ? ` ${l.unit_name}` : ''} × </>}{nameOf({ name_ar: l.name_ar, name_en: l.name_en }, lang)}
        {salon.data?.show_staff_on_receipt !== false && l.staff_name_ar && <span className="cap muted"> · {lang === 'en' ? l.staff_name_en : l.staff_name_ar}</span>}
        {!noPrices && l.promotions?.map((o) => <span key={o.id} className="cap" style={{ display: 'block' }}>{nameOf(o, lang)}</span>)}
        {l.serials?.map((s) => <span key={s.id} className="cap" style={{ display: 'block' }}>S/N <bdi>{s.serial}</bdi>{s.serial2 && <> / <bdi>{s.serial2}</bdi></>}{s.warranty_until && <> · {t('stk.warrantyTo')} <bdi>{s.warranty_until}</bdi></>}</span>)}</span>{!noPrices && <span className="money">{formatKWD(l.line_total, lang)}</span>}</div>)}
      <hr />
      {noPrices ? <div className="rc"><b>{t('till.giftReceipt')}</b></div> : <>
      {inv.discount_total !== '0.000' && <div className="r"><span>{t('pos.discount')}</span><span className="money">-{formatKWD(inv.discount_total, lang)}</span></div>}
      {inv.points_redeemed > 0 && <div className="r cap muted"><span>{t('inv.pointsUsed')}</span><span><bdi>{inv.points_redeemed}</bdi> {t('pos.pointsUnit')}</span></div>}
      <div className="r"><b>{t('pos.total')}</b><b className="money">{formatKWD(inv.total, lang)}</b></div>
      {inv.tax_number && <TaxLines inv={inv} />}
      {inv.tip !== '0.000' && <div className="r"><span>{t('pos.tip')}</span><span className="money">{formatKWD(inv.tip, lang)}</span></div>}
      {sd?.show_payments_on_receipt !== false && inv.payments.map((p) => <div className="r" key={p.id}><span>{p.direction === 'out' ? t('inv.refund') + ' · ' : ''}{methodLabel(p, t, lang)}{p.reference && ` (${p.reference})`}{p.direction === 'out' && safeFils(p.rounding ?? '0') !== 0n && <> · {t('till.rounding')} <span className="money">{formatKWD(p.rounding!, lang)}</span></>}</span><span className="money">{formatKWD(p.amount, lang)}</span></div>)}
      {roundingOf(inv.payments) !== 0n && <div className="r"><span>{t('till.rounding')}</span><span className="money">{formatKWD(fromFils(roundingOf(inv.payments)), lang)}</span></div>}
      {inv.credit_notes.map((c) => <div className="r" key={`cn${c.id}`}><span>{t('inv.returned')} {c.number}</span><span className="money">-{formatKWD(c.total, lang)}</span></div>)}
      {inv.state.balance !== '0.000' && <div className="r"><b>{t('inv.balance')}</b><b className="money">{formatKWD(inv.state.balance, lang)}</b></div>}
      </>}
      {inv.note && <div className="rc cap">{inv.note}</div>}
      <hr />{sd?.show_customer_on_receipt !== false && <div className="rc cap">{inv.beneficiary_name || inv.customer_name}{inv.customer_phone && <> · <bdi>+{inv.customer_phone}</bdi></>}</div>}
      {inv.tax_number && <div className="rc cap">{t('tax.number')} <bdi>{inv.tax_number}</bdi></div>}
      {salon.data?.commercial_registration && <div className="rc cap">{t('set.crShort')} <bdi>{salon.data.commercial_registration}</bdi></div>}
      <div className="rc">{textLines(bottom)}</div>
    </div>
  )
  return (
    <>
      <Dialog open title={t('inv.receipt')} onClose={onClose}>
        {body}
        <div className="row">
          <button type="button" className="btn primary" onClick={() => printReceipt(() => setPrinting(true)).catch(() => undefined)}><Icon name="printer" />{t('inv.print')}</button>
          {gift && <button type="button" className={`btn ${noPrices ? 'primary' : ''}`} aria-pressed={noPrices} onClick={() => setNoPrices(!noPrices)}><Icon name="star" />{t('till.giftReceipt')}</button>}
          {inv.customer_phone && (waReady.data?.ready && wa !== 'fallback'
            ? <button type="button" className="btn" disabled={wa === 'sending' || wa === 'sent'} onClick={sendWa}><Icon name="whatsapp" />{wa === 'sent' ? t('inv.waSentShort') : t('inv.sendWa')}</button>
            : <a className="btn" target="_blank" rel="noreferrer" href={waHref}><Icon name="whatsapp" />{t('inv.sendWa')}</a>)}
        </div>
        {has('online_payments') && inv.customer_phone && inv.state.balance !== '0.000' && !link && <button type="button" className="btn" disabled={linkBusy} onClick={payLink}><Icon name="link" />{t('inv.payLink')}</button>}
        {link && <div className="notice" style={{ display: 'block' }}>
          <div className="small">{link.sent ? t('inv.linkSent') : t('inv.linkManual')}</div>
          <div className="row" style={{ gap: 6, marginTop: 6 }}><input className="input" dir="ltr" readOnly value={link.payment_url} onFocus={(e) => e.target.select()} style={{ flex: 1 }} />
            {!link.sent && <a className="btn sm" style={{ color: '#25D366' }} target="_blank" rel="noreferrer" href={`https://wa.me/${link.phone}?text=${encodeURIComponent(link.text)}`}><Icon name="whatsapp" /></a>}
            <button type="button" className="btn sm" onClick={() => navigator.clipboard?.writeText(link.payment_url).then(() => toast(t('usr.copied')))}><Icon name="copy" /></button></div>
        </div>}
        {wa === 'fallback' && <div className="notice">{t('inv.waFallback')}</div>}
        <ErrorText error={waErr} />
        {inv.customer && inv.state.balance !== '0.000' && !inv.state.balance.startsWith('-') && <InvoiceInstallments invoiceId={inv.id} balance={inv.state.balance} hasCustomer />}
      </Dialog>
      <div id="printArea" hidden={!printing}>{body}</div>
    </>
  )
}

export function InvoiceDialog({ id, onClose, onExchange }: { id: number; onClose: () => void; onExchange?: (inv: Invoice) => void }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { can } = useAuth()
  const toast = useToast()
  const q = useQuery({ queryKey: ['invoice', id], queryFn: () => api<Invoice>(`/pos/invoices/${id}`) })
  const [mode, setMode] = useState<'view' | 'collect' | 'return' | 'giveback' | 'receipt' | 'cards' | 'writeoff' | 'unwrite'>('view')
  const [recover, setRecover] = useState(false)     // collecting money of a debt that was written off
  const [lost, setLost] = useState<{ amount: string; doc: number }>({ amount: '', doc: 0 })
  const [pay, setPay] = useState({ method: 'cash', amount: '', reference: '' })
  const [ret, setRet] = useState<Record<number, string>>({})
  const [restock, setRestock] = useState<Record<number, string>>({})
  const [notBack, setNotBack] = useState<Record<number, boolean>>({})
  const [pieces, setPieces] = useState<Record<number, string[]>>({})
  const [reason, setReason] = useState('')
  const [refund, setRefund] = useState<{ way: Way; amount: string | null }>({ way: 'cash', amount: null })   // null: follow what is owed
  const [missing, setMissing] = useState(false)
  const [key, setKey] = useState(() => crypto.randomUUID())
  const done = () => { toast(t('common.saved')); setMode('view'); setKey(crypto.randomUUID()); setRet({}); setRestock({}); setNotBack({}); setPieces({}); setReason('') }
  const collect = useSave<Invoice>([['invoice', id], ['invoices'], ['session'], ['account'], ['statement'], ['debtors']], done)
  const [onl, setOnl] = useState<{ amount: string; reason: string } | null>(null)
  const onlineRefund = useSave<{ refunds: { status: string; detail: string }[]; not_refunded: string }>([['invoice', id], ['invoices']], (r) => {
    setOnl(null); const st = r.refunds[0]?.status
    toast(st === 'success' ? t('inv.onlineRefunded') : st === 'pending' ? t('inv.onlineRefundPending') : st === 'requested' ? t('inv.onlineRefundWaiting') : `${t('inv.onlineRefundFailed')} ${r.refunds[0]?.detail ?? ''}`)
  })
  const credit = useSave<Invoice>([['invoice', id], ['invoices'], ['session']], done)
  const card = useManagerCard(q.data?.branch)
  const salonSet = useSalonSettings().data
  const knetRef = salonSet?.knet_reference !== false
  const ownMethods = (usePayMethods().data ?? []).filter((m) => m.is_active)
  const { has } = useFeatures(q.data?.branch)
  const inv = q.data
  if (!inv) return <Dialog open title={t('common.loading')} onClose={onClose}><ErrorText error={q.error} /></Dialog>
  if (mode === 'receipt') return <Receipt invoice={inv} gift={has('retail_pos')} onClose={() => setMode('view')} />
  if (mode === 'cards') return <InvoiceCards invoice={id} onClose={() => setMode('view')} />
  const noCash = overCashLimit(inv.total, salonSet?.cash_limit)
  const retTotal = Object.values(ret).reduce((a, v) => a + safeFils(v), 0n)
  const writtenOff = safeFils(inv.state.written_off ?? '0')
  // a return first undoes the written-off part: only what is over it goes back to the customer
  const due = refundDue(mode === 'return' ? fromFils(safeFils(inv.state.balance) + writtenOff) : inv.state.balance, mode === 'return' ? retTotal : 0n, inv.payments)
  const typed = refund.amount ?? suggested(refund.way, due)
  const giving = refundBody(refund.way, typed, due)
  const online = inv.payments.some((p) => p.method === 'online' && p.direction === 'in')
  // paid by link: the way back is a real choice, so nothing is chosen for the employee
  const start = (m: 'return' | 'giveback') => { setRefund({ way: online ? '' : 'cash', amount: null }); setMissing(false); credit.reset(); setMode(m) }
  // rounding is for the cash that leaves nothing owed, with or without what was written off
  const whole = [safeFils(inv.state.balance), safeFils(inv.state.balance) + writtenOff].find((v) => v === safeFils(pay.amount)) ?? -1n
  const extra = mode === 'collect' ? cashExtra([pay], whole, salonSet?.cash_rounding) : 0n
  const asked = safeFils(typed), outDue = asked < due.byHand ? asked : due.byHand, out = refund.way === 'cash' ? cashBack(inv.payments, outDue, inv.tip, salonSet?.cash_rounding) : outDue
  const returning = inv.lines.filter((l) => safeFils(ret[l.id]) > 0n)
  const shelf = (l: Invoice['lines'][number]) => restockOf(l, ret[l.id] ?? '', restock[l.id], !!notBack[l.id], pieces[l.id] ?? [])
  const unsaid = mode === 'return' && returning.some((l) => shelf(l) === null)
  const submit = mode === 'collect'
    ? () => collect.save({ path: `/pos/invoices/${id}/payments`, idempotencyKey: key, body: { payments: [pay.method.startsWith('custom:')
      ? { method: 'custom', method_id: Number(pay.method.slice(7)), amount: pay.amount, reference: pay.reference } : roundCash([pay], whole, salonSet?.cash_rounding)[0]], ...(recover ? { recover: true } : {}) } })
    : mode === 'writeoff' ? () => collect.save({ path: `/pos/invoices/${id}/bad-debts`, idempotencyKey: key, body: { amount: lost.amount, reason } })
    : mode === 'unwrite' ? () => collect.save({ path: `/pos/bad-debts/${lost.doc}/cancel`, idempotencyKey: key, body: { reason } })
    : mode === 'return'
      ? () => card.ask('return', (headers) => credit.saveAsync({ path: `/pos/invoices/${id}/credit-notes`, idempotencyKey: key, headers, body: {
        reason, lines: returning.map((l) => ({ invoice_line_id: l.id, amount: ret[l.id], restock_qty: shelf(l) ?? '0', serials: notBack[l.id] ? [] : pieces[l.id] ?? [] })),
        refund: giving } }).catch((e) => { if (Object.keys(headers).length) throw e }))
      : mode === 'giveback' ? () => { if (giving && giving !== 'missing') credit.save({ path: `/pos/invoices/${id}/refunds`, idempotencyKey: key, body: { method: giving.method, amount: giving.amount } }) }
      : undefined
  const checked = submit && (() => { const stop = (mode === 'return' || mode === 'giveback') && giving === 'missing'; setMissing(stop); if (!stop && !unsaid) submit() })
  return (
    <Dialog open wide title={inv.number} onClose={onClose} onSubmit={checked} busy={collect.busy || credit.busy}
      submitLabel={mode === 'collect' ? t('inv.collect') : mode === 'writeoff' ? t('inv.writeOff') : mode === 'unwrite' ? t('inv.writeOffCancel') : mode === 'giveback' ? t('inv.giveBackGo') : t('inv.issueReturn')}>
      <div className="row sb">
        <div className="small muted">{dt(inv.issued_at, lang)} · {inv.issued_by_name}{inv.price_approved_by_name && ` · ${t('inv.priceBy')}: ${inv.price_approved_by_name}`}{(inv.beneficiary_name || inv.customer_name) && ` · ${inv.beneficiary_name || inv.customer_name}`}</div>
        <div className="row">{inv.is_credit && <span className="pill warn">{t('inv.credit')}</span>}
          {writtenOff > 0n && <span className="pill warn">{t('inv.writtenOff')}: {formatKWD(inv.state.written_off!, lang)}</span>}
          {inv.state.balance === '0.000' ? writtenOff === 0n && <span className="pill good">{t('inv.paid')}</span> : inv.state.balance.startsWith('-') ? <span className="pill warn">{t('inv.owedToCustomer')}: {formatKWD(inv.state.balance.slice(1), lang)}</span> : <span className="pill bad">{t('inv.balance')}: {formatKWD(inv.state.balance, lang)}</span>}</div>
      </div>
      <div className="tw"><table><thead><tr><th>{t(has('retail_pos') ? 'till.item' : 'svc.service')}</th><th>{t('pos.qty')}</th><th className="n">{t('svc.price')}</th><th className="n">{t('pos.discount')}</th><th className="n">{t('pos.total')}</th></tr></thead>
        <tbody>{inv.lines.map((l) => { const left = fromFils(safeFils(l.line_total) - safeFils(l.returned)); return <Fragment key={l.id}><tr>
          <td>{nameOf({ name_ar: l.name_ar, name_en: l.name_en }, lang)}{l.returned !== '0' && l.returned !== '0.000' && <> <span className="pill warn">{t('inv.returned')} {formatKWD(l.returned, lang)}</span></>}
            {!!l.serials?.length && <div className="cap muted"><bdi>{l.serials.map((s) => s.serial).join(', ')}</bdi></div>}{!!l.batches?.length && <div className="cap muted">{t('stk.batchNo')}: <bdi>{l.batches.map((b) => b.number).join(', ')}</bdi></div>}{mode === 'return' && <BoughtBack line={l} />}</td>
          <td><bdi>{l.qty}</bdi></td><td className="n money">{formatKWD(l.unit_price, lang)}</td><td className="n money">{formatKWD(l.discount, lang)}</td><td className="n money">{formatKWD(l.line_total, lang)}</td>
        </tr>
          {/* under the item, from the line's start: a wide table must not push what is asked out of sight */}
          {mode === 'return' && <tr><td colSpan={5}><div className="row" style={{ flexWrap: 'wrap', maxWidth: 'calc(100vw - 110px)' }}>
            <label className="cap muted">{t('inv.returnAmount')} <input className="input" dir="ltr" inputMode="decimal" placeholder={left} style={{ width: 100 }} value={ret[l.id] ?? ''} onChange={(e) => setRet({ ...ret, [l.id]: e.target.value })} /></label>
            {l.kind === 'product' && safeFils(ret[l.id]) > 0n && <>
              {!notBack[l.id] && <label className="cap muted">{t('inv.restock')} <input className="input" type="number" min={0} max={l.qty} step="any" readOnly={!!l.serials?.length} style={{ width: 64 }} value={l.serials?.length ? pieces[l.id]?.length || '' : restock[l.id] ?? goodsOf(l, ret[l.id])} onChange={(e) => setRestock({ ...restock, [l.id]: e.target.value })} /></label>}
              {!notBack[l.id] && !!l.serials?.length && <PieceChoice line={l} value={pieces[l.id] ?? []} onChange={(v) => setPieces({ ...pieces, [l.id]: v })} />}
              <label className="cap row"><input type="checkbox" checked={!!notBack[l.id]} onChange={(e) => setNotBack({ ...notBack, [l.id]: e.target.checked })} />{t('inv.notBack')}</label></>}</div></td></tr>}
        </Fragment> })}</tbody></table></div>
      <div className="list">
        {inv.payments.map((p) => <div className="li" key={p.id}><Icon name={p.direction === 'in' ? 'wallet' : 'undo'} /><div className="grow small">{p.direction === 'out' && `${t('inv.refund')} · `}{methodLabel(p, t, lang)}{p.reference && <> · <span className="code">{p.reference}</span></>}{p.direction === 'out' && safeFils(p.rounding ?? '0') !== 0n && <> · {t('till.rounding')} <span className="money">{formatKWD(p.rounding!, lang)}</span></>}<div className="cap muted">{dt(p.received_at, lang)}</div></div><b className="money">{p.direction === 'out' ? '-' : ''}{formatKWD(p.amount, lang)}</b></div>)}
        {inv.note && <div className="li"><Icon name="file" /><div className="grow small">{inv.note}</div></div>}
        {inv.credit_notes.map((c) => <div className="li" key={c.id}><Icon name="file" /><div className="grow small">{c.number} · {c.reason}{c.approved_by_name && <div className="cap muted">{t('mcard.by')}: {c.approved_by_name}</div>}</div><b className="money">-{formatKWD(c.total, lang)}</b></div>)}
        {inv.bad_debts?.map((d) => <div className="li" key={d.number}><Icon name="alert" /><div className="grow small">{t(d.cancelled ? 'inv.writeOffCancelled' : 'inv.writeOffDoc')} <bdi className="code">{d.number}</bdi> · {d.reason}
          <div className="cap muted"><bdi>{d.business_date}</bdi> · {d.by}{!d.cancelled && d.left !== d.amount && <> · {t('inv.stillWrittenOff')}: <span className="money">{formatKWD(d.left, lang)}</span></>}</div></div>
          {mode === 'view' && d.can_cancel && can('customers.writeoff') && <button type="button" className="btn sm ghost" onClick={() => { collect.reset(); setReason(''); setLost({ amount: d.amount, doc: d.id }); setMode('unwrite') }}>{t('inv.writeOffCancel')}</button>}
          <b className="money">{formatKWD(d.amount, lang)}</b></div>)}
      </div>
      {mode === 'view' && <div className="row">
        <button type="button" className="btn" onClick={() => setMode('receipt')}><Icon name="printer" />{t('inv.receipt')}</button>
        <HistoryButton kind="invoice" id={id} />
        {has('gift_cards') && can('pos.sell') && inv.lines.some((l) => l.kind === 'giftcard') && <button type="button" className="btn" onClick={() => setMode('cards')}><Icon name="gift" />{t('gift.title')}</button>}
        {can('pos.sell') && inv.state.balance !== '0.000' && !inv.state.balance.startsWith('-') && <button type="button" className="btn primary" onClick={() => { setPay({ method: 'cash', amount: inv.state.balance, reference: '' }); setRecover(false); setMode('collect') }}>{t('inv.collect')}</button>}
        {can('pos.sell') && writtenOff > 0n && inv.state.balance === '0.000' && <button type="button" className="btn" onClick={() => { setPay({ method: 'cash', amount: inv.state.written_off!, reference: '' }); setRecover(true); setMode('collect') }}><Icon name="wallet" />{t('inv.collectWrittenOff')}</button>}
        {has('bad_debts') && can('customers.writeoff') && !!inv.customer && safeFils(inv.state.balance) > 0n && <button type="button" className="btn" onClick={() => { collect.reset(); setReason(''); setLost({ amount: inv.state.balance, doc: 0 }); setMode('writeoff') }}><Icon name="alert" />{t('inv.writeOff')}</button>}
        {card.rule('return') !== 'no' && <button type="button" className="btn danger" onClick={() => start('return')}><Icon name="undo" />{t('inv.return')}</button>}
        {can('pos.return') && inv.state.balance.startsWith('-') && inv.credit_notes.length > 0 && <button type="button" className="btn" onClick={() => start('giveback')}><Icon name="wallet" />{t('inv.giveBack')}</button>}
        {onExchange && inv.lines.some((l) => l.kind === 'product') && <button type="button" className="btn" onClick={() => onExchange(inv)}><Icon name="refresh" />{t('till.exchange')}</button>}
        {can('pos.return') && inv.state.balance.startsWith('-') && inv.payments.some((p) => p.method === 'online' && p.direction === 'in') && !onl &&
          <button type="button" className="btn" onClick={() => setOnl({ amount: inv.state.balance.slice(1), reason: '' })}><Icon name="undo" />{t('inv.onlineRefund')}</button>}
      </div>}
      {mode === 'view' && <InvoiceInstallments invoiceId={id} balance={inv.state.balance} hasCustomer={!!inv.customer} />}
      {mode === 'view' && onl && <div className="card" style={{ padding: 10 }}>
        <div className="small muted">{t('inv.onlineRefundHelp')}</div>
        <div className="two">
          <label className="field">{t('inv.refundAmount')}<input className="input" dir="ltr" inputMode="decimal" value={onl.amount} onChange={(e) => setOnl({ ...onl, amount: e.target.value })} /></label>
          <label className="field">{t('book.reason')}<input className="input" value={onl.reason} onChange={(e) => setOnl({ ...onl, reason: e.target.value })} /></label>
        </div>
        <ErrorText error={onlineRefund.error} />
        <div className="row"><button type="button" className="btn primary" disabled={onlineRefund.busy || !onl.reason.trim()} onClick={() => onlineRefund.save({ path: `/pos/invoices/${id}/online-refund`, body: onl })}>{t('inv.onlineRefundGo')}</button>
          <button type="button" className="btn" onClick={() => setOnl(null)}>{t('common.cancel')}</button></div>
      </div>}
      {mode === 'writeoff' && <><div className="two">
        <label className="field">{t('inv.writeOffAmount')}<input className="input" dir="ltr" inputMode="decimal" autoFocus required value={lost.amount} onChange={(e) => setLost({ ...lost, amount: e.target.value })} /></label>
        <label className="field">{t('book.reason')}<input className="input" required maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} /></label></div>
        <div className="notice info"><Icon name="info" /><span>{t('inv.writeOffHelp')}</span></div></>}
      {mode === 'unwrite' && <><label className="field">{t('book.reason')}<input className="input" autoFocus required maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} /></label>
        <div className="notice info"><Icon name="info" /><span>{t('inv.writeOffCancelHelp', { amount: formatKWD(lost.amount || '0', lang) })}</span></div></>}
      {mode === 'collect' && recover && <div className="notice info"><Icon name="info" /><span>{t('inv.collectWrittenOffHelp')}</span></div>}
      {mode === 'collect' && <div className="two">
        <label className="field">{t('inv.method')}<select className="input" value={pay.method} onChange={(e) => setPay({ ...pay, method: e.target.value })}>
          {(['cash', 'knet', 'transfer'] as const).map((m) => <option key={m} value={m}>{t(`pos.m.${m}`)}</option>)}
          {ownMethods.map((m) => <option key={m.id} value={`custom:${m.id}`}>{(lang === 'en' && m.name_en) || m.name_ar}</option>)}</select></label>
        <label className="field">{t('inv.amount')}<input className="input" dir="ltr" inputMode="decimal" value={pay.amount} onChange={(e) => setPay({ ...pay, amount: e.target.value })} required /></label>
        {pay.method !== 'cash' && !(pay.method === 'knet' && !knetRef) && !(pay.method.startsWith('custom:') && !ownMethods.find((m) => `custom:${m.id}` === pay.method)?.needs_reference) && <label className="field">{t('pos.knetRef')}<input className="input" dir="ltr" value={pay.reference} onChange={(e) => setPay({ ...pay, reference: e.target.value })} required /></label>}
      </div>}
      <Rounding extra={extra} cash={safeFils(pay.amount) + extra} />
      {mode === 'collect' && pay.method === 'cash' && noCash && <div className="notice bad">{t('errors.cash_over_limit')}</div>}
      {mode === 'return' && <>
        <div className="tot"><span className="muted">{t('inv.returnTotal')}</span><b className="money">{formatKWD(fromFils(retTotal), lang)}</b></div>
        <label className="field">{t('book.reason')}<input className="input" value={reason} onChange={(e) => setReason(e.target.value)} required /></label>
        {unsaid && <div className="notice warn" role="status"><Icon name="alert" /><span>{t('inv.sayRestock')}</span></div>}
        {retTotal > 0n && due.now <= 0n && <div className="notice info"><Icon name="info" /><span>{t('inv.nothingBack')}</span></div>}
      </>}
      {mode === 'giveback' && <div className="small muted">{t('inv.giveBackHelp')}</div>}
      {(mode === 'return' || mode === 'giveback') && due.byHand > 0n && <>
        <div className="two">
          <label className="field">{t('inv.refundMethod')}<select className="input" value={refund.way} onChange={(e) => { setMissing(false); setRefund({ way: e.target.value as Way, amount: null }) }}>
            {refund.way === '' && <option value="">{t('inv.chooseRefund')}</option>}
            <option value="cash">{t('pos.m.cash')}</option>{has('store_credit') && inv.customer && <option value="store">{t('pos.m.store')}</option>}
            {due.cardMost > 0n && <option value="gift">{t('pos.m.gift')}</option>}{mode === 'return' && <option value="none">{t(online ? 'inv.noRefundOnline' : 'inv.noRefund')}</option>}</select></label>
          {refund.way && refund.way !== 'none' && <label className="field">{t('inv.refundAmount')}<input className="input" dir="ltr" inputMode="decimal" value={typed} onChange={(e) => { setMissing(false); setRefund({ ...refund, amount: e.target.value }) }} /></label>}
        </div>
        {refund.way === 'cash' && <div className="cap muted">{t('inv.refundCashOnly')}</div>}
        <Rounding back extra={out - outDue} cash={out} />
        {refund.way === 'none' && <div className="notice warn"><Icon name="info" /><span>{t('inv.noRefundHelp', { amount: formatKWD(fromFils(due.byHand), lang) })}</span></div>}
        {missing && <div className="notice bad" role="alert">{t('inv.refundMissing')}</div>}
      </>}
      {(mode === 'return' || mode === 'giveback') && due.toCard > 0n && <div className="notice info"><Icon name="info" /><span>{t('gift.refundHelp')} <b className="money">{formatKWD(fromFils(due.toCard), lang)}</b></span></div>}
      {mode === 'return' && <div className="small muted">{t('inv.returnHelp')}</div>}
      <ErrorText error={collect.error || credit.error} />
      {mode !== 'view' && <button type="button" className="btn ghost sm" onClick={() => setMode('view')}>{t('common.back')}</button>}
      {card.dialog}
    </Dialog>
  )
}

export default function Invoices() {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { branch } = useBranch()
  const [params, setParams] = useSearchParams()
  const [date, setDate] = useState(todayISO())
  const [q, setQ] = useState('')
  const [unpaid, setUnpaid] = useState(false)
  const openId = Number(params.get('open')) || null
  const list = useQuery({ queryKey: ['invoices', branch?.id, date, q, unpaid], enabled: !!branch,
    queryFn: () => api<Invoice[]>(`/pos/invoices?branch_id=${branch!.id}&date=${date}&q=${encodeURIComponent(q)}${unpaid ? '&unpaid=true' : ''}`) })
  const rows = list.data ?? []
  const sum = rows.reduce((a, r) => a + safeFils(r.total), 0n)
  return (
    <>
      <Head title={t('nav.invoices')} sub={t('inv.sub')}>
        <input className="input" placeholder={t('inv.search')} style={{ width: 200 }} value={q} onChange={(e) => setQ(e.target.value)} />
        <label className="row small"><input type="checkbox" checked={unpaid} onChange={(e) => setUnpaid(e.target.checked)} />{t('inv.unpaidOnly')}</label>
        {!q && !unpaid && <input type="date" className="input" style={{ width: 'auto' }} value={date} onChange={(e) => setDate(e.target.value)} />}
      </Head>
      <ErrorText error={list.error} />
      <div className="tw"><table><thead><tr><th>{t('inv.number')}</th><th>{t('inv.time')}</th><th>{t('cust.name')}</th><th>{t('inv.items')}</th><th>{t('inv.payment')}</th><th className="n">{t('pos.total')}</th><th>{t('org.status')}</th></tr></thead>
        <tbody>{rows.map((r) => <tr key={r.id} className="click" onClick={() => setParams({ open: String(r.id) })}>
          <td className="num">{r.number}</td><td className="num">{dt(r.issued_at, lang)}</td><td>{r.beneficiary_name || r.customer_name || '—'}</td>
          <td className="small">{r.lines.map((l) => nameOf({ name_ar: l.name_ar, name_en: l.name_en }, lang)).join('، ')}</td>
          <td className="small">{[...new Set(r.payments.filter((p) => p.direction === 'in').map((p) => methodLabel(p, t, lang)))].join(' + ') || '—'}</td>
          <td className="n money">{formatKWD(r.total, lang)}</td>
          <td>{r.credit_notes.length > 0 && <span className="pill warn">{t('inv.returned')}</span>}{' '}
            {safeFils(r.state.written_off ?? '0') > 0n && <span className="pill warn">{t('inv.writtenOff')}</span>}{' '}{r.state.balance === '0.000' ? safeFils(r.state.written_off ?? '0') === 0n && <span className="pill good">{t('inv.paid')}</span> : <span className="pill bad">{t('inv.due')}</span>}</td></tr>)}
          {rows.length === 0 && <tr><td colSpan={7} className="empty">{list.isPending ? t('common.loading') : t('common.empty')}</td></tr>}</tbody>
        {rows.length > 0 && <tfoot><tr><th colSpan={5}>{t('inv.count', { n: rows.length })}</th><th className="n money">{formatKWD(fromFils(sum), lang)}</th><th /></tr></tfoot>}
      </table></div>
      {openId && <InvoiceDialog id={openId} onClose={() => setParams({})} />}
    </>
  )
}
