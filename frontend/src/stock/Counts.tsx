/** Stocktaking: start a count, scan, review the differences, approve. */
import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, ApiError, type Branch, type Member } from '../api/client'
import { useAuth } from '../auth'
import { ErrorText } from '../components/ErrorText'
import { useSave } from '../components/hooks'
import { Dialog, Icon, nameOf, useToast } from '../components/ui'
import { useFeatures } from '../features'
import { formatKWD } from '../money'
import { catTree, useCategories, type RProduct } from '../pages/Products'
import { either, Pager, PlaceSelect, ProductPick, useWarehouses, when, type Page } from './common'
import { useBuyingSettings } from './settings'
import { flush, load, store, type CountLine, type Entry, type Result } from './countQueue'

type Count = { id: number; number: string; branch_id: number; place: string; warehouse_id: number | null; scope: string; blind: boolean; note: string; status: 'counting' | 'review' | 'approved' | 'cancelled'
  created_by: string; created_at: string; submitted_by: string; submitted_at: string | null; closed_by: string; closed_at: string | null; lines: number; counted: number; differences: number | null; members: { id: number; name: string }[] }
type Full = Count & { items: Page<CountLine> }
type Form = { scope: string; warehouse: string; blind: boolean; note: string; categories: number[]; locations: number[]; products: RProduct[]; members: number[]; size: string }
const TONE = { counting: 'info', review: 'warn', approved: 'good', cancelled: 'mute' } as const
const flip = (list: number[], x: number) => (list.includes(x) ? list.filter((y) => y !== x) : [...list, x])

