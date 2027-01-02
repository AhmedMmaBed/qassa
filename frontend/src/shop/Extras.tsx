import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import { ErrorText } from '../components/ErrorText'
import { useSave } from '../components/hooks'
import { Dialog, Icon, nameOf, useToast } from '../components/ui'
import { dayName, flip, WEEK } from '../components/week'
import { CustomerBox } from '../till/dialogs'
import type { Customer } from '../api/client'

const GAP = { display: 'grid', gap: 14 }
const LINE = { borderTop: '1px solid var(--line)', paddingTop: 10, flexWrap: 'wrap', gap: 10 } as const
const KEY = [['shop']]

export type Chart = { id: number; name_ar: string; name_en: string; rows: string }
type Slot = { id: number; days: number[]; start: string; end: string; most: number | null; is_active: boolean }
type Key = { id: number; customer: number; name: string; phone: string }
type About = { specs_ar: string; specs_en: string; size_chart: number | null; min_qty: string | null; on_request: boolean; installs: boolean; options: string[] }

export const useCharts = () => useQuery({ queryKey: ['shop', 'charts'], queryFn: () => api<Chart[]>('/shop/charts') })

/** A list of rows that are added, changed and deleted in a dialog. */
function Rows<T extends { id: number }>({ title, help, none, path, rows, error, fresh, owner, show, fields, body = (x) => x }: {
  title: string; help: string; none: string; path: string; rows?: T[]; error: unknown; fresh: Omit<T, 'id'>; owner: boolean
  show: (x: T) => React.ReactNode; fields: (x: Omit<T, 'id'>, set: (v: Partial<T>) => void) => React.ReactNode; body?: (x: Omit<T, 'id'>) => object
}) {
  const { t } = useTranslation()
  const [edit, setEdit] = useState<Omit<T, 'id'> & { id?: number } | null>(null)
  const save = useSave<T>(KEY, () => setEdit(null))
  const drop = useSave(KEY, () => setEdit(null))
  const open = (x: typeof edit) => { save.reset(); drop.reset(); setEdit(x) }
  return <div className="card" style={GAP}>
    <div className="row sb"><b>{title}</b>{owner && <button className="btn sm" onClick={() => open(fresh)}><Icon name="plus" />{t('shop.add')}</button>}</div>
    <p className="small muted" style={{ margin: 0 }}>{help}</p>
    <ErrorText error={error} />
    {rows?.map((x) => <div className="row sb" key={x.id} style={LINE}><span>{show(x)}</span>{owner && <button className="btn sm ghost" onClick={() => open(x)}>{t('common.edit')}</button>}</div>)}
    {rows?.length === 0 && <div className="empty">{none}</div>}
    {edit && <Dialog open title={title} submitLabel={t('common.save')} busy={save.busy} onClose={() => setEdit(null)} onSubmit={() => save.save({ path: edit.id ? `${path}/${edit.id}` : path, method: edit.id ? 'PATCH' : 'POST', body: body(edit) })}>
      {fields(edit, (v) => setEdit({ ...edit, ...v }))}
      <ErrorText error={save.error ?? drop.error} />
      {edit.id && <button type="button" className="btn sm ghost" disabled={drop.busy} onClick={() => drop.save({ path: `${path}/${edit.id}`, method: 'DELETE' })}>{t('common.delete')}</button>}
    </Dialog>}
  </div>
}

export function Slots({ owner }: { owner: boolean }) {
  const { t, i18n } = useTranslation()
  const q = useQuery({ queryKey: ['shop', 'slots'], queryFn: () => api<Slot[]>('/orders/slots') })
  return <Rows<Slot> title={t('shop.slots')} help={t('shop.slotsHelp')} none={t('shop.noSlots')} path="/orders/slots" rows={q.data} error={q.error} owner={owner} fresh={{ days: [...WEEK], start: '10:00', end: '13:00', most: null, is_active: true }}
    show={(x) => <><b><bdi>{x.start.slice(0, 5)} – {x.end.slice(0, 5)}</bdi></b> {!x.is_active && <span className="pill mute">{t('shop.zoneOff')}</span>}<br /><span className="small muted">{WEEK.filter((d) => x.days.includes(d)).map((d) => dayName(d, i18n.language)).join('، ')}{x.most && ` · ${t('shop.slotMost')} ${x.most}`}</span></>}
    fields={(x, set) => <>
      <div className="row" style={{ flexWrap: 'wrap', gap: 6 }}>{WEEK.map((d) => <button type="button" key={d} aria-pressed={x.days.includes(d)} className={`btn sm ${x.days.includes(d) ? 'primary' : ''}`} onClick={() => set({ days: flip(x.days, d) })}>{dayName(d, i18n.language)}</button>)}</div>
      <div className="two">{(['start', 'end'] as const).map((k) => <label className="field" key={k}>{t(`shop.slot_${k}`)}<input className="input" type="time" required value={x[k].slice(0, 5)} onChange={(e) => set({ [k]: e.target.value })} /></label>)}
        <label className="field">{t('shop.slotMost')}<input className="input" type="number" min={1} max={1000} value={x.most ?? ''} onChange={(e) => set({ most: Number(e.target.value) || null })} /><span className="small muted">{t('shop.slotMostHelp')}</span></label></div>
      <label className="chk"><span>{t('shop.slotOn')}</span><input type="checkbox" className="sw" checked={x.is_active} onChange={(e) => set({ is_active: e.target.checked })} /></label></>} />
}

