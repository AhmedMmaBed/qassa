import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import { useAuth } from '../auth'
import { ErrorText } from '../components/ErrorText'
import { useSave } from '../components/hooks'
import { Pager } from '../components/Pager'
import { Dialog, Head, Icon, nameOf, useToast } from '../components/ui'
import { formatKWD, safeFils } from '../money'
import { PaymentFields, usePayBody, type OnePay } from '../till/PaymentFields'
import { PiecesDialog } from '../till/dialogs'

const GROUPS = ['new', 'work', 'out', 'ended'] as const
type Group = (typeof GROUPS)[number]
type Order = { id: number; number: string; status: 'new' | 'preparing' | 'ready' | 'out' | 'done' | 'cancelled' | 'refused'; how: 'delivery' | 'pickup'; branch: number; branch_name: string; name: string; phone: string
  area: string; block: string; street: string; building: string; note: string; zone_name: string; goods_total: string; delivery_price: string; total: string; hold_until: string | null; driver: string; reason: string
  ended_by: '' | 'customer' | 'shop' | 'time'; invoice: number | null; invoice_number: string; created_at: string }
type Line = { id: number; product: number; name_ar: string; name_en: string; options: string; sku: string; qty: string; unit_price: string; total: string; serials: boolean }
type Full = Order & { lines: Line[]; page_url: string; balance: string | null }
type Page = { count: number; page: number; page_size: number; counts: { new: number; work: number; out: number }; results: Order[] }
type Step = 'leave' | 'paid' | 'refused' | 'cancel'

export const fetchOrders = (group: Group, search: string, page: number) => api<Page>(`/orders?${new URLSearchParams({ group, search, page: String(page) })}`)
const TONE: Record<Order['status'], string> = { new: 'bad', preparing: 'warn', ready: 'info', out: 'warn', done: 'good', cancelled: 'mute', refused: 'mute' }
const when = (iso: string, lang: string) => new Date(iso).toLocaleString(lang === 'ar' ? 'ar-KW' : 'en-GB', { dateStyle: 'short', timeStyle: 'short', timeZone: 'Asia/Kuwait' })
const GAP = { display: 'grid', gap: 14 }

function StepDialog({ o, step, onClose }: { o: Full; step: Step; onClose: () => void }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const toast = useToast()
  const away = o.how === 'delivery', due = step === 'paid' ? o.balance ?? '0.000' : o.total, whole = safeFils(due)
  const pays = (step === 'paid' && whole > 0n) || (step === 'leave' && !away)
  const [pay, setPay] = useState<OnePay>({ method: 'cash', amount: due, reference: '' })
  const [text, setText] = useState('')
  const [pieces, setPieces] = useState<Record<number, string[]>>({})
  const [picking, setPicking] = useState<Line | null>(null)
  const { body } = usePayBody(pay, whole)
  const save = useSave<Full>([['orders'], ['order', o.id], ['invoices'], ['session'], ['debtors']], () => { toast(t('common.saved')); onClose() })
  const named = step === 'leave' ? o.lines.filter((l) => l.serials) : []
  const go = () => save.save({ path: `/orders/${o.id}/${step}`, body: step === 'cancel' || step === 'refused' ? { reason: text }
    : { payments: pays ? [body] : [], ...(step === 'leave' ? { driver: text, pieces: named.map((l) => ({ line: l.id, serials: pieces[l.id] ?? [] })) } : {}) } })
  const label = t(step === 'leave' && !away ? 'ord.hand' : `ord.${step}`)
  return <Dialog open title={`${label} · ${o.number}`} submitLabel={label} busy={save.busy || named.some((l) => (pieces[l.id]?.length ?? 0) !== Number(l.qty))} onClose={onClose} onSubmit={go}>
    <p className="small muted" style={{ margin: 0 }}>{t(step === 'cancel' ? 'ord.reasonSeen' : step === 'refused' ? 'ord.refusedHelp' : step === 'paid' ? (pays ? 'ord.paidHelp' : 'ord.nothingLeft') : away ? 'ord.leaveHelp' : 'ord.handHelp')}</p>
    {(step === 'cancel' || step === 'refused') && <label className="field">{t('ord.reason')}<input className="input" autoFocus required maxLength={300} value={text} onChange={(e) => setText(e.target.value)} /></label>}
    {step === 'leave' && away && <label className="field">{t('ord.driver')}<input className="input" autoFocus required maxLength={80} value={text} onChange={(e) => setText(e.target.value)} /></label>}
    {named.map((l) => <div className="row sb" key={l.id}><span>{nameOf(l, lang)} <bdi className="small muted">{(pieces[l.id] ?? []).join(', ')}</bdi></span><button type="button" className="btn sm" onClick={() => setPicking(l)}>{t('ord.pieces')} ({pieces[l.id]?.length ?? 0}/{Number(l.qty)})</button></div>)}
    {pays && <PaymentFields pay={pay} onChange={setPay} whole={whole} total={o.total} fixed />}
    <ErrorText error={save.error} />
    {picking && <PiecesDialog line={{ product: { id: picking.product, name_ar: picking.name_ar, name_en: picking.name_en, track_serial: true }, serials: pieces[picking.id] }} branch={o.branch} need={Number(picking.qty)}
      onSave={(v) => { setPieces({ ...pieces, [picking.id]: v }); setPicking(null) }} onClose={() => setPicking(null)} />}
  </Dialog>
}

