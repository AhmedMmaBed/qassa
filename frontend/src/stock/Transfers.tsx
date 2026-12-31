/** Goods between branches: asked for, approved, sent, received, and what to do about anything missing. */
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, type Branch } from '../api/client'
import { useAuth } from '../auth'
import { ErrorText } from '../components/ErrorText'
import { useSave } from '../components/hooks'
import { Dialog, Icon, nameOf, useToast } from '../components/ui'
import type { RProduct } from '../pages/Products'
import { plus } from '../purchasing/buy'
import { either, Pager, ProductPick, scanned, SerialInput, TrackOut, when, type BatchRow, type Page } from './common'

type Side = { branch_id: number; branch_name: string; branch_name_en: string; warehouse_id: number | null; place: string; mine: boolean }
type Step = { by: string; at: string } | null
type TLine = { id: number; product_id: number; sku: string; name_ar: string; name_en: string; track_batch: boolean; track_serial: boolean; qty: string; approved: string; sent: string; received: string; lost: string; returned: string }
type Transfer = { id: number; number: string; status: 'requested' | 'approved' | 'sent' | 'review' | 'done' | 'cancelled'; note: string; from: Side; to: Side; lines: TLine[]
  requested: Step; approved: Step; sent: Step; received: Step; closed: Step }
type Place = { branch_id: number; branch_name: string; branch_name_en: string; warehouse_id: number | null; name: string; kind: string; mine: boolean }
type Work = { qty: string; batches: BatchRow[]; serials: string[]; found: string; returned: string; lost: string; returned_serials: string[]; lost_serials: string[] }

const TONE = { requested: 'info', approved: 'info', sent: 'warn', review: 'bad', done: 'good', cancelled: 'mute' } as const
const key = (p: Place) => `${p.branch_id}:${p.warehouse_id ?? ''}`
const split = (k: string) => { const [b, w] = k.split(':'); return { b: Number(b), w: Number(w) || null } }

export function Transfers({ branch }: { branch: Branch }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { can } = useAuth()
  const toast = useToast()
  const [status, setStatus] = useState('open')
  const [page, setPage] = useState(1)
  const [id, setId] = useState<number | null>(null)
  const [form, setForm] = useState<{ from: string; to: string; note: string; lines: { product: RProduct; qty: string }[] } | null>(null)
  const [idem, setIdem] = useState(() => crypto.randomUUID())
  const list = useQuery({ queryKey: ['transfers', branch.id, status, page], placeholderData: keepPreviousData, queryFn: () => api<Page<Transfer>>(`/stock/transfers?branch_id=${branch.id}&status=${status}&page=${page}`) })
  const places = useQuery({ queryKey: ['stock-places'], enabled: can('inventory.transfer'), queryFn: () => api<Place[]>('/stock/places') }).data ?? []
  const save = useSave<Transfer>([['transfers'], ['stock-alerts']], (r) => { toast(t('stk.requested', { n: r.number })); setForm(null); setIdem(crypto.randomUUID()); setId(r.id) })
  const side = (s: Side) => `${either(s.branch_name, s.branch_name_en, lang)}${s.place ? ` · ${s.place}` : ''}`
  const label = (p: Place) => `${either(p.branch_name, p.branch_name_en, lang)} · ${p.kind === 'floor' ? t('stk.floor') : p.name}`
  const f = form && split(form.from), g = form && split(form.to)
  return <>
    <div className="row" style={{ marginBottom: 12 }}><div className="seg">{['open', 'done', 'cancelled'].map((s) => <button key={s} className={status === s ? 'on' : ''} onClick={() => { setStatus(s); setPage(1) }}>{t(`stk.ts.${s}`)}</button>)}</div><span className="grow" />
      {can('inventory.transfer') && <button className="btn primary" disabled={places.length < 2} onClick={() => { save.reset(); const other = places.find((p) => p.branch_id !== branch.id); setForm({ from: other ? key(other) : '', to: `${branch.id}:`, note: '', lines: [] }) }}><Icon name="truck" />{t('stk.newTransfer')}</button>}</div>
    <ErrorText error={list.error} />
    <div className="tw"><table><thead><tr><th>{t('inv.number')}</th><th>{t('stk.from')}</th><th>{t('stk.to')}</th><th>{t('inv.items')}</th><th>{t('org.status')}</th></tr></thead>
      <tbody>{list.data?.results.map((r) => <tr key={r.id} className="click" onClick={() => setId(r.id)}><td className="num">{r.number}</td><td>{side(r.from)}</td><td>{side(r.to)}</td>
        <td className="small">{r.lines.slice(0, 3).map((l) => `${nameOf(l, lang)} ×${l.qty}`).join('، ')}{r.lines.length > 3 && ` +${r.lines.length - 3}`}</td><td><span className={`pill ${TONE[r.status]}`}>{t(`stk.ts.${r.status}`)}</span></td></tr>)}
        {!list.data?.results.length && <tr><td colSpan={5} className="empty">{list.isPending ? t('common.loading') : t('common.empty')}</td></tr>}</tbody></table></div>
    <Pager page={list.data} onPage={setPage} />

    <Dialog open={!!form} wide title={t('stk.newTransfer')} onClose={() => setForm(null)} submitLabel={t('stk.sendRequest')} busy={save.busy || !form?.lines.length || !form.from || form.from === form.to}
      onSubmit={() => save.save({ path: '/stock/transfers', idempotencyKey: idem, body: { from_branch_id: f!.b, from_warehouse_id: f!.w, to_branch_id: g!.b, to_warehouse_id: g!.w, note: form!.note, lines: form!.lines.map((l) => ({ product_id: l.product.id, qty: l.qty })) } })}>
      {form && <><p className="small muted">{t('stk.transferHelp')}</p>
        <div className="two">{(['from', 'to'] as const).map((s) => <label className="field" key={s}>{t(`stk.${s}`)}<select className="input" value={form[s]} onChange={(e) => setForm({ ...form, [s]: e.target.value })}>{places.map((p) => <option key={key(p)} value={key(p)}>{label(p)}</option>)}</select></label>)}</div>
        <ProductPick branch={branch.id} onPick={(p, scan) => setForm((x) => x && (x.lines.some((l) => l.product.id === p.id) ? { ...x, lines: x.lines.map((l) => (l.product.id === p.id ? { ...l, qty: plus(l.qty, scanned(scan)) } : l)) } : { ...x, lines: [...x.lines, { product: p, qty: scanned(scan) }] }))} />
        <div className="list">{form.lines.map((l) => <div className="li" key={l.product.id}><span className="grow"><b>{nameOf(l.product, lang)}</b> <bdi className="cap muted">{l.product.sku}</bdi></span>
          <input className="input" dir="ltr" inputMode="decimal" style={{ width: 90 }} aria-label={t('inv2.qty')} value={l.qty} onChange={(e) => setForm({ ...form, lines: form.lines.map((x) => (x === l ? { ...l, qty: e.target.value } : x)) })} />
          <button type="button" className="btn ghost sm danger" aria-label={t('till.remove')} onClick={() => setForm({ ...form, lines: form.lines.filter((x) => x !== l) })}><Icon name="close" /></button></div>)}</div>
        <label className="field">{t('cust.notes')}<input className="input" maxLength={300} value={form.note} onChange={(e) => setForm({ ...form, note: e.target.value })} /></label>
        <ErrorText error={save.error} /></>}
    </Dialog>
    {id && <TransferDialog key={id} id={id} onClose={() => setId(null)} side={side} />}
  </>
}