export function Charts({ owner }: { owner: boolean }) {
  const { t, i18n } = useTranslation()
  const q = useCharts()
  return <Rows<Chart> title={t('shop.charts')} help={t('shop.chartsHelp')} none={t('shop.noCharts')} path="/shop/charts" rows={q.data} error={q.error} owner={owner} fresh={{ name_ar: '', name_en: '', rows: '' }}
    show={(x) => <b>{nameOf(x, i18n.language)}</b>}
    fields={(x, set) => <><div className="two">{(['name_ar', 'name_en'] as const).map((k) => <label className="field" key={k}>{t(`shop.c.${k}`)}<input className="input" dir={k === 'name_ar' ? 'rtl' : 'ltr'} maxLength={80} required={k === 'name_ar'} value={x[k]} onChange={(e) => set({ [k]: e.target.value })} /></label>)}</div>
      <label className="field">{t('shop.c.rows')}<textarea className="input" dir="auto" rows={7} maxLength={3000} required placeholder={t('shop.c.example')} value={x.rows} onChange={(e) => set({ rows: e.target.value })} /><span className="small muted">{t('shop.c.help')}</span></label></>} />
}

/** Links that show a customer their own prices. Each is shown once. */
export function TradeCustomers() {
  const { t } = useTranslation()
  const toast = useToast()
  const q = useQuery({ queryKey: ['shop', 'trade'], queryFn: () => api<Key[]>('/orders/trade') })
  const [who, setWho] = useState<Customer | null>(null)
  const [url, setUrl] = useState('')
  const make = useSave<{ url: string }>(KEY, (r) => { setUrl(r.url); setWho(null) })
  const drop = useSave(KEY)
  const copy = () => navigator.clipboard?.writeText(url).then(() => toast(t('usr.copied')))
  return <div className="card" style={GAP}>
    <b>{t('shop.trade')}</b>
    <p className="small muted" style={{ margin: 0 }}>{t('shop.tradeHelp')}</p>
    <CustomerBox customer={who} onChange={(c) => { make.reset(); setUrl(''); setWho(c) }} inputId="trade-customer" />
    {who && <button className="btn primary" style={{ justifySelf: 'start' }} disabled={make.busy} onClick={() => make.save({ path: '/orders/trade', body: { customer: who.id } })}>{t('shop.tradeMake')}</button>}
    {url && <div className="notice" style={{ flexWrap: 'wrap' }}><Icon name="link" /><span style={{ overflowWrap: 'anywhere' }}><bdi>{url}</bdi><br />{t('shop.tradeOnce')}</span><button className="btn sm" onClick={copy}><Icon name="copy" />{t('shop.copy')}</button></div>}
    <ErrorText error={q.error ?? make.error ?? drop.error} />
    {q.data?.map((k) => <div className="row sb" key={k.id} style={LINE}><span><b>{k.name}</b> <bdi className="small muted">{k.phone}</bdi></span><button className="btn sm ghost" disabled={drop.busy} onClick={() => drop.save({ path: `/orders/trade/${k.id}`, method: 'DELETE' })}>{t('shop.tradeEnd')}</button></div>)}
  </div>
}

/** What the shop says about a product beyond its name, price and pictures. */
export function AboutProduct({ row, onClose }: { row: { id: number; name_ar: string; name_en: string }; onClose: () => void }) {
  const { i18n } = useTranslation()
  const q = useQuery({ queryKey: ['shop', 'about', row.id], queryFn: () => api<About>(`/shop/products/${row.id}/details`), refetchOnWindowFocus: false, gcTime: 0 })
  return q.data ? <AboutForm id={row.id} title={nameOf(row, i18n.language)} was={q.data} onClose={onClose} /> : <Dialog open title={nameOf(row, i18n.language)} onClose={onClose}><ErrorText error={q.error} /></Dialog>
}

function AboutForm({ id, title, was, onClose }: { id: number; title: string; was: About; onClose: () => void }) {
  const { t, i18n } = useTranslation()
  const toast = useToast()
  const charts = useCharts()
  const [{ options: _, ...d }, setD] = useState(was)
  const set = (v: Partial<About>) => setD((o) => ({ ...o, ...v }))
  const save = useSave(KEY, () => { toast(t('common.saved')); onClose() })
  return <Dialog open wide title={title} submitLabel={t('common.save')} busy={save.busy} onClose={onClose} onSubmit={() => save.save({ path: `/shop/products/${id}/details`, method: 'PATCH', body: { ...d, min_qty: d.min_qty || null } })}>
    <div className="two">{(['specs_ar', 'specs_en'] as const).map((k) => <label className="field" key={k}>{t(`shop.a.${k}`)}<textarea className="input" dir={k === 'specs_ar' ? 'rtl' : 'ltr'} rows={6} maxLength={3000} placeholder={t(`shop.a.${k}_example`)} value={d[k]} onChange={(e) => set({ [k]: e.target.value })} /></label>)}</div>
    <p className="small muted" style={{ margin: 0 }}>{t('shop.a.specsHelp')}</p>
    <div className="two"><label className="field">{t('shop.a.size_chart')}<select className="input" value={d.size_chart ?? ''} onChange={(e) => set({ size_chart: Number(e.target.value) || null })}><option value="">—</option>{charts.data?.map((c) => <option key={c.id} value={c.id}>{nameOf(c, i18n.language)}</option>)}</select></label>
      <label className="field">{t('shop.a.min_qty')}<input className="input" dir="ltr" inputMode="decimal" value={d.min_qty ?? ''} onChange={(e) => set({ min_qty: e.target.value })} /></label></div>
    {(['on_request', 'installs'] as const).map((k) => <label className="chk" key={k}><span>{t(`shop.a.${k}`)}<br /><span className="small muted">{t(`shop.a.${k}_help`)}</span></span><input type="checkbox" className="sw" checked={d[k]} onChange={(e) => set({ [k]: e.target.checked })} /></label>)}
    <ErrorText error={save.error} />
  </Dialog>
}