function OrderDialog({ id, onClose }: { id: number; onClose: () => void }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { can } = useAuth()
  const q = useQuery({ queryKey: ['order', id], queryFn: () => api<Full>(`/orders/${id}`) })
  const [step, setStep] = useState<Step | null>(null)
  const next = useSave<Full>([['orders'], ['order', id]])
  const o = q.data
  if (!o) return <Dialog open title={t('common.loading')} onClose={onClose}><ErrorText error={q.error} /></Dialog>
  if (step) return <StepDialog o={o} step={step} onClose={() => setStep(null)} />
  const away = o.how === 'delivery', open = ['new', 'preparing', 'ready'].includes(o.status)
  const money = (label: string, v: string, big?: boolean) => <div className="tot"><span className={big ? '' : 'muted'}>{label}</span><b className="money">{formatKWD(v, lang)}</b></div>
  return <Dialog open wide title={o.number} onClose={onClose}>
    <div className="row sb" style={{ flexWrap: 'wrap', gap: 8 }}><span className="small muted">{when(o.created_at, lang)} · {o.branch_name}</span><span className="row" style={{ gap: 6 }}><span className="pill info">{t(`ord.how.${o.how}`)}</span><span className={`pill ${TONE[o.status]}`}>{t(`ord.s.${o.status}`)}</span></span></div>
    <div className="list">
      <div className="li"><Icon name="user" /><div className="grow">{o.name}<div className="small muted"><bdi>{o.phone}</bdi></div></div>
        {o.phone && <a className="btn sm ghost" target="_blank" rel="noreferrer" href={`https://wa.me/${o.phone}?text=${encodeURIComponent(t('ord.waText', { name: o.name, number: o.number, url: o.page_url, interpolation: { escapeValue: false } }))}`}><Icon name="whatsapp" />{t('ord.whatsapp')}</a>}</div>
      {away && <div className="li"><Icon name="truck" /><div className="grow">{o.area}، {t('ord.block')} {o.block}، {o.street}، {o.building}<div className="small muted">{t('ord.zone')}: {o.zone_name}{o.driver && ` · ${t('ord.driver')}: ${o.driver}`}</div></div></div>}
      {o.note && <div className="li"><Icon name="file" /><div className="grow">{o.note}</div></div>}
      {(o.reason || (o.status === 'cancelled' && o.ended_by)) && <div className="li"><Icon name="info" /><div className="grow">{o.status === 'cancelled' && o.ended_by && t(`ord.ended.${o.ended_by}`)} {o.reason}</div></div>}
      {open && o.hold_until && <div className="li"><Icon name="calendar" /><div className="grow small">{t('ord.holdUntil')} {when(o.hold_until, lang)}</div></div>}
    </div>
    <div className="list">{o.lines.map((l) => <div className="li" key={l.id}><div className="grow"><b>{nameOf(l, lang)}</b>{l.options && ` · ${l.options}`}<div className="small muted"><bdi>{l.qty} × {l.unit_price}</bdi> · <bdi>{l.sku}</bdi></div></div><b className="money">{formatKWD(l.total, lang)}</b></div>)}</div>
    <div>{money(t('ord.goods'), o.goods_total)}{away && money(t('ord.delivery'), o.delivery_price)}{money(t('ord.total'), o.total, true)}{o.balance !== null && money(t('ord.left'), o.balance, true)}</div>
    <ErrorText error={next.error} />
    <div className="row" style={{ flexWrap: 'wrap', gap: 8 }}>
      {o.status === 'new' && <button type="button" className="btn primary" disabled={next.busy} onClick={() => next.save({ path: `/orders/${id}/accept` })}>{t('ord.accept')}</button>}
      {o.status === 'preparing' && <button type="button" className="btn primary" disabled={next.busy} onClick={() => next.save({ path: `/orders/${id}/ready` })}>{t('ord.ready')}</button>}
      {open && can('pos.sell') && <button type="button" className={`btn ${o.status === 'ready' ? 'primary' : ''}`} onClick={() => setStep('leave')}>{t(away ? 'ord.leave' : 'ord.hand')}</button>}
      {o.status === 'out' && can('pos.sell') && <button type="button" className="btn primary" onClick={() => setStep('paid')}>{t('ord.paid')}</button>}
      {o.status === 'out' && can('pos.return') && <button type="button" className="btn" onClick={() => setStep('refused')}>{t('ord.refused')}</button>}
      {o.invoice && can('pos.invoices.view') && <Link className="btn" to={`/invoices?open=${o.invoice}`}><Icon name="receipt" />{t('ord.invoice')} <bdi>{o.invoice_number}</bdi></Link>}
      {o.page_url && <a className="btn ghost" href={o.page_url} target="_blank" rel="noreferrer"><Icon name="link" />{t('ord.page')}</a>}
      {open && <button type="button" className="btn danger" onClick={() => setStep('cancel')}>{t('ord.cancel')}</button>}
    </div>
  </Dialog>
}

