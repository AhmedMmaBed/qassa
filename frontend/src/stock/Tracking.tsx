/** Batches with their expiry, single pieces by serial number, and warranty claims. */
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router-dom'
import { api, type Branch } from '../api/client'
import { useAuth } from '../auth'
import { ErrorText } from '../components/ErrorText'
import { useSave } from '../components/hooks'
import { Dialog, Icon, nameOf, useToast } from '../components/ui'
import { useFeatures } from '../features'
import type { RProduct } from '../pages/Products'
import { either, Pager, PlaceSelect, ProductPick, SerialInput, useWarehouses, when, type Batch, type Page, type Serial } from './common'
import { dayChoices, useBuyingSettings } from './settings'

type Buyer = { invoice_id: number; number: string; date: string; qty: string; customer?: string; phone?: string }
type Trail = { id: number; kind: string; branch: string; branch_en: string; place: string; at: string; reason: string }
type BatchFull = Batch & { places: { branch: string; branch_en: string; place: string; qty: string }[]; moves: (Trail & { qty: string })[]; sold_on: Buyer[] }
type Claim = { id: number; number: string; serial_id: number; serial: string; name_ar: string; name_en: string; problem: string; in_warranty: boolean; status: string; outcome: string; replacement: string
  created_at: string; closed_at: string | null; created_by: string; events: { status: string; note: string; by: string; at: string }[] }
type SerialFull = Serial & { invoice: { id: number; number: string; customer?: string; phone?: string } | null; moves: (Trail & { in: boolean })[]; claims: Claim[] }
const HOLD = { active: 'good', blocked: 'warn', recalled: 'bad' } as const
const PIECE = { in_stock: 'good', sold: 'info', out: 'mute' } as const

function Left({ b }: { b: Batch }) {
  const { t } = useTranslation()
  const { settings } = useBuyingSettings()
  if (!b.expires_on) return <>—</>
  const d = b.days_left ?? 0
  return <><bdi className="num">{b.expires_on}</bdi> <span className={`pill ${d < 0 ? 'bad' : d <= settings.expiry_days ? 'warn' : 'good'}`}>{d < 0 ? t('stk.expired') : t('stk.daysLeft', { n: d })}</span></>
}

/** For stock that was on the shelf before its product was tracked. */
function Assign({ kind, branch, onClose }: { kind: 'batch' | 'serial'; branch: Branch; onClose: () => void }) {
  const { t, i18n } = useTranslation()
  const toast = useToast()
  const { has } = useFeatures(branch.id)
  const houses = useWarehouses(branch.id, has('warehouses'))
  const [p, setP] = useState<RProduct | null>(null)
  const [f, setF] = useState({ wh: '', number: '', qty: '', expires_on: '', made_on: '' })
  const [serials, setSerials] = useState<string[]>([])
  const save = useSave<unknown>([['batches'], ['serials'], ['stock-alerts']], () => { toast(t('common.saved')); onClose() })
  const place = { branch_id: branch.id, warehouse_id: Number(f.wh) || null, product_id: p?.id }
  return <Dialog open title={t(`stk.assign.${kind}`)} onClose={onClose} busy={save.busy || !p || (kind === 'serial' && !serials.length)}
    onSubmit={() => save.save(kind === 'batch' ? { path: '/stock/batches/assign', body: { ...place, number: f.number, qty: f.qty, expires_on: f.expires_on || null, made_on: f.made_on || null } } : { path: '/stock/serials', body: { ...place, serials } })}>
    <p className="small muted">{t('stk.assignHelp')}</p>
    {p ? <div className="li"><b className="grow">{nameOf(p, i18n.language)}</b><button type="button" className="btn ghost sm" aria-label={t('till.remove')} onClick={() => setP(null)}><Icon name="close" /></button></div> : <ProductPick branch={branch.id} onPick={(x) => setP(x)} />}
    {has('warehouses') && <PlaceSelect label={t('stk.place')} value={f.wh} onChange={(wh) => setF({ ...f, wh })} warehouses={houses.data} />}
    {kind === 'batch' ? <><div className="two"><label className="field">{t('stk.batchNo')}<input className="input" dir="ltr" value={f.number} onChange={(e) => setF({ ...f, number: e.target.value })} required /></label>
      <label className="field">{t('inv2.qty')}<input className="input" dir="ltr" inputMode="decimal" value={f.qty} onChange={(e) => setF({ ...f, qty: e.target.value })} required /></label></div>
      <div className="two"><label className="field">{t('stk.made')}<input className="input" type="date" value={f.made_on} onChange={(e) => setF({ ...f, made_on: e.target.value })} /></label>
        <label className="field">{t('stk.expiry')}<input className="input" type="date" value={f.expires_on} onChange={(e) => setF({ ...f, expires_on: e.target.value })} /></label></div></> : <SerialInput value={serials} onChange={setSerials} />}
    <ErrorText error={save.error} />
  </Dialog>
}

