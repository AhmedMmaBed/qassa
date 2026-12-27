/** What a branch asks for, and the prices suppliers answered with. Both end in a purchase order. */
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, type Branch } from '../api/client'
import { useAuth } from '../auth'
import { ErrorText } from '../components/ErrorText'
import { useSave } from '../components/hooks'
import { Dialog, Icon, nameOf, useToast } from '../components/ui'
import { formatKWD } from '../money'
import { Pager, type Page } from '../stock/common'
import { costText, TONE, useSuppliers, WantList, type Named, type Want } from './common'

type Ref = { id: number; number: string }
type PRequest = { id: number; number: string; status: 'requested' | 'approved' | 'rejected' | 'ordered' | 'cancelled'; needed_on: string | null; note: string; by: string; at: string; decided_by: string | null
  decision_note: string; lines: (Named & { qty: string; note: string })[]; orders: Ref[]; rfqs: Ref[] }
type Rfq = { id: number; number: string; status: 'open' | 'awarded' | 'cancelled'; answer_by: string | null; note: string; by: string; lines: (Named & { id: number; qty: string; offers: Record<string, string>; best: number[] })[]
  quotes: { id: number; supplier_id: number; supplier: string; answered: boolean; expired: boolean; valid_until: string | null; lead_days: number | null; note: string; offered: number; total: string }[]; orders: Ref[] }
export type Ask = { request_id?: number; lines: Want[] }