export function Counts({ branch }: { branch: Branch }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { can } = useAuth()
  const { has } = useFeatures(branch.id)
  const [status, setStatus] = useState('open')
  const [page, setPage] = useState(1)
  const [id, setId] = useState<number | null>(null)
  const [form, setForm] = useState<Form | null>(null)
  const cats = useCategories()
  const houses = useWarehouses(branch.id, has('warehouses'))
  const locs = useQuery({ queryKey: ['locations', branch.id, form?.warehouse ?? ''], enabled: form?.scope === 'location', queryFn: () => api<{ id: number; code: string; name: string }[]>(`/stock/locations?branch_id=${branch.id}&warehouse_id=${form?.warehouse || 0}`) })
  const team = useQuery({ queryKey: ['users'], enabled: !!form && can('org.manage'), queryFn: () => api<Member[]>('/users') })
  const list = useQuery({ queryKey: ['counts', branch.id, status, page], placeholderData: keepPreviousData, queryFn: () => api<Page<Count>>(`/stock/counts?branch_id=${branch.id}&status=${status}&page=${page}`) })
  const { settings } = useBuyingSettings()
  const start = useSave<Count>([['counts'], ['stock-alerts']], (c) => { setForm(null); setId(c.id) })
  if (id) return <CountScreen id={id} branch={branch} onBack={() => setId(null)} />
  const scopes = ['full', 'category', ...(has('warehouses') ? ['location'] : []), 'products', 'cycle']
  const chips = (rows: { id: number; name: string }[] | undefined, value: number[], on: (v: number[]) => void) => <div className="row chips">{rows?.map((r) => <button type="button" key={r.id} aria-pressed={value.includes(r.id)} className={`pill ${value.includes(r.id) ? 'good' : 'mute'}`} onClick={() => on(flip(value, r.id))}>{r.name}</button>)}
    {rows?.length === 0 && <span className="cap muted">{t('common.empty')}</span>}</div>
  const incomplete = !!form && ((form.scope === 'category' && !form.categories.length) || (form.scope === 'location' && !form.locations.length) || (form.scope === 'products' && !form.products.length))
  return <>
    <div className="row" style={{ marginBottom: 12 }}><div className="seg">{['open', 'all'].map((s) => <button key={s} className={status === s ? 'on' : ''} onClick={() => { setStatus(s); setPage(1) }}>{t(`stk.cs.${s}`)}</button>)}</div><span className="grow" />
      <button className="btn primary" onClick={() => { start.reset(); setForm({ scope: 'full', warehouse: '', blind: settings.count_blind, note: '', categories: [], locations: [], products: [], members: [], size: '50' }) }}><Icon name="plus" />{t('stk.newCount')}</button></div>
    <ErrorText error={list.error} />
    <div className="tw"><table><thead><tr><th>{t('inv.number')}</th><th>{t('stk.place')}</th><th>{t('stk.scope')}</th><th className="n">{t('stk.progress')}</th><th>{t('stk.startedBy')}</th><th>{t('org.status')}</th></tr></thead>
      <tbody>{list.data?.results.map((c) => <tr key={c.id} className="click" onClick={() => setId(c.id)}><td className="num">{c.number}</td><td>{c.place || t('stk.floor')}</td><td>{t(`stk.sc.${c.scope}`)}</td><td className="n"><bdi>{c.counted} / {c.lines}</bdi></td>
        <td className="small">{c.created_by} · {when(c.created_at, lang)}</td><td><span className={`pill ${TONE[c.status]}`}>{t(`stk.cs.${c.status}`)}</span></td></tr>)}
        {!list.data?.results.length && <tr><td colSpan={6} className="empty">{list.isPending ? t('common.loading') : t('common.empty')}</td></tr>}</tbody></table></div>
    <Pager page={list.data} onPage={setPage} />
    <Dialog open={!!form} title={t('stk.newCount')} onClose={() => setForm(null)} busy={start.busy || incomplete} submitLabel={t('stk.startCount')}
      onSubmit={() => start.save({ path: '/stock/counts', body: { branch_id: branch.id, warehouse_id: Number(form!.warehouse) || null, scope: form!.scope, blind: form!.blind, note: form!.note, category_ids: form!.categories, location_ids: form!.locations,
        product_ids: form!.products.map((p) => p.id), membership_ids: form!.members, size: Number(form!.size) || 50 } })}>
      {form && <>{has('warehouses') && <PlaceSelect label={t('stk.place')} value={form.warehouse} warehouses={houses.data} onChange={(warehouse) => setForm({ ...form, warehouse, locations: [] })} />}
        <label className="field">{t('stk.scope')}<select className="input" value={form.scope} onChange={(e) => setForm({ ...form, scope: e.target.value })}>{scopes.map((s) => <option key={s} value={s}>{t(`stk.sc.${s}`)}</option>)}</select><span className="cap muted">{t(`stk.sch.${form.scope}`)}</span></label>
        {form.scope === 'category' && chips(catTree(cats.data ?? []).filter((c) => c.is_active).map((c) => ({ id: c.id, name: nameOf(c, lang) })), form.categories, (categories) => setForm({ ...form, categories }))}
        {form.scope === 'location' && chips(locs.data?.map((l) => ({ id: l.id, name: l.name ? `${l.code} · ${l.name}` : l.code })), form.locations, (locations) => setForm({ ...form, locations }))}
        {form.scope === 'products' && <><ProductPick branch={branch.id} onPick={(p) => setForm((f) => f && (f.products.some((x) => x.id === p.id) ? f : { ...f, products: [...f.products, p] }))} />
          <div className="row chips">{form.products.map((p) => <button type="button" key={p.id} className="pill info" onClick={() => setForm({ ...form, products: form.products.filter((x) => x.id !== p.id) })}>{nameOf(p, lang)} ×</button>)}</div></>}
        {form.scope === 'cycle' && <label className="field">{t('stk.howMany')}<input className="input" dir="ltr" type="number" min={1} max={1000} value={form.size} onChange={(e) => setForm({ ...form, size: e.target.value })} /></label>}
        <label className="chk"><span>{t('stk.blind')}<div className="cap muted">{t('stk.blindHelp')}</div></span><input type="checkbox" className="sw" checked={form.blind} onChange={(e) => setForm({ ...form, blind: e.target.checked })} /></label>
        {!!team.data?.length && <details><summary className="small muted">{t('stk.whoCounts')}</summary>{chips(team.data.filter((m) => m.is_active).map((m) => ({ id: m.id, name: m.full_name })), form.members, (members) => setForm({ ...form, members }))}</details>}
        <label className="field">{t('cust.notes')}<input className="input" maxLength={300} value={form.note} onChange={(e) => setForm({ ...form, note: e.target.value })} /></label><ErrorText error={start.error} /></>}
    </Dialog>
  </>
}

