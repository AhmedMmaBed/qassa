/** Purchase orders: written, submitted, approved by somebody else, received in one or several deliveries. */
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, type Branch } from '../api/client'
import { useAuth } from '../auth'
import { BankPick } from '../components/BankPick'
import { ErrorText } from '../components/ErrorText'
import { useSave } from '../components/hooks'
import { Dialog, Icon, nameOf, useToast } from '../components/ui'
import { useFeatures } from '../features'
import { formatKWD } from '../money'
import type { RProduct } from '../pages/Products'
import { batchBody, either, Pager, PlaceSelect, ProductPick, TrackIn, useWarehouses, when, type BatchRow, type Page } from '../stock/common'
import { costText, SupplierPick, TONE, type FullOrder, type Order, type Unit, type Want } from './common'

type Line = { product_id: number; sku: string; name_ar: string; name_en: string; units: Unit[]; unit_id: string; qty: string; unit_cost: string; discount: string }
export type OrderForm = { id?: number; supplier_id: string; warehouse_id: string; expected_on: string; discount: string; note: string; request_id?: number; lines: Line[] }
export const emptyOrder = (request_id?: number, want: Want[] = []): OrderForm => ({ supplier_id: '', warehouse_id: '', expected_on: '', discount: '', note: '', request_id,
  lines: want.map((w) => ({ ...w, units: [], unit_id: '', unit_cost: '', discount: '' })) })
const FILTER = { open: 'draft,submitted,approved,partial', approve: 'submitted', done: 'received,closed,cancelled' }

export function Orders({ branch, start, onStarted }: { branch: Branch; start?: OrderForm | null; onStarted: () => void }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { can } = useAuth()
  const [show, setShow] = useState<keyof typeof FILTER>('open')
  const [q, setQ] = useState('')
  const [page, setPage] = useState(1)
  const [id, setId] = useState<number | null>(null)
  const [form, setForm] = useState<OrderForm | null>(null)
  useEffect(() => { if (start) { setForm(start); onStarted() } }, [start, onStarted])
  const list = useQuery({ queryKey: ['orders', branch.id, show, q, page], placeholderData: keepPreviousData, queryFn: () => api<Page<Order>>(`/purchasing/orders?branch_id=${branch.id}&status=${FILTER[show]}&q=${encodeURIComponent(q)}&page=${page}`) })
  return <>
    <div className="row" style={{ marginBottom: 12 }}><div className="seg">{(['open', 'approve', 'done'] as const).map((s) => <button key={s} className={show === s ? 'on' : ''} onClick={() => { setShow(s); setPage(1) }}>{t(`pur.show.${s}`)}</button>)}</div>
      <input className="input grow" type="search" style={{ maxWidth: 260 }} placeholder={t('pur.findOrder')} aria-label={t('pur.findOrder')} value={q} onChange={(e) => { setQ(e.target.value); setPage(1) }} /><span className="grow" />
      {can('inventory.order') && <button className="btn primary" onClick={() => setForm(emptyOrder())}><Icon name="plus" />{t('pur.newOrder')}</button>}</div>
    <ErrorText error={list.error} />
    <div className="tw"><table><thead><tr><th>{t('inv.number')}</th><th>{t('inv2.supplier')}</th><th>{t('pur.expected')}</th><th className="n">{t('pur.total')}</th><th>{t('pur.invoice')}</th><th>{t('org.status')}</th></tr></thead>
      <tbody>{list.data?.results.map((o) => <tr key={o.id} className="click" onClick={() => setId(o.id)}><td className="num">{o.number}</td><td>{o.supplier}</td>
        <td>{o.expected_on ? <bdi>{o.expected_on}</bdi> : '—'}{o.late && <> <span className="pill bad">{t('pur.late')}</span></>}</td><td className="n money">{formatKWD(o.total, lang)}</td>
        <td>{o.match.state === 'none' ? '—' : <span className={`pill ${{ waiting: 'warn', different: 'bad', ok: 'good' }[o.match.state]}`}>{t(`pur.match.${o.match.state}`)}</span>}</td>
        <td><span className={`pill ${TONE[o.status]}`}>{t(`pur.st.${o.status}`)}</span></td></tr>)}
        {!list.data?.results.length && <tr><td colSpan={6} className="empty">{list.isPending ? t('common.loading') : t('common.empty')}</td></tr>}</tbody></table></div>
    <Pager page={list.data} onPage={setPage} />
    {form && <OrderEdit branch={branch} form={form} onClose={() => setForm(null)} onSaved={(o) => { setForm(null); setId(o.id) }} />}
    {id && <OrderView key={id} id={id} branch={branch} onClose={() => setId(null)} onEdit={(f) => { setId(null); setForm(f) }} />}
  </>
}