export function Batches({ branch, show, onShow }: { branch: Branch; show: string; onShow: (v: string) => void }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { can } = useAuth()
  const [q, setQ] = useState('')
  const { settings } = useBuyingSettings()
  const [other, setDays] = useState('')
  const days = other || String(settings.expiry_days)
  const [page, setPage] = useState(1)
  const [id, setId] = useState<number | null>(null)
  const [assign, setAssign] = useState(false)
  const list = useQuery({ queryKey: ['batches', branch.id, show, days, q, page], placeholderData: keepPreviousData, queryFn: () => api<Page<Batch>>(`/stock/batches?branch_id=${branch.id}&show=${show}&days=${days}&page=${page}&q=${encodeURIComponent(q.trim())}`) })
  return <>
    <div className="row" style={{ marginBottom: 12 }}><div className="seg">{['stock', 'near', 'expired', 'held', 'all'].map((s) => <button key={s} className={show === s ? 'on' : ''} onClick={() => { onShow(s); setPage(1) }}>{t(`stk.bs.${s}`)}</button>)}</div>
      {show === 'near' && <select className="input" style={{ width: 'auto' }} aria-label={t('stk.within')} value={days} onChange={(e) => setDays(e.target.value)}>{dayChoices(settings.expiry_days).map((d) => <option key={d} value={d}>{t('stk.daysLeft', { n: d })}</option>)}</select>}
      <input className="input" type="search" style={{ width: 220 }} placeholder={t('stk.findBatch')} aria-label={t('stk.findBatch')} value={q} onChange={(e) => { setQ(e.target.value); setPage(1) }} /><span className="grow" />
      {can('inventory.adjust') && <button className="btn" onClick={() => setAssign(true)}><Icon name="plus" />{t('stk.assign.batch')}</button>}</div>
    <ErrorText error={list.error} />
    <div className="tw"><table><thead><tr><th>{t('inv2.product')}</th><th>{t('stk.batchNo')}</th><th>{t('stk.expiry')}</th><th className="n">{t('inv2.qty')}</th><th>{t('inv2.supplier')}</th><th>{t('org.status')}</th></tr></thead>
      <tbody>{list.data?.results.map((b) => <tr key={b.id} className="click" onClick={() => setId(b.id)}><td><b>{nameOf(b, lang)}</b> <bdi className="cap muted">{b.sku}</bdi></td><td className="num">{b.number}</td><td><Left b={b} /></td><td className="n"><bdi>{b.qty}</bdi></td><td>{b.supplier || '—'}</td>
        <td><span className={`pill ${HOLD[b.status]}`}>{t(`stk.hold.${b.status}`)}</span></td></tr>)}
        {!list.data?.results.length && <tr><td colSpan={6} className="empty">{list.isPending ? t('common.loading') : t('common.empty')}</td></tr>}</tbody></table></div>
    <Pager page={list.data} onPage={setPage} />
    {id && <BatchDialog id={id} onClose={() => setId(null)} />}{assign && <Assign kind="batch" branch={branch} onClose={() => setAssign(false)} />}
  </>
}