export function Requests({ branch, onOrder, onAsk }: { branch: Branch; onOrder: (id: number, w: Want[]) => void; onAsk: (a: Ask) => void }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { can } = useAuth()
  const toast = useToast()
  const [page, setPage] = useState(1)
  const [show, setShow] = useState('requested,approved')
  const [form, setForm] = useState<{ needed_on: string; note: string; lines: Want[] } | null>(null)
  const [id, setId] = useState<number | null>(null)
  const [reason, setReason] = useState<string | null>(null)
  const [idem, setIdem] = useState(() => crypto.randomUUID())
  const list = useQuery({ queryKey: ['requests', branch.id, show, page], placeholderData: keepPreviousData, queryFn: () => api<Page<PRequest>>(`/purchasing/requests?branch_id=${branch.id}&status=${show}&page=${page}`) })
  const done = () => { toast(t('common.saved')); setForm(null); setReason(null); setIdem(crypto.randomUUID()) }
  const make = useSave<PRequest>([['requests']], done), step = useSave<PRequest>([['requests']], () => { done(); setId(null) })
  const r = list.data?.results.find((x) => x.id === id)
  const act = (a: string) => step.save({ path: `/purchasing/requests/${id}/${a}`, idempotencyKey: idem, body: { reason: reason ?? '' } })
  const write = can('inventory.order'), boss = write && can('inventory.order.approve')
  const want = (x: PRequest): Want[] => x.lines.map((l) => ({ product_id: l.product_id, sku: l.sku, name_ar: l.name_ar, name_en: l.name_en, unit: l.unit, qty: l.qty }))
  return <>
    <div className="row" style={{ marginBottom: 12 }}><div className="seg">{([['open', 'requested,approved'], ['done', 'ordered,rejected,cancelled']] as const).map(([k, s]) => <button key={k} className={show === s ? 'on' : ''} onClick={() => { setShow(s); setPage(1) }}>{t(`pur.show.${k}`)}</button>)}</div><span className="grow" />
      {write && <button className="btn primary" onClick={() => { make.reset(); setForm({ needed_on: '', note: '', lines: [] }) }}><Icon name="plus" />{t('pur.newRequest')}</button>}</div>
    <ErrorText error={list.error} />
    <div className="tw"><table><thead><tr><th>{t('inv.number')}</th><th>{t('inv.items')}</th><th>{t('pur.neededOn')}</th><th>{t('pur.by')}</th><th>{t('org.status')}</th></tr></thead>
      <tbody>{list.data?.results.map((x) => <tr key={x.id} className="click" onClick={() => { step.reset(); setReason(null); setId(x.id) }}><td className="num">{x.number}</td><td className="small">{x.lines.slice(0, 3).map((l) => `${nameOf(l, lang)} ×${l.qty}`).join('، ')}{x.lines.length > 3 && ` +${x.lines.length - 3}`}</td>
        <td><bdi>{x.needed_on ?? '—'}</bdi></td><td>{x.by}</td><td><span className={`pill ${TONE[x.status]}`}>{t(`pur.rs.${x.status}`)}</span></td></tr>)}
        {!list.data?.results.length && <tr><td colSpan={5} className="empty">{list.isPending ? t('common.loading') : t('common.empty')}</td></tr>}</tbody></table></div>
    <Pager page={list.data} onPage={setPage} />
    <Dialog open={!!form} wide title={t('pur.newRequest')} onClose={() => setForm(null)} busy={make.busy || !form?.lines.length} submitLabel={t('stk.sendRequest')}
      onSubmit={() => make.save({ path: '/purchasing/requests', idempotencyKey: idem, body: { branch_id: branch.id, needed_on: form!.needed_on || null, note: form!.note, lines: form!.lines.map((l) => ({ product_id: l.product_id, qty: l.qty })) } })}>
      {form && <><WantList branch={branch.id} lines={form.lines} onChange={(lines) => setForm({ ...form, lines })} />
        <div className="two"><label className="field">{t('pur.neededOn')}<input className="input" type="date" value={form.needed_on} onChange={(e) => setForm({ ...form, needed_on: e.target.value })} /></label>
          <label className="field">{t('cust.notes')}<input className="input" maxLength={300} value={form.note} onChange={(e) => setForm({ ...form, note: e.target.value })} /></label></div><ErrorText error={make.error} /></>}
    </Dialog>
    {r && <Dialog open wide title={r.number} onClose={() => setId(null)} busy={step.busy} submitLabel={reason !== null ? t('pur.do.reject') : r.status === 'requested' && boss ? t('pur.do.approve') : undefined}
      onSubmit={reason !== null ? () => act('reject') : r.status === 'requested' && boss ? () => act('approve') : undefined}>
      <div className="row sb"><span className="small muted">{r.by}{r.decided_by && <> · {r.decided_by}</>}</span><span className={`pill ${TONE[r.status]}`}>{t(`pur.rs.${r.status}`)}</span></div>
      {r.note && <div className="small">{r.note}</div>}{r.decision_note && <div className="notice">{r.decision_note}</div>}
      <div className="list">{r.lines.map((l) => <div className="li" key={l.product_id}><span className="grow"><b>{nameOf(l, lang)}</b> <bdi className="cap muted">{l.sku}</bdi></span><b><bdi>{l.qty}</bdi> {l.unit}</b></div>)}</div>
      {[...r.rfqs, ...r.orders].length > 0 && <div className="small muted">{[...r.rfqs, ...r.orders].map((x) => <bdi key={x.number}>{x.number} </bdi>)}</div>}
      {reason !== null && <label className="field">{t('book.reason')}<input className="input" autoFocus value={reason} onChange={(e) => setReason(e.target.value)} required /></label>}
      <ErrorText error={step.error} />
      {reason === null && <div className="row">
        {write && (r.status === 'approved' || r.status === 'ordered') && <><button type="button" className="btn primary" onClick={() => onOrder(r.id, want(r))}>{t('pur.makeOrder')}</button><button type="button" className="btn" onClick={() => onAsk({ request_id: r.id, lines: want(r) })}>{t('pur.askPrices')}</button></>}
        {r.status === 'requested' && boss && <button type="button" className="btn danger" onClick={() => setReason('')}>{t('pur.do.reject')}</button>}
        {write && (r.status === 'requested' || r.status === 'approved') && <button type="button" className="btn ghost danger" onClick={() => act('cancel')}>{t('pur.cancelRequest')}</button>}</div>}
    </Dialog>}
  </>
}