function TransferDialog({ id, onClose, side }: { id: number; onClose: () => void; side: (s: Side) => string }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { can } = useAuth()
  const toast = useToast()
  const q = useQuery({ queryKey: ['transfers', 'one', id], queryFn: () => api<Transfer>(`/stock/transfers/${id}`) })
  const [work, setWork] = useState<Record<number, Partial<Work>>>({})
  const [reason, setReason] = useState('')
  const [drop, setDrop] = useState(false)
  const [idem, setIdem] = useState(() => crypto.randomUUID())
  const save = useSave<Transfer>([['transfers'], ['stock-alerts'], ['stock-levels'], ['batches'], ['serials']], () => { toast(t('common.saved')); setWork({}); setReason(''); setDrop(false); setIdem(crypto.randomUUID()) })
  const d = q.data
  if (!d) return <Dialog open title={t('common.loading')} onClose={onClose}><ErrorText error={q.error} /></Dialog>
  const move = can('inventory.transfer'), boss = move && can('inventory.transfer.approve')
  const act = d.status === 'requested' && boss && d.from.mine ? 'approve' : d.status === 'approved' && move && d.from.mine ? 'send' : d.status === 'sent' && move && d.to.mine ? 'receive' : d.status === 'review' && boss && (d.from.mine || d.to.mine) ? 'settle' : null
  const base = (l: TLine) => (act === 'approve' ? l.qty : act === 'send' ? l.approved : act === 'receive' ? l.sent : '0')
  const w = (l: TLine): Work => ({ qty: base(l), batches: [], serials: [], found: '', returned: '', lost: '', returned_serials: [], lost_serials: [], ...work[l.id] })
  const set = (l: TLine, v: Partial<Work>) => setWork((x) => ({ ...x, [l.id]: { ...x[l.id], ...v } }))
  const missing = (l: TLine) => String(Math.round((Number(l.sent) - Number(l.received)) * 1000) / 1000)
  const open = act === 'settle' ? d.lines.filter((l) => Number(missing(l)) > 0) : d.lines
  // receiving a tracked product in full needs no typing: the pieces that were sent are the pieces that arrive
  const body = () => ({ reason, lines: open.map((l) => { const x = w(l); return act === 'settle'
    ? { line_id: l.id, found: x.found || '0', returned: x.returned || '0', lost: x.lost || '0', serials: x.serials, returned_serials: x.returned_serials, lost_serials: x.lost_serials }
    : { line_id: l.id, qty: x.qty || '0', serials: x.serials, batches: x.batches.map((b) => ({ batch_id: b.batch_id, qty: b.qty })) } }) })
  const steps = (['requested', 'approved', 'sent', 'received', 'closed'] as const).filter((s) => d[s])
  return <Dialog open wide title={d.number} onClose={onClose} busy={save.busy} submitLabel={act ? t(`stk.do.${act}`) : undefined}
    onSubmit={act && !drop ? () => save.save({ path: `/stock/transfers/${id}/${act}`, idempotencyKey: idem, body: body() }) : undefined}>
    <div className="row sb"><b>{side(d.from)} {lang === 'ar' ? '←' : '→'} {side(d.to)}</b><span className={`pill ${TONE[d.status]}`}>{t(`stk.ts.${d.status}`)}</span></div>
    {d.note && <div className="small muted">{d.note}</div>}
    <div className="row small muted">{steps.map((s) => <span key={s}>{t(`stk.st.${s}`)}: {d[s]!.by} · {when(d[s]!.at, lang)}</span>)}</div>
    {act && <div className="notice info">{t(`stk.doHelp.${act}`)}</div>}
    <div className="tw"><table><thead><tr><th>{t('inv2.product')}</th><th className="n">{t('stk.asked')}</th><th className="n">{t('stk.ts.approved')}</th><th className="n">{t('stk.ts.sent')}</th><th className="n">{t('stk.arrived')}</th>{act && act !== 'settle' && <th className="n">{t('inv2.qty')}</th>}</tr></thead>
      <tbody>{d.lines.map((l) => { const x = w(l); return <tr key={l.id}><td><b>{nameOf(l, lang)}</b> <bdi className="cap muted">{l.sku}</bdi>
        {(Number(l.lost) > 0 || Number(l.returned) > 0) && <div className="cap muted">{Number(l.lost) > 0 && `${t('stk.lost')}: ${l.lost} `}{Number(l.returned) > 0 && `${t('stk.returned')}: ${l.returned}`}</div>}
        {act === 'send' && Number(x.qty) > 0 && <TrackOut product={l} productId={l.product_id} branch={d.from.branch_id} warehouse={String(d.from.warehouse_id ?? '')} qty={x.qty} batches={x.batches} serials={x.serials} onChange={(v) => set(l, v)} />}
        {act === 'receive' && l.track_serial && Number(x.qty) > 0 && Number(x.qty) < Number(l.sent) && <SerialInput value={x.serials} need={Number(x.qty)} onChange={(serials) => set(l, { serials })} />}
        {act === 'settle' && Number(missing(l)) > 0 && <div><div className="small"><b>{t('stk.missing', { n: missing(l) })}</b></div><div className="row">{(['found', 'returned', 'lost'] as const).map((k) => <label className="field" key={k} style={{ width: 120 }}>{t(`stk.${k}`)}
          <input className="input" dir="ltr" inputMode="decimal" placeholder="0" disabled={!(k === 'found' ? d.to : d.from).mine} value={x[k]} onChange={(e) => set(l, { [k]: e.target.value })} /></label>)}</div>
          {l.track_serial && ([['found', 'serials'], ['returned', 'returned_serials'], ['lost', 'lost_serials']] as const).filter(([k]) => Number(x[k]) > 0 && Number(x[k]) < Number(missing(l))).map(([k, s]) => <div key={k}><span className="cap">{t(`stk.${k}`)}</span><SerialInput value={x[s]} need={Number(x[k])} onChange={(v) => set(l, { [s]: v })} /></div>)}</div>}</td>
        <td className="n"><bdi>{l.qty}</bdi></td><td className="n"><bdi>{l.approved}</bdi></td><td className="n"><bdi>{l.sent}</bdi></td><td className="n"><bdi>{l.received}</bdi></td>
        {act && act !== 'settle' && <td className="n"><input className="input" dir="ltr" inputMode="decimal" style={{ width: 80 }} aria-label={t('inv2.qty')} value={x.qty} onChange={(e) => set(l, { qty: e.target.value })} /></td>}</tr> })}</tbody></table></div>
    {(act === 'settle' || drop) && <label className="field">{t('book.reason')}<input className="input" value={reason} onChange={(e) => setReason(e.target.value)} required /></label>}
    <ErrorText error={save.error} />
    {move && (d.status === 'requested' || d.status === 'approved') && (drop
      ? <div className="row"><button type="button" className="btn danger" disabled={!reason.trim() || save.busy} onClick={() => save.save({ path: `/stock/transfers/${id}/cancel`, idempotencyKey: idem, body: { reason } })}>{t('stk.cancelTransfer')}</button><button type="button" className="btn" onClick={() => setDrop(false)}>{t('common.cancel')}</button></div>
      : <button type="button" className="btn sm ghost danger" onClick={() => setDrop(true)}>{t('stk.cancelTransfer')}</button>)}
  </Dialog>
}