/** A shown estimate only; the server works out the exact total. */
const lineTotal = (l: Line) => Math.max(0, Number(l.qty || 0) * Number(l.unit_cost || 0) - Number(l.discount || 0))

function OrderEdit({ branch, form, onClose, onSaved }: { branch: Branch; form: OrderForm; onClose: () => void; onSaved: (o: FullOrder) => void }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const toast = useToast()
  const houses = useWarehouses(branch.id)
  const [f, setF] = useState(form)
  const [idem] = useState(() => crypto.randomUUID())
  const save = useSave<FullOrder>([['orders'], ['requests']], (o) => { toast(t('common.saved')); onSaved(o) })
  const set = (l: Line, v: Partial<Line>) => setF((x) => ({ ...x, lines: x.lines.map((y) => (y === l ? { ...l, ...v } : y)) }))
  const add = (p: RProduct) => setF((x) => (x.lines.some((l) => l.product_id === p.id) ? x : { ...x, lines: [...x.lines, { product_id: p.id, sku: p.sku, name_ar: p.name_ar, name_en: p.name_en, units: p.units, unit_id: '', qty: '1', unit_cost: p.purchase_price ?? '', discount: '' }] }))
  const total = f.lines.reduce((s, l) => s + lineTotal(l), 0) - Number(f.discount || 0)
  const body = { supplier_id: Number(f.supplier_id), warehouse_id: Number(f.warehouse_id) || null, expected_on: f.expected_on || null, discount: f.discount || '0', note: f.note,
    lines: f.lines.map((l) => ({ product_id: l.product_id, unit_id: Number(l.unit_id) || null, qty: l.qty, unit_cost: l.unit_cost, discount: l.discount || '0' })) }
  return <Dialog open wide title={f.id ? t('pur.editOrder') : t('pur.newOrder')} onClose={onClose} busy={save.busy || !f.lines.length} submitLabel={t('pur.saveDraft')}
    onSubmit={() => save.save(f.id ? { path: `/purchasing/orders/${f.id}`, method: 'PUT', body } : { path: '/purchasing/orders', idempotencyKey: idem, body: { ...body, branch_id: branch.id, request_id: f.request_id ?? null } })}>
    <div className="two"><SupplierPick value={f.supplier_id} onChange={(v) => setF({ ...f, supplier_id: v })} />
      <label className="field">{t('pur.expected')}<input className="input" type="date" value={f.expected_on} onChange={(e) => setF({ ...f, expected_on: e.target.value })} /></label></div>
    {!!houses.data?.length && <PlaceSelect label={t('pur.receiveInto')} value={f.warehouse_id} onChange={(v) => setF({ ...f, warehouse_id: v })} warehouses={houses.data} />}
    <ProductPick branch={branch.id} onPick={add} />
    <div className="list">{f.lines.map((l) => { const units = l.units.filter((u) => u.for_purchase); const u = units.find((x) => String(x.id) === l.unit_id); return <div className="li" style={{ flexWrap: 'wrap' }} key={l.product_id}>
      <span className="grow" style={{ minWidth: 150 }}><b>{nameOf(l, lang)}</b> <bdi className="cap muted">{l.sku}</bdi>{u && <div className="cap muted">{t('pur.isPieces', { n: Number(l.qty || 0) * Number(u.factor) })}</div>}</span>
      <label className="cap muted" style={{ display: 'grid' }}>{t('inv2.qty')}<input className="input" dir="ltr" inputMode="decimal" style={{ width: 80 }} value={l.qty} onChange={(e) => set(l, { qty: e.target.value })} required /></label>
      {units.length > 0 && <label className="cap muted" style={{ display: 'grid' }}>{t('inv2.unit')}<select className="input" style={{ width: 110 }} value={l.unit_id} onChange={(e) => set(l, { unit_id: e.target.value })}><option value="">{t('pur.single')}</option>{units.map((x) => <option key={x.id} value={x.id}>{either(x.name_ar, x.name_en, lang)} ×{x.factor}</option>)}</select></label>}
      <label className="cap muted" style={{ display: 'grid' }}>{u ? t('pur.unitPrice', { u: either(u.name_ar, u.name_en, lang) }) : t('inv2.unitCost')}<input className="input" dir="ltr" inputMode="decimal" style={{ width: 100 }} value={l.unit_cost} onChange={(e) => set(l, { unit_cost: e.target.value })} required /></label>
      <label className="cap muted" style={{ display: 'grid' }}>{t('pur.discount')}<input className="input" dir="ltr" inputMode="decimal" placeholder="0" style={{ width: 80 }} value={l.discount} onChange={(e) => set(l, { discount: e.target.value })} /></label>
      <span className="money" style={{ minWidth: 80 }}>{formatKWD(lineTotal(l).toFixed(3), lang)}</span>
      <button type="button" className="btn ghost sm danger" aria-label={t('till.remove')} onClick={() => setF({ ...f, lines: f.lines.filter((x) => x !== l) })}><Icon name="close" /></button></div> })}</div>
    <div className="two"><label className="field">{t('pur.orderDiscount')}<input className="input" dir="ltr" inputMode="decimal" placeholder="0" value={f.discount} onChange={(e) => setF({ ...f, discount: e.target.value })} /></label>
      <label className="field">{t('cust.notes')}<input className="input" maxLength={300} value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} /></label></div>
    <div className="row sb"><b>{t('pur.total')}</b><b className="money">{formatKWD(Math.max(0, total).toFixed(3), lang)}</b></div>
    <ErrorText error={save.error} />
  </Dialog>
}