export function Quotes({ branch, start }: { branch: Branch; start?: Ask | null }) {
  const { t } = useTranslation()
  const { can } = useAuth()
  const toast = useToast()
  const suppliers = useSuppliers()
  const [page, setPage] = useState(1)
  const [form, setForm] = useState<(Ask & { suppliers: number[]; answer_by: string; note: string }) | null>(start ? { ...start, suppliers: [], answer_by: '', note: '' } : null)
  const [id, setId] = useState<number | null>(null)
  const [idem, setIdem] = useState(() => crypto.randomUUID())
  const list = useQuery({ queryKey: ['rfqs', branch.id, page], placeholderData: keepPreviousData, queryFn: () => api<Page<Rfq>>(`/purchasing/rfqs?branch_id=${branch.id}&page=${page}`) })
  const save = useSave<Rfq>([['rfqs'], ['requests']], (r) => { toast(t('common.saved')); setForm(null); setIdem(crypto.randomUUID()); setId(r.id) })
  return <>
    <div className="row" style={{ marginBottom: 12 }}><span className="grow small muted">{t('pur.rfqHelp')}</span>
      {can('inventory.order') && <button className="btn primary" onClick={() => { save.reset(); setForm({ lines: [], suppliers: [], answer_by: '', note: '' }) }}><Icon name="plus" />{t('pur.askPrices')}</button>}</div>
    <ErrorText error={list.error} />
    <div className="tw"><table><thead><tr><th>{t('inv.number')}</th><th>{t('inv.items')}</th><th>{t('pur.answers')}</th><th>{t('pur.answerBy')}</th><th>{t('org.status')}</th></tr></thead>
      <tbody>{list.data?.results.map((r) => <tr key={r.id} className="click" onClick={() => setId(r.id)}><td className="num">{r.number}</td><td className="num">{r.lines.length}</td><td><bdi>{r.quotes.filter((q) => q.answered).length} / {r.quotes.length}</bdi></td>
        <td><bdi>{r.answer_by ?? '—'}</bdi></td><td><span className={`pill ${TONE[r.status]}`}>{t(`pur.qs.${r.status}`)}</span></td></tr>)}
        {!list.data?.results.length && <tr><td colSpan={5} className="empty">{list.isPending ? t('common.loading') : t('common.empty')}</td></tr>}</tbody></table></div>
    <Pager page={list.data} onPage={setPage} />
    <Dialog open={!!form} wide title={t('pur.askPrices')} onClose={() => setForm(null)} busy={save.busy || !form?.lines.length || !form.suppliers.length}
      onSubmit={() => save.save({ path: '/purchasing/rfqs', idempotencyKey: idem, body: { branch_id: branch.id, request_id: form!.request_id ?? null, supplier_ids: form!.suppliers, answer_by: form!.answer_by || null, note: form!.note, lines: form!.lines.map((l) => ({ product_id: l.product_id, qty: l.qty })) } })}>
      {form && <><WantList branch={branch.id} lines={form.lines} onChange={(lines) => setForm({ ...form, lines })} />
        <div className="field">{t('inv2.tab.suppliers')}<div className="row">{suppliers.filter((s) => s.is_active).map((s) => { const on = form.suppliers.includes(s.id); return <label key={s.id} className={`pill ${on ? 'good' : 'mute'}`} style={{ cursor: 'pointer' }}>
          <input type="checkbox" checked={on} onChange={() => setForm({ ...form, suppliers: on ? form.suppliers.filter((x) => x !== s.id) : [...form.suppliers, s.id] })} /> {s.name}</label> })}</div></div>
        <label className="field">{t('pur.answerBy')}<input className="input" type="date" value={form.answer_by} onChange={(e) => setForm({ ...form, answer_by: e.target.value })} /></label><ErrorText error={save.error} /></>}
    </Dialog>
    {id && <Compare key={id} id={id} onClose={() => setId(null)} />}
  </>
}