function BatchDialog({ id, onClose }: { id: number; onClose: () => void }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { can } = useAuth()
  const toast = useToast()
  const nav = useNavigate()
  const q = useQuery({ queryKey: ['batches', 'one', id], queryFn: () => api<BatchFull>(`/stock/batches/${id}`) })
  const [hold, setHold] = useState<{ status: string; reason: string } | null>(null)
  const save = useSave<unknown>([['batches'], ['stock-alerts']], () => { toast(t('common.saved')); setHold(null) })
  const b = q.data
  return <Dialog open wide title={b ? `${nameOf(b, lang)} · ${b.number}` : t('common.loading')} onClose={onClose} busy={save.busy} submitLabel={hold ? t(`stk.setHold.${hold.status}`) : undefined}
    onSubmit={hold ? () => save.save({ path: `/stock/batches/${id}`, method: 'PATCH', body: hold }) : undefined}>
    <ErrorText error={q.error} />
    {b && <><div className="row"><span className={`pill ${HOLD[b.status]}`}>{t(`stk.hold.${b.status}`)}</span><Left b={b} />{b.status_reason && <span className="small muted">{b.status_reason}</span>}</div>
      <div className="list">{b.places.map((p, i) => <div className="li" key={i}><span className="grow">{either(p.branch, p.branch_en, lang)} · {p.place || t('stk.floor')}</span><b><bdi>{p.qty}</bdi></b></div>)}{!b.places.length && <div className="empty">{t('stk.noneLeft')}</div>}</div>
      {can('inventory.adjust') && !hold && <div className="row">{(['active', 'blocked', 'recalled'] as const).filter((s) => s !== b.status).map((s) => <button type="button" key={s} className={`btn sm ${s === 'recalled' ? 'danger' : ''}`} onClick={() => { save.reset(); setHold({ status: s, reason: '' }) }}>{t(`stk.setHold.${s}`)}</button>)}</div>}
      {hold && <><p className="small muted">{t(`stk.holdHelp.${hold.status}`)}</p><label className="field">{t('book.reason')}<input className="input" autoFocus value={hold.reason} onChange={(e) => setHold({ ...hold, reason: e.target.value })} required /></label><ErrorText error={save.error} /></>}
      <h3>{t('stk.soldOn', { n: b.sold_on.length })}</h3>
      <div className="list">{b.sold_on.slice(0, 100).map((s) => <button type="button" className="li btn ghost" key={s.invoice_id} style={{ textAlign: 'start' }} onClick={() => nav(`/invoices?open=${s.invoice_id}`)}><span className="grow"><b><bdi>{s.number}</bdi></b> <span className="cap muted"><bdi>{s.date}</bdi>{s.customer && ` · ${s.customer}`}{s.phone && <> · <bdi>+{s.phone.replace('+', '')}</bdi></>}</span></span><bdi>{s.qty}</bdi></button>)}</div>
      <details><summary className="small muted">{t('stk.history')}</summary><div className="list">{b.moves.map((m) => <div className="li small" key={m.id}><span className="grow">{t(`inv2.mk.${m.kind}`)} · {either(m.branch, m.branch_en, lang)}{m.place && ` · ${m.place}`} <span className="cap muted">{when(m.at, lang)}{m.reason && ` · ${m.reason}`}</span></span><bdi>{m.qty}</bdi></div>)}</div></details></>}
  </Dialog>
}

export function Serials({ branch }: { branch: Branch }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { can } = useAuth()
  const [q, setQ] = useState('')
  const [status, setStatus] = useState('')
  const [page, setPage] = useState(1)
  const [id, setId] = useState<number | null>(null)
  const [assign, setAssign] = useState(false)
  const list = useQuery({ queryKey: ['serials', q, status, page, q ? 0 : branch.id], placeholderData: keepPreviousData, queryFn: () => api<Page<Serial>>(`/stock/serials?page=${page}&status=${status}&q=${encodeURIComponent(q.trim())}${q.trim() ? '' : `&branch_id=${branch.id}`}`) })
  return <>
    <div className="row" style={{ marginBottom: 12 }}><input className="input" type="search" style={{ width: 280 }} autoFocus placeholder={t('stk.findSerial')} aria-label={t('stk.findSerial')} value={q} onChange={(e) => { setQ(e.target.value); setPage(1) }}
      onKeyDown={(e) => { if (e.key === 'Enter' && list.data?.results.length === 1) setId(list.data.results[0].id) }} />
      <div className="seg">{['', 'in_stock', 'sold', 'out'].map((s) => <button key={s} className={status === s ? 'on' : ''} onClick={() => { setStatus(s); setPage(1) }}>{t(s ? `stk.ps.${s}` : 'stk.view.all')}</button>)}</div><span className="grow" />
      {can('inventory.adjust') && <button className="btn" onClick={() => setAssign(true)}><Icon name="plus" />{t('stk.assign.serial')}</button>}</div>
    <ErrorText error={list.error} />
    <div className="tw"><table><thead><tr><th>{t('stk.serial')}</th><th>{t('inv2.product')}</th><th>{t('stk.place')}</th><th>{t('stk.warrantyTo')}</th><th>{t('org.status')}</th></tr></thead>
      <tbody>{list.data?.results.map((s) => <tr key={s.id} className="click" onClick={() => setId(s.id)}><td className="num">{s.serial}{s.serial2 && <div className="cap muted">{s.serial2}</div>}</td><td><b>{nameOf(s, lang)}</b> <bdi className="cap muted">{s.sku}</bdi></td>
        <td>{s.status === 'in_stock' ? `${either(s.branch, s.branch_en, lang)} · ${s.place || t('stk.floor')}` : '—'}</td><td>{s.warranty_until ? <><bdi className="num">{s.warranty_until}</bdi> {!s.in_warranty && <span className="pill mute">{t('stk.ended')}</span>}</> : '—'}</td><td><span className={`pill ${PIECE[s.status]}`}>{t(`stk.ps.${s.status}`)}</span>{s.bought_back && <> <span className="pill info">{t('stk.boughtBack')}</span></>}</td></tr>)}
        {!list.data?.results.length && <tr><td colSpan={5} className="empty">{list.isPending ? t('common.loading') : t('common.empty')}</td></tr>}</tbody></table></div>
    <Pager page={list.data} onPage={setPage} />
    {id && <SerialDialog id={id} branch={branch} onClose={() => setId(null)} />}{assign && <Assign kind="serial" branch={branch} onClose={() => setAssign(false)} />}
  </>
}