type Got = { qty: string; batches: BatchRow[]; serials: string[] }
function OrderView({ id, branch, onClose, onEdit }: { id: number; branch: Branch; onClose: () => void; onEdit: (f: OrderForm) => void }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { can, membership } = useAuth()
  const toast = useToast()
  const houses = useWarehouses(branch.id)
  const q = useQuery({ queryKey: ['orders', 'one', id], queryFn: () => api<FullOrder>(`/purchasing/orders/${id}`) })
  const [mode, setMode] = useState<'' | 'receive' | 'close' | 'send-back'>('')
  const [got, setGot] = useState<Record<number, Partial<Got>>>({})
  const [place, setPlace] = useState<string | null>(null)
  const { has } = useFeatures()
  const [bill, setBill] = useState<{ ref: string; pay: string; reference: string; tax: string; bank_id?: number | null }>({ ref: '', pay: 'later', reference: '', tax: '' })
  const [reason, setReason] = useState('')
  const [idem, setIdem] = useState(() => crypto.randomUUID())
  const [printing, setPrinting] = useState(false)
  useEffect(() => {
    if (!printing) return
    const done = () => setPrinting(false)
    window.addEventListener('afterprint', done, { once: true }); window.print()
    return () => window.removeEventListener('afterprint', done)
  }, [printing])
  const save = useSave<FullOrder>([['orders'], ['stock-levels'], ['receipts'], ['batches'], ['serials'], ['payables']], () => { toast(t('common.saved')); setMode(''); setGot({}); setReason(''); setBill({ ref: '', pay: 'later', reference: '', tax: '' }); setIdem(crypto.randomUUID()) })
  const o = q.data
  if (!o) return <Dialog open title={t('common.loading')} onClose={onClose}><ErrorText error={q.error} /></Dialog>
  const write = can('inventory.order'), boss = write && can('inventory.order.approve')
  const step = (action: string, body = {}) => save.save({ path: `/purchasing/orders/${id}/${action}`, idempotencyKey: idem, body })
  const g = (l: FullOrder['lines'][number]): Got => ({ qty: l.left, batches: [], serials: [], ...got[l.id] })
  const canGet = can('inventory.purchase') && (o.status === 'approved' || o.status === 'partial')
  const into = place ?? String(o.warehouse_id ?? '')
  const receive = () => step('receive', { warehouse_id: Number(into) || null, supplier_ref: bill.ref, tax: (bill.ref.trim() && bill.tax) || '0', pay: bill.pay, reference: bill.reference, bank_id: bill.bank_id,
    lines: o.lines.filter((l) => Number(g(l).qty) > 0).map((l) => { const x = g(l); return { line_id: l.id, qty: x.qty, batches: batchBody(l, x.batches, x.qty), serials: x.serials.map((serial) => ({ serial })) } }) })
  const main = mode === 'receive' ? { label: t('pur.do.receive'), run: receive } : mode ? { label: t(`pur.do.${mode}`), run: () => step(mode, { reason }) }
    : o.status === 'draft' && write ? { label: t('pur.do.submit'), run: () => step('submit') } : o.status === 'submitted' && boss ? { label: t('pur.do.approve'), run: () => step('approve') } : null
  const edit = () => onEdit({ id: o.id, supplier_id: String(o.supplier_id), warehouse_id: String(o.warehouse_id ?? ''), expected_on: o.expected_on ?? '', discount: Number(o.discount) ? o.discount : '', note: o.note,
    lines: o.lines.map((l) => ({ product_id: l.product_id, sku: l.sku, name_ar: l.name_ar, name_en: l.name_en, units: l.units, unit_id: String(l.units.find((u) => l.unit_name && u.name_ar === l.unit_name && u.factor === l.unit_factor)?.id ?? ''), qty: l.qty, unit_cost: String(Number(l.unit_cost)), discount: Number(l.discount) ? l.discount : '' })) })
  return <Dialog open wide title={o.number} onClose={onClose} busy={save.busy} submitLabel={main?.label} onSubmit={main ? main.run : undefined}>
    <div className="row sb"><b>{o.supplier}</b><span className={`pill ${TONE[o.status]}`}>{t(`pur.st.${o.status}`)}</span></div>
    <div className="row small muted">{(['created', 'submitted', 'approved', 'closed'] as const).filter((s) => o[s]).map((s) => <span key={s}>{t(`pur.step.${s}`)}: {o[s]!.by} · {when(o[s]!.at, lang)}</span>)}</div>
    {(o.request || o.rfq) && <div className="small muted">{o.request && <>{t('pur.fromRequest')} <bdi>{o.request.number}</bdi> </>}{o.rfq && <>{t('pur.fromRfq')} <bdi>{o.rfq.number}</bdi></>}</div>}
    {o.reason && <div className="notice">{o.reason}</div>}{o.note && <div className="small">{o.note}</div>}
    {o.status === 'submitted' && !boss && <div className="notice info">{t('pur.waitingApproval')}</div>}
    <div className="tw"><table><thead><tr><th>{t('inv2.product')}</th><th className="n">{t('pur.ordered')}</th><th className="n">{t('inv2.unitCost')}</th><th className="n">{t('pur.net')}</th><th className="n">{t('pur.arrived')}</th>{mode === 'receive' && <th className="n">{t('pur.arrivedNow')}</th>}</tr></thead>
      <tbody>{o.lines.map((l) => { const x = g(l); return <tr key={l.id}><td><b>{nameOf(l, lang)}</b> <bdi className="cap muted">{l.sku}</bdi></td>
        <td className="n"><bdi>{l.qty}</bdi> {l.unit_name || l.unit}{l.unit_name && <div className="cap muted"><bdi>{l.base_qty}</bdi> {l.unit}</div>}</td><td className="n money"><bdi>{costText(l.unit_cost, lang)}</bdi></td>
        <td className="n money">{formatKWD(l.net, lang)}</td><td className="n"><bdi>{l.received}</bdi></td>
        {mode === 'receive' && <td className="n">{Number(l.left) > 0 ? <input className="input" dir="ltr" inputMode="decimal" style={{ width: 80 }} aria-label={t('pur.arrivedNow')} value={x.qty} onChange={(e) => setGot((y) => ({ ...y, [l.id]: { ...y[l.id], qty: e.target.value } }))} /> : '✓'}</td>}</tr> })}
        <tr><td colSpan={3}><b>{t('pur.total')}</b>{Number(o.discount) > 0 && <span className="small muted"> · {t('pur.orderDiscount')} {formatKWD(o.discount, lang)}</span>}</td><td className="n money"><b>{formatKWD(o.total, lang)}</b></td><td colSpan={mode === 'receive' ? 2 : 1} /></tr></tbody></table></div>
    {mode === 'receive' && o.lines.filter((l) => (l.track_batch || l.track_serial) && Number(l.left) > 0 && Number(g(l).qty) > 0).map((l) => { const x = g(l); return <div key={l.id}><b className="small">{nameOf(l, lang)}</b>
      <TrackIn product={l} qty={x.qty} batches={x.batches} serials={x.serials} onChange={(v) => setGot((y) => ({ ...y, [l.id]: { ...y[l.id], ...v } }))} /></div> })}
    {o.receipts.length > 0 && <div className="list">{o.receipts.map((r) => <div className="li" key={r.id}><span className="grow"><bdi>{r.number}</bdi> · <bdi>{r.received_on}</bdi></span><span className="money">{formatKWD(r.total, lang)}</span>
      <span className={`pill ${r.bill ? 'good' : 'warn'}`}>{r.bill ? <>{t('inv2.bill')} <bdi>{r.bill.supplier_ref}</bdi></> : t('inv2.noBill')}</span></div>)}</div>}
    {mode === 'receive' && <>{!!houses.data?.length && <PlaceSelect label={t('pur.receiveInto')} value={into} onChange={setPlace} warehouses={houses.data} />}
      <div className="two"><label className="field">{t('inv2.supplierRefOpt')}<input className="input" dir="ltr" value={bill.ref} onChange={(e) => setBill({ ...bill, ref: e.target.value })} /></label>
        {bill.ref.trim() && <label className="field">{t('inv2.howPaid')}<select className="input" value={bill.pay} onChange={(e) => setBill({ ...bill, pay: e.target.value })}>{['later', 'cash', 'transfer'].map((p) => <option key={p} value={p}>{t(`inv2.pay_${p}`)}</option>)}</select></label>}</div>
      {has('tax') && bill.ref.trim() && <label className="field" style={{ maxWidth: 220 }}>{t('tax.onBill')}<input className="input" dir="ltr" inputMode="decimal" placeholder="0.000" value={bill.tax} onChange={(e) => setBill({ ...bill, tax: e.target.value })} /></label>}
      {bill.pay === 'transfer' && <label className="field">{t('pur.reference')}<input className="input" dir="ltr" value={bill.reference} onChange={(e) => setBill({ ...bill, reference: e.target.value })} required /></label>}
      {bill.pay === 'transfer' && <BankPick entity={branch.legal_entity} value={bill.bank_id} onChange={(bank_id) => setBill({ ...bill, bank_id })} />}</>}
    {(mode === 'close' || mode === 'send-back') && <label className="field">{t('book.reason')}<input className="input" autoFocus value={reason} onChange={(e) => setReason(e.target.value)} required /></label>}
    <ErrorText error={save.error} />
    {mode ? <button type="button" className="btn sm ghost" onClick={() => { setMode(''); save.reset() }}>{t('common.back')}</button> : <div className="row">
      {canGet && <button type="button" className="btn primary" onClick={() => setMode('receive')}><Icon name="truck" />{t('pur.do.receive')}</button>}
      {o.status === 'draft' && write && <button type="button" className="btn" onClick={edit}><Icon name="edit" />{t('common.edit')}</button>}
      {o.status !== 'draft' && o.status !== 'cancelled' && <button type="button" className="btn" onClick={() => setPrinting(true)}><Icon name="printer" />{t('inv.print')}</button>}
      {boss && (o.status === 'submitted' || o.status === 'approved') && <button type="button" className="btn ghost" onClick={() => setMode('send-back')}>{t('pur.do.send-back')}</button>}
      {write && ['draft', 'submitted', 'approved', 'partial'].includes(o.status) && <button type="button" className="btn ghost danger" onClick={() => setMode('close')}>{t(o.status === 'partial' ? 'pur.closeRest' : 'pur.do.close')}</button>}</div>}
    <div id="printArea" className="a4" hidden={!printing}><h2>{t('pur.order')} <bdi>{o.number}</bdi></h2><p><b>{membership?.tenant_name}</b> · {nameOf(branch, lang)}<br />{t('inv2.supplier')}: {o.supplier} <bdi>{o.supplier_phone}</bdi><br />{o.expected_on && <>{t('pur.expected')}: <bdi>{o.expected_on}</bdi></>}</p>
      <table><thead><tr><th>#</th><th>{t('inv2.product')}</th><th>{t('inv2.sku')}</th><th>{t('inv2.qty')}</th><th>{t('inv2.unitCost')}</th><th>{t('pur.net')}</th></tr></thead>
        <tbody>{o.lines.map((l, i) => <tr key={l.id}><td>{i + 1}</td><td>{nameOf(l, lang)}</td><td><bdi>{l.sku}</bdi></td><td><bdi>{l.qty}</bdi> {l.unit_name || l.unit}</td><td>{costText(l.unit_cost, lang)}</td><td>{formatKWD(l.net, lang)}</td></tr>)}</tbody></table>
      <p><b>{t('pur.total')}: {formatKWD(o.total, lang)}</b></p>{o.note && <p>{o.note}</p>}</div>
  </Dialog>
}