function Compare({ id, onClose }: { id: number; onClose: () => void }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { can } = useAuth()
  const toast = useToast()
  const q = useQuery({ queryKey: ['rfqs', 'one', id], queryFn: () => api<Rfq>(`/purchasing/rfqs/${id}`) })
  const [ans, setAns] = useState<{ supplier_id: number; name: string; costs: Record<number, string>; valid_until: string; lead_days: string; note: string } | null>(null)
  const [picks, setPicks] = useState<Record<number, number>>({})
  const [idem, setIdem] = useState(() => crypto.randomUUID())
  const save = useSave<Rfq>([['rfqs'], ['orders'], ['requests']], (r) => { toast(r.status === 'awarded' ? t('pur.ordersMade', { n: r.orders.length }) : t('common.saved')); setAns(null); setIdem(crypto.randomUUID()) })
  const r = q.data
  if (!r) return <Dialog open title={t('common.loading')} onClose={onClose}><ErrorText error={q.error} /></Dialog>
  const open = r.status === 'open' && can('inventory.order')
  const pick = (l: Rfq['lines'][number]) => picks[l.id] ?? l.best[0]
  const chosen = r.lines.filter((l) => pick(l))
  const step = (a: string, body = {}) => save.save({ path: `/purchasing/rfqs/${id}/${a}`, idempotencyKey: idem, body })
  if (ans) return <Dialog open title={t('pur.pricesOf', { s: ans.name })} onClose={() => setAns(null)} busy={save.busy}
    onSubmit={() => step('answer', { supplier_id: ans.supplier_id, valid_until: ans.valid_until || null, lead_days: ans.lead_days === '' ? null : Number(ans.lead_days), note: ans.note, costs: Object.entries(ans.costs).filter(([, c]) => c !== '').map(([l, c]) => ({ line_id: Number(l), unit_cost: c })) })}>
    <p className="small muted">{t('pur.answerHelp')}</p>
    <div className="list">{r.lines.map((l) => <label className="li" key={l.id}><span className="grow"><b>{nameOf(l, lang)}</b> <span className="muted">×<bdi>{l.qty}</bdi></span></span><input className="input" dir="ltr" inputMode="decimal" style={{ width: 110 }} value={ans.costs[l.id] ?? ''} onChange={(e) => setAns({ ...ans, costs: { ...ans.costs, [l.id]: e.target.value } })} /></label>)}</div>
    <div className="two"><label className="field">{t('pur.validUntil')}<input className="input" type="date" value={ans.valid_until} onChange={(e) => setAns({ ...ans, valid_until: e.target.value })} /></label>
      <label className="field">{t('pur.leadDays')}<input className="input" dir="ltr" inputMode="numeric" value={ans.lead_days} onChange={(e) => setAns({ ...ans, lead_days: e.target.value })} /></label></div>
    <label className="field">{t('cust.notes')}<input className="input" maxLength={300} value={ans.note} onChange={(e) => setAns({ ...ans, note: e.target.value })} /></label><ErrorText error={save.error} />
  </Dialog>
  return <Dialog open wide title={r.number} onClose={onClose} busy={save.busy || !chosen.length} submitLabel={open ? t('pur.award') : undefined} onSubmit={open ? () => step('award', { picks: chosen.map((l) => ({ line_id: l.id, quote_id: pick(l) })) }) : undefined}>
    <div className="row sb"><span className="small muted">{open ? t('pur.pickHelp') : r.orders.map((o) => o.number).join(' ')}</span><span className={`pill ${TONE[r.status]}`}>{t(`pur.qs.${r.status}`)}</span></div>
    <div className="tw"><table><thead><tr><th>{t('inv2.product')}</th><th className="n">{t('inv2.qty')}</th>{r.quotes.map((x) => <th key={x.id}>{x.supplier}{x.expired && <> <span className="pill bad">{t('pur.expired')}</span></>}<div className="cap muted">{x.lead_days !== null && t('pur.inDays', { n: x.lead_days })}</div></th>)}</tr></thead>
      <tbody>{r.lines.map((l) => <tr key={l.id}><td><b>{nameOf(l, lang)}</b></td><td className="n"><bdi>{l.qty}</bdi></td>{r.quotes.map((x) => <td key={x.id}>{l.offers[x.id] === undefined ? '—' : <label className="row" style={{ gap: 6 }}>
        {open && <input type="radio" name={`l${l.id}`} disabled={x.expired} checked={pick(l) === x.id} onChange={() => setPicks({ ...picks, [l.id]: x.id })} />}<span className="money">{costText(l.offers[x.id], lang)}</span>{l.best.includes(x.id) && <span className="pill good">{t('pur.lowest')}</span>}</label>}</td>)}</tr>)}
        <tr><td colSpan={2}><b>{t('pur.total')}</b></td>{r.quotes.map((x) => <td key={x.id}>{x.answered ? <><b className="money">{formatKWD(x.total, lang)}</b>{x.offered < r.lines.length && <div className="cap muted">{t('pur.offered', { n: x.offered, all: r.lines.length })}</div>}</> : '—'}
          {open && <div><button type="button" className="btn sm" onClick={() => { save.reset(); setAns({ supplier_id: x.supplier_id, name: x.supplier, costs: Object.fromEntries(r.lines.filter((l) => l.offers[x.id] !== undefined).map((l) => [l.id, String(Number(l.offers[x.id]))])), valid_until: x.valid_until ?? '', lead_days: x.lead_days === null ? '' : String(x.lead_days), note: x.note }) }}>{t(x.answered ? 'common.edit' : 'pur.typePrices')}</button></div>}</td>)}</tr></tbody></table></div>
    <ErrorText error={save.error} />
    {open && <button type="button" className="btn sm ghost danger" onClick={() => step('cancel')}>{t('pur.cancelRfq')}</button>}
  </Dialog>
}