function SerialDialog({ id, branch, onClose }: { id: number; branch: Branch; onClose: () => void }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { has } = useFeatures(branch.id)
  const { can } = useAuth()
  const nav = useNavigate()
  const q = useQuery({ queryKey: ['serials', 'one', id], queryFn: () => api<SerialFull>(`/stock/serials/${id}`) })
  const [claim, setClaim] = useState(false)
  const s = q.data
  if (claim && s) return <NewClaim branch={branch} serial={s.serial} onClose={() => setClaim(false)} />
  return <Dialog open title={s ? s.serial : t('common.loading')} onClose={onClose}><ErrorText error={q.error} />
    {s && <><div className="row"><b className="grow">{nameOf(s, lang)}</b><span className={`pill ${PIECE[s.status]}`}>{t(`stk.ps.${s.status}`)}</span>{s.bought_back && <> <span className="pill info">{t('stk.boughtBack')}</span></>}</div>
      {s.serial2 && <div className="small muted">IMEI 2: <bdi>{s.serial2}</bdi></div>}
      {s.invoice && <button type="button" className="li btn ghost" style={{ textAlign: 'start' }} onClick={() => nav(`/invoices?open=${s.invoice!.id}`)}><Icon name="receipt" /><span className="grow"><b><bdi>{s.invoice.number}</bdi></b> <span className="cap muted"><bdi>{s.sold_on}</bdi>{s.invoice.customer && ` · ${s.invoice.customer}`}</span></span></button>}
      {s.warranty_until && !s.bought_back && <div className={`notice ${s.in_warranty ? 'info' : 'bad'}`}><Icon name="shield" />{t(s.in_warranty ? 'stk.inWarranty' : 'stk.outWarranty', { d: s.warranty_until })}</div>}
      {has('warranty') && s.status === 'sold' && !s.bought_back && can('pos.sell') && <button type="button" className="btn" onClick={() => setClaim(true)}><Icon name="shield" />{t('stk.newClaim')}</button>}
      {s.claims.map((c) => <div className="li small" key={c.id}><span className="grow"><b><bdi>{c.number}</bdi></b> · {c.problem}</span><span className="pill mute">{t(`stk.wc.${c.status}`)}</span></div>)}
      <h3>{t('stk.history')}</h3><div className="list">{s.moves.map((m) => <div className="li small" key={m.id}><Icon name={m.in ? 'plus' : 'undo'} /><span className="grow">{t(`inv2.mk.${m.kind}`)} · {either(m.branch, m.branch_en, lang)}{m.place && ` · ${m.place}`}<span className="cap muted" style={{ display: 'block' }}>{when(m.at, lang)}{m.reason && ` · ${m.reason}`}</span></span></div>)}</div></>}
  </Dialog>
}

function NewClaim({ branch, serial = '', onClose }: { branch: Branch; serial?: string; onClose: () => void }) {
  const { t } = useTranslation()
  const toast = useToast()
  const [f, setF] = useState({ serial, problem: '' })
  const save = useSave<Claim>([['claims'], ['serials']], (c) => { toast(t('stk.claimDone', { n: c.number })); onClose() })
  return <Dialog open title={t('stk.newClaim')} onClose={onClose} busy={save.busy} onSubmit={() => save.save({ path: '/stock/warranty', body: { branch_id: branch.id, ...f } })}>
    <label className="field">{t('stk.serial')}<input className="input" dir="ltr" autoFocus={!serial} value={f.serial} onChange={(e) => setF({ ...f, serial: e.target.value })} required /></label>
    <label className="field">{t('stk.problem')}<textarea className="input" rows={3} maxLength={300} value={f.problem} onChange={(e) => setF({ ...f, problem: e.target.value })} required /></label><ErrorText error={save.error} />
  </Dialog>
}