export default function Orders() {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const [f, setF] = useState<{ group: Group; search: string; page: number }>({ group: 'new', search: '', page: 1 })
  const [open, setOpen] = useState<number | null>(null)
  const q = useQuery({ queryKey: ['orders', f.group, f.search, f.page], queryFn: () => fetchOrders(f.group, f.search, f.page), refetchInterval: 30000, placeholderData: keepPreviousData })
  const x = q.data
  return <div style={GAP}>
    <div><Head title={t('ord.title')} sub={t('ord.sub')} /></div>
    <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
      <div className="row" style={{ gap: 8, flexWrap: 'wrap' }} role="tablist">{GROUPS.map((g) => <button key={g} role="tab" aria-selected={!f.search && f.group === g} className={`btn sm ${!f.search && f.group === g ? 'primary' : ''}`} onClick={() => setF({ group: g, search: '', page: 1 })}>{t(`ord.g.${g}`)}{g !== 'ended' && !!x?.counts[g] && ` (${x.counts[g]})`}</button>)}</div>
      <input className="input" style={{ flex: '1 1 220px' }} type="search" maxLength={40} placeholder={t('ord.search')} aria-label={t('ord.search')} value={f.search} onChange={(e) => setF({ ...f, search: e.target.value, page: 1 })} />
    </div>
    <ErrorText error={q.error} />
    <div className="card" style={GAP}>
      {x?.results.map((o) => <button key={o.id} type="button" onClick={() => setOpen(o.id)} className="row sb" style={{ all: 'unset', cursor: 'pointer', display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: 10, borderBottom: '1px solid var(--line)', paddingBottom: 12 }}>
        <span><b>{o.name}</b> <span className="pill info">{t(`ord.how.${o.how}`)}</span> <span className={`pill ${TONE[o.status]}`}>{t(`ord.s.${o.status}`)}</span><br />
          <span className="small muted"><bdi>{o.number}</bdi> · {when(o.created_at, lang)}{o.zone_name && ` · ${o.zone_name}`}{o.driver && ` · ${o.driver}`}</span></span>
        <b className="money">{formatKWD(o.total, lang)}</b></button>)}
      {!x && !q.error && <div className="empty">{t('common.loading')}</div>}
      {x && !x.results.length && <div className="empty">{t('ord.none')}</div>}
      {x && <Pager page={f.page} count={x.count} size={x.page_size} onPage={(page) => setF({ ...f, page })} />}
    </div>
    {open && <OrderDialog id={open} onClose={() => setOpen(null)} />}
  </div>
}