function CountScreen({ id, branch, onBack }: { id: number; branch: Branch; onBack: () => void }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { can } = useAuth()
  const toast = useToast()
  const qc = useQueryClient()
  const [show, setShow] = useState('counted')
  const [q, setQ] = useState('')
  const [page, setPage] = useState(1)
  const [code, setCode] = useState('')
  const [qty, setQty] = useState('1')
  const [waiting, setWaiting] = useState<Entry[]>(() => load(id))
  const [last, setLast] = useState<{ line?: CountLine; error?: ApiError; code?: string } | null>(null)
  const [offline, setOffline] = useState(false)
  const [ask, setAsk] = useState<{ line: CountLine; qty: string; batch: string } | null>(null)
  const [confirm, setConfirm] = useState<'approve' | 'cancel' | null>(null)
  const [zero, setZero] = useState(false)
  const [reason, setReason] = useState('')
  const [picked, setPicked] = useState<number[]>([])
  const box = useRef<HTMLInputElement>(null)
  const queue = useRef(waiting), busy = useRef(false)
  const c = useQuery({ queryKey: ['counts', 'one', id, show, q, page], placeholderData: keepPreviousData, queryFn: () => api<Full>(`/stock/counts/${id}?show=${show}&page=${page}&q=${encodeURIComponent(q.trim())}`) })
  const step = useSave<Count>([['counts'], ['stock-alerts'], ['stock-levels'], ['moves'], ['products']], () => { toast(t('common.saved')); setConfirm(null); setPicked([]); setShow('counted') })
  const d = c.data

  const push = useCallback(async () => {
    if (busy.current || !queue.current.length) return
    busy.current = true
    try {
      while (queue.current.length) {        // scans that arrive while these are being sent go in the next lot
        await flush(queue.current, async (lot) => (await api<{ results: Result[] }>(`/stock/counts/${id}/entries`, { method: 'POST', body: { entries: lot } })).results, (_, done) => {
          const ids = new Set(done.map((x) => x.client_id)), sent = queue.current.filter((e) => ids.has(e.client_id))
          queue.current = queue.current.filter((e) => !ids.has(e.client_id)); store(id, queue.current); setWaiting(queue.current)
          const bad = [...done].reverse().find((x) => !x.ok), end = bad ?? done[done.length - 1]
          setLast(bad ? { error: new ApiError(422, bad.code ?? 'unknown', '', bad.details), code: sent.find((e) => e.client_id === bad.client_id)?.code } : { line: end.line })
        })
      }
      setOffline(false); qc.invalidateQueries({ queryKey: ['counts'] })
    } catch (e) { if (e instanceof ApiError && e.status !== 0 && e.status < 500) { setLast({ error: e }) } setOffline(true) } finally { busy.current = false }
  }, [id, qc])
  useEffect(() => { void push(); const h = window.setInterval(() => void push(), 8000); return () => window.clearInterval(h) }, [push])
  const enter = (e: Omit<Entry, 'client_id'>) => { queue.current = [...queue.current, { client_id: crypto.randomUUID(), ...e }]; store(id, queue.current); setWaiting(queue.current); void push() }
  const scan = () => { const v = code.trim(); if (!v || !(Number(qty) !== 0)) return; enter({ code: v, qty: qty || '1' }); setCode(''); setQty('1'); box.current?.focus() }

  if (!d) return <><button className="btn sm" onClick={onBack}>{t('stk.back')}</button><ErrorText error={c.error} /></>
  const boss = can('inventory.count.approve'), counting = d.status === 'counting', review = d.status === 'review'
  const sees = d.items.results.some((l) => l.expected !== undefined) || d.differences !== null
  const cost = d.items.results.some((l) => l.value !== undefined)
  const views = ['counted', 'left', ...(sees ? ['differences'] : []), 'all']
  return <>
    <div className="row sb" style={{ marginBottom: 12 }}><div className="row"><button className="btn sm" onClick={onBack}><Icon name="undo" />{t('stk.back')}</button><b className="num">{d.number}</b><span className={`pill ${TONE[d.status]}`}>{t(`stk.cs.${d.status}`)}</span>
      <span className="small muted">{d.place || either(branch.name_ar, branch.name_en ?? '', lang)} · {t(`stk.sc.${d.scope}`)} · <bdi>{d.counted} / {d.lines}</bdi>{d.differences !== null && ` · ${t('stk.diffs', { n: d.differences })}`}</span></div>
      <div className="row">{counting && <button className="btn primary" disabled={step.busy || waiting.length > 0 || d.counted === 0} onClick={() => step.save({ path: `/stock/counts/${id}/submit`, body: {} })}>{t('stk.submitCount')}</button>}
        {review && boss && picked.length > 0 && <button className="btn" disabled={step.busy} onClick={() => step.save({ path: `/stock/counts/${id}/recount`, body: { line_ids: picked } })}>{t('stk.recount', { n: picked.length })}</button>}
        {review && boss && <button className="btn primary" onClick={() => { step.reset(); setConfirm('approve') }}>{t('stk.approveCount')}</button>}
        {(counting || review) && boss && <button className="btn ghost danger" onClick={() => { step.reset(); setConfirm('cancel') }}>{t('stk.cancelCount')}</button>}</div></div>
    {counting && <div className="card count"><div className="row" style={{ flexWrap: 'nowrap' }}><div className="scanbox grow" style={{ margin: 0 }}><Icon name="search" /><input ref={box} className="input" autoFocus autoComplete="off" placeholder={t('stk.scanCount')} aria-label={t('stk.scanCount')} value={code}
      onChange={(e) => setCode(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); scan() } }} /></div>
      <input className="input" dir="ltr" inputMode="decimal" style={{ width: 90, minHeight: 52, textAlign: 'center', fontSize: 18 }} aria-label={t('inv2.qty')} value={qty} onFocus={(e) => e.target.select()} onChange={(e) => setQty(e.target.value.replace(/[^\d.-]/g, ''))} onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); scan() } }} /></div>
      <div className="cap muted" style={{ marginTop: 6 }}>{t('stk.countHelp')}</div>
      {waiting.length > 0 && <div className={`notice ${offline ? 'bad' : 'info'}`}>{t(offline ? 'stk.waitingOffline' : 'stk.waiting', { n: waiting.length })}{offline && <button type="button" className="btn sm" onClick={() => void push()}>{t('stk.retry')}</button>}</div>}
      {last?.line && <div className="notice info" role="status"><Icon name="check" /><span className="grow"><b>{nameOf(last.line, lang)}</b>{last.line.batch && ` · ${last.line.batch}`}</span><b style={{ fontSize: 22 }}><bdi>{last.line.counted}</bdi></b></div>}
      {last?.error && <>{last.code && <b className="small"><bdi>{last.code}</bdi></b>}<ErrorText error={last.error} /></>}</div>}
    <ErrorText error={step.error || c.error} />
    <div className="row" style={{ margin: '12px 0' }}><div className="seg">{views.map((v) => <button key={v} className={show === v ? 'on' : ''} onClick={() => { setShow(v); setPage(1) }}>{t(`stk.view.${v}`)}</button>)}</div>
      <input className="input" type="search" style={{ width: 220 }} placeholder={t('stk.pick')} aria-label={t('stk.pick')} value={q} onChange={(e) => { setQ(e.target.value); setPage(1) }} /></div>
    <div className="tw"><table><thead><tr>{review && boss && <th />}<th>{t('inv2.product')}</th><th className="n">{t('stk.counted')}</th>{sees && <><th className="n">{t('stk.expected')}</th><th className="n">{t('stk.difference')}</th></>}{cost && <th className="n">{t('stk.value')}</th>}{counting && <th />}</tr></thead>
      <tbody>{d.items.results.map((l) => { const diff = Number(l.difference ?? 0); return <tr key={l.id}>{review && boss && <td><input type="checkbox" aria-label={`${t('stk.recountOne')} ${nameOf(l, lang)}`} checked={picked.includes(l.id)} onChange={() => setPicked(flip(picked, l.id))} /></td>}
        <td><b>{nameOf(l, lang)}</b> <bdi className="cap muted">{l.sku}</bdi>{l.batch && <span className="pill mute"><bdi>{l.batch}</bdi></span>}{l.round > 1 && <span className="pill warn">{t('stk.round', { n: l.round })}</span>}{l.moved && <span className="cap muted"> · {t('stk.moved')}</span>}</td>
        <td className="n"><b><bdi>{l.counted ?? '—'}</bdi></b></td>{sees && <><td className="n"><bdi>{l.expected ?? '—'}</bdi></td><td className="n" style={{ color: diff < 0 ? 'var(--danger)' : diff > 0 ? 'var(--good-ink)' : undefined }}><bdi>{l.difference == null ? '—' : diff > 0 ? `+${l.difference}` : l.difference}</bdi></td></>}
        {cost && <td className="n money">{l.value ? formatKWD(l.value, lang) : ''}</td>}
        {counting && <td>{!l.track_serial && <button className="btn sm" onClick={() => setAsk({ line: l, qty: '', batch: l.batch })}>{t('stk.typeQty')}</button>}</td>}</tr> })}
        {!d.items.results.length && <tr><td colSpan={7} className="empty">{t('common.empty')}</td></tr>}</tbody></table></div>
    <Pager page={d.items} onPage={setPage} />

    <Dialog open={!!ask} title={ask ? nameOf(ask.line, lang) : ''} onClose={() => setAsk(null)} submitLabel={t('stk.addQty')} busy={!Number(ask?.qty)}
      onSubmit={() => { enter({ product_id: ask!.line.product_id, qty: ask!.qty, ...(ask!.line.batch_id && ask!.batch === ask!.line.batch ? { batch_id: ask!.line.batch_id } : ask!.batch.trim() ? { batch_number: ask!.batch.trim() } : {}) }); setAsk(null) }}>
      {ask && <><p className="small muted">{t('stk.addQtyHelp', { n: ask.line.counted ?? '0' })}</p>
        <label className="field">{t('inv2.qty')}<input className="input" dir="ltr" autoFocus inputMode="decimal" value={ask.qty} onChange={(e) => setAsk({ ...ask, qty: e.target.value.replace(/[^\d.-]/g, '') })} /></label>
        {ask.line.track_batch && <label className="field">{t('stk.batchNo')}<input className="input" dir="ltr" value={ask.batch} onChange={(e) => setAsk({ ...ask, batch: e.target.value })} /></label>}</>}
    </Dialog>
    <Dialog open={!!confirm} title={t(confirm === 'approve' ? 'stk.approveCount' : 'stk.cancelCount')} onClose={() => setConfirm(null)} busy={step.busy} submitLabel={t(confirm === 'approve' ? 'stk.approveCount' : 'stk.cancelCount')}
      onSubmit={() => step.save({ path: `/stock/counts/${id}/${confirm}`, body: confirm === 'approve' ? { uncounted: zero ? 'zero' : 'keep' } : { reason } })}>
      {confirm === 'approve' ? <><p>{t('stk.approveHelp', { n: d.differences ?? 0 })}</p>
        {d.lines > d.counted && <label className="chk"><span>{t('stk.zeroRest', { n: d.lines - d.counted })}<div className="cap muted">{t('stk.zeroHelp')}</div></span><input type="checkbox" className="sw" checked={zero} onChange={(e) => setZero(e.target.checked)} /></label>}</>
        : <label className="field">{t('book.reason')}<input className="input" value={reason} onChange={(e) => setReason(e.target.value)} required /></label>}
      <ErrorText error={step.error} />
    </Dialog>
  </>
}