export function Warranty({ branch }: { branch: Branch }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { can } = useAuth()
  const toast = useToast()
  const [status, setStatus] = useState('open')
  const [page, setPage] = useState(1)
  const [add, setAdd] = useState(false)
  const [work, setWork] = useState<{ claim: Claim; status: string; note: string; outcome: string; replacement: string } | null>(null)
  const list = useQuery({ queryKey: ['claims', branch.id, status, page], placeholderData: keepPreviousData, queryFn: () => api<Page<Claim>>(`/stock/warranty?branch_id=${branch.id}&status=${status}&page=${page}`) })
  const save = useSave<Claim>([['claims'], ['serials'], ['stock-levels']], () => { toast(t('common.saved')); setWork(null) })
  const w = work, edit = !!w && w.claim.status !== 'done' && can('pos.return')
  return <>
    <div className="row" style={{ marginBottom: 12 }}><div className="seg">{['open', 'all'].map((s) => <button key={s} className={status === s ? 'on' : ''} onClick={() => { setStatus(s); setPage(1) }}>{t(`stk.cs.${s}`)}</button>)}</div><span className="grow" />
      {can('pos.sell') && <button className="btn primary" onClick={() => setAdd(true)}><Icon name="plus" />{t('stk.newClaim')}</button>}</div>
    <ErrorText error={list.error} />
    <div className="tw"><table><thead><tr><th>{t('inv.number')}</th><th>{t('inv2.product')}</th><th>{t('stk.problem')}</th><th>{t('inv.time')}</th><th>{t('org.status')}</th></tr></thead>
      <tbody>{list.data?.results.map((c) => <tr key={c.id} className="click" onClick={() => { save.reset(); setWork({ claim: c, status: c.status === 'open' ? 'repair' : c.status, note: '', outcome: '', replacement: '' }) }}><td className="num">{c.number}</td><td><b>{nameOf(c, lang)}</b><div className="cap muted"><bdi>{c.serial}</bdi></div></td>
        <td>{c.problem} {!c.in_warranty && <span className="pill bad">{t('stk.ended')}</span>}</td><td className="num small">{when(c.created_at, lang)}</td><td><span className={`pill ${c.status === 'done' ? 'good' : 'warn'}`}>{t(`stk.wc.${c.status}`)}</span>{c.outcome && <> <span className="pill mute">{t(`stk.wo.${c.outcome}`)}</span></>}</td></tr>)}
        {!list.data?.results.length && <tr><td colSpan={5} className="empty">{list.isPending ? t('common.loading') : t('common.empty')}</td></tr>}</tbody></table></div>
    <Pager page={list.data} onPage={setPage} />
    {add && <NewClaim branch={branch} onClose={() => setAdd(false)} />}
    <Dialog open={!!w} title={w ? `${w.claim.number} · ${w.claim.serial}` : ''} onClose={() => setWork(null)} busy={save.busy} onSubmit={edit ? () => save.save({ path: `/stock/warranty/${w!.claim.id}`, method: 'PATCH', body: { status: w!.status, note: w!.note, ...(w!.status === 'done' ? { outcome: w!.outcome, replacement: w!.replacement } : {}) } }) : undefined}>
      {w && <><b>{w.claim.problem}</b><div className="list">{w.claim.events.map((e, i) => <div className="li small" key={i}><span className="grow">{t(`stk.wc.${e.status}`)}{e.note && ` · ${e.note}`}</span><span className="cap muted">{e.by} · {when(e.at, lang)}</span></div>)}</div>
        {w.claim.replacement && <div className="small">{t('stk.replacement')}: <bdi>{w.claim.replacement}</bdi></div>}
        {edit && <><label className="field">{t('org.status')}<select className="input" value={w.status} onChange={(e) => setWork({ ...w, status: e.target.value })}>{['open', 'repair', 'done'].map((s) => <option key={s} value={s}>{t(`stk.wc.${s}`)}</option>)}</select></label>
          {w.status === 'done' && <label className="field">{t('stk.outcome')}<select className="input" value={w.outcome} onChange={(e) => setWork({ ...w, outcome: e.target.value })} required><option value="">—</option>{['repaired', 'replaced', 'refunded', 'rejected'].map((o) => <option key={o} value={o}>{t(`stk.wo.${o}`)}</option>)}</select></label>}
          {w.status === 'done' && w.outcome === 'replaced' && <label className="field">{t('stk.replacement')}<input className="input" dir="ltr" value={w.replacement} onChange={(e) => setWork({ ...w, replacement: e.target.value })} required /><span className="cap muted">{t('stk.replacementHelp')}</span></label>}
          <label className="field">{t('cust.notes')}<input className="input" maxLength={300} value={w.note} onChange={(e) => setWork({ ...w, note: e.target.value })} /></label></>}
        <ErrorText error={save.error} /></>}
    </Dialog>
  </>
}
