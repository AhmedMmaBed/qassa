/** Shared by the stock screens: finding a product, and typing which batches or pieces a movement is about. */
import { useQuery } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, ApiError } from '../api/client'
import { ErrorText } from '../components/ErrorText'
import { Icon, nameOf } from '../components/ui'
import type { RProduct } from '../pages/Products'

export type Page<T> = { count: number; page: number; page_size: number; results: T[] }
export type Warehouse = { id: number; branch: number; branch_name: string; branch_name_en: string; name: string; kind: string; is_active: boolean; receives: boolean }
export type Tracked = { track_batch?: boolean; track_serial?: boolean; track_expiry?: boolean }
/** What a scan said besides the product: the packing on the code (a carton), the weight on a scale label, a piece's own number. */
export type Scan = { unit?: RProduct['units'][number]; qty?: string; serial?: string }
/** How many base units one scan or one click stands for. */
export const scanned = (s?: Scan) => s?.unit?.factor ?? s?.qty ?? '1'
export type BatchRow = { batch_id?: number; number: string; expires_on: string; qty: string }
export type Batch = { id: number; product_id: number; sku: string; name_ar: string; name_en: string; number: string; supplier_ref: string; supplier: string; made_on: string | null; expires_on: string | null
  days_left: number | null; status: 'active' | 'blocked' | 'recalled'; status_reason: string; qty: string }
export type Serial = { id: number; serial: string; serial2: string; product_id: number; sku: string; name_ar: string; name_en: string; status: 'in_stock' | 'sold' | 'out'; branch: string; branch_en: string
  place: string; sold_on: string | null; warranty_until: string | null; in_warranty: boolean; bought_back: boolean }

export const when = (iso: string, lang: string) => new Date(iso).toLocaleString(lang === 'ar' ? 'ar-KW' : 'en-GB', { dateStyle: 'short', timeStyle: 'short', timeZone: 'Asia/Kuwait' })
export const either = (ar: string, en: string, lang: string) => (lang === 'en' && en) || ar
export const useWarehouses = (branch?: number, on = true) => useQuery({ queryKey: ['warehouses', branch ?? 0], enabled: on, queryFn: () => api<Warehouse[]>(`/stock/warehouses${branch ? `?branch_id=${branch}` : ''}`) })
/** Warehouses goods can be put in or taken from by hand. */
export const usable = (w: Warehouse[] | undefined) => (w ?? []).filter((x) => x.is_active && x.kind !== 'transit')

export function PlaceSelect({ value, onChange, warehouses, label }: { value: string; onChange: (v: string) => void; warehouses: Warehouse[] | undefined; label: string }) {
  const { t } = useTranslation()
  return <label className="field">{label}<select className="input" value={value} onChange={(e) => onChange(e.target.value)}><option value="">{t('stk.floor')}</option>
    {usable(warehouses).map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}</select></label>
}

export function Pager({ page, onPage }: { page: Page<unknown> | undefined; onPage: (n: number) => void }) {
  const { t } = useTranslation()
  if (!page || page.count <= page.page_size) return null
  const last = Math.ceil(page.count / page.page_size)
  return <div className="row sb" style={{ marginTop: 10 }}><button type="button" className="btn sm" disabled={page.page <= 1} onClick={() => onPage(page.page - 1)}>{t('ret.prev')}</button>
    <span className="small muted"><bdi>{page.page} / {last}</bdi></span><button type="button" className="btn sm" disabled={page.page >= last} onClick={() => onPage(page.page + 1)}>{t('ret.next')}</button></div>
}

/** Type a name or scan a code; Enter takes the exact match. onUnknown: what to do when nothing has this code or name, instead of saying so. */
export function ProductPick({ branch, onPick, onUnknown, label }: { branch: number; onPick: (p: RProduct, scan?: Scan) => void; onUnknown?: (term: string) => void; label?: string }) {
  const { t, i18n } = useTranslation()
  const [q, setQ] = useState('')
  const [err, setErr] = useState<unknown>(null)
  const box = useRef<HTMLInputElement>(null)
  const term = q.trim()
  const found = useQuery({ queryKey: ['stock-pick', branch, term], enabled: term.length > 1, queryFn: () => api<{ results: RProduct[] }>(`/retail/products?page_size=8&branch_id=${branch}&q=${encodeURIComponent(term)}`) })
  const rows = (found.data?.results ?? []).filter((p) => p.stocked && p.type !== 'variable')
  const take = (p: RProduct, scan?: Scan) => { onPick(p, scan); setQ(''); setErr(null); box.current?.focus() }
  const enter = async () => {
    if (!term) return
    try {
      const r = await api<{ product: RProduct; serial: string | null; unit_id: number | null; qty: string | null }>(`/retail/scan?branch_id=${branch}&code=${encodeURIComponent(term)}`)
      const unit = r.product.units.find((u) => u.id === r.unit_id)
      if (r.unit_id && !unit) { setErr(new ApiError(422, 'unit_unknown')); return }      // a packing that was switched off must not pass for one piece
      take(r.product, { unit, qty: r.qty ?? undefined, serial: r.serial ?? undefined })
    }
    catch (e) {
      if (!(e instanceof ApiError && ['barcode_unknown', 'feature_disabled'].includes(e.code))) { setErr(e); return }
      const s = await api<{ results: RProduct[] }>(`/retail/products?page_size=2&branch_id=${branch}&q=${encodeURIComponent(term)}`).catch((x) => { setErr(x); return null })
      if (!s) return
      if (s.results.length === 1) take(s.results[0]); else if (!s.results.length) { if (onUnknown) { onUnknown(term); setQ('') } else setErr(e) }
    }
  }
  return <div><div className="scanbox"><Icon name="search" /><input ref={box} className="input" type="search" autoComplete="off" placeholder={label ?? t('stk.pick')} aria-label={label ?? t('stk.pick')} value={q}
    onChange={(e) => { setQ(e.target.value); setErr(null) }} onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); void enter() } }} /></div>
    <ErrorText error={err} />
    {term.length > 1 && rows.length > 0 && <div className="list">{rows.map((p) => <button type="button" key={p.id} className="li btn ghost" style={{ textAlign: 'start' }} onClick={() => take(p)}>
      <span className="grow"><b>{nameOf(p, i18n.language)}</b> <bdi className="cap muted">{p.sku}</bdi></span><bdi className="small muted">{p.stock}</bdi></button>)}</div>}
  </div>
}

/** One serial number per scan. `known`: numbers to pick from by hand. */
export function SerialInput({ value, onChange, need, known, autoFocus }: { value: string[]; onChange: (v: string[]) => void; need?: number; known?: string[]; autoFocus?: boolean }) {
  const box = useRef<HTMLInputElement>(null)
  useEffect(() => { if (!autoFocus) return; const id = setTimeout(() => box.current?.focus(), 0); return () => clearTimeout(id) }, [autoFocus])   // after the dialog has opened, which focuses its close button
  const { t } = useTranslation()
  const [text, setText] = useState('')
  const add = (raw: string) => {
    const fresh = [...new Set(raw.split(/[\s,;]+/).map((x) => x.toUpperCase()).filter(Boolean))].filter((x) => !value.includes(x))
    if (fresh.length) onChange([...value, ...fresh])
    setText('')
  }
  const left = (known ?? []).filter((x) => !value.includes(x))
  return <div><div className="row sb"><span className="small muted">{t('stk.serials')}</span>{need !== undefined && <span className={`pill ${value.length === need ? 'good' : 'warn'}`}><bdi>{value.length} / {need}</bdi></span>}</div>
    <input className="input" dir="ltr" ref={box} placeholder={t('stk.scanSerial')} aria-label={t('stk.scanSerial')} value={text} onChange={(e) => setText(e.target.value)} onBlur={() => text.trim() && add(text)}
      onPaste={(e) => { const v = e.clipboardData.getData('text'); if (/[\s,;]/.test(v.trim())) { e.preventDefault(); add(v) } }}
      onKeyDown={(e) => { if (e.key === 'Enter' && text.trim()) { e.preventDefault(); add(text) } }} />
    {value.length > 0 && <div className="row chips">{value.map((s) => <button type="button" key={s} className="pill info" title={t('till.remove')} onClick={() => onChange(value.filter((x) => x !== s))}><bdi>{s}</bdi> ×</button>)}</div>}
    {left.length > 0 && <details><summary className="small muted">{t('stk.pickSerial', { n: left.length })}</summary><div className="row chips">{left.slice(0, 200).map((s) => <button type="button" key={s} className="pill mute" onClick={() => onChange([...value, s])}><bdi>{s}</bdi></button>)}</div></details>}
  </div>
}

/** Goods coming in: which batch, until when, and the number on every piece. */
export function TrackIn({ product, qty, batches, serials, onChange }: { product: Tracked; qty: string; batches: BatchRow[]; serials: string[]; onChange: (v: { batches?: BatchRow[]; serials?: string[] }) => void }) {
  const { t } = useTranslation()
  const rows = batches.length ? batches : [{ number: '', expires_on: '', qty }]
  const set = (i: number, v: Partial<BatchRow>) => onChange({ batches: rows.map((r, j) => (j === i ? { ...r, ...v } : r)) })
  return <>{product.track_batch && <div className="trk">{rows.map((r, i) => <div className="row" key={i}>
    <input className="input" dir="ltr" style={{ width: 130 }} placeholder={t('stk.batchNo')} aria-label={t('stk.batchNo')} value={r.number} onChange={(e) => set(i, { number: e.target.value })} required />
    <input className="input" type="date" style={{ width: 150 }} aria-label={t('stk.expiry')} title={t('stk.expiry')} value={r.expires_on} onChange={(e) => set(i, { expires_on: e.target.value })} required={product.track_expiry} />
    {(rows.length > 1 || batches.length > 1) && <input className="input" dir="ltr" inputMode="decimal" style={{ width: 80 }} aria-label={t('inv2.qty')} value={r.qty} onChange={(e) => set(i, { qty: e.target.value })} />}
    {i === rows.length - 1 ? <button type="button" className="btn ghost sm" title={t('stk.moreBatches')} aria-label={t('stk.moreBatches')} onClick={() => onChange({ batches: [...rows, { number: '', expires_on: '', qty: '' }] })}><Icon name="plus" /></button>
      : <button type="button" className="btn ghost sm" aria-label={t('till.remove')} onClick={() => onChange({ batches: rows.filter((_, j) => j !== i) })}><Icon name="close" /></button>}</div>)}</div>}
    {product.track_serial && <SerialInput value={serials} need={Number(qty) || 0} onChange={(v) => onChange({ serials: v })} />}</>
}

/** Goods going out: batches are chosen by the nearest expiry unless named here; pieces must be named. */
export function TrackOut({ product, productId, branch, warehouse, qty, batches, serials, must, hint, onChange }: { product: Tracked; productId: number; branch: number; warehouse: string; qty: string
  batches: BatchRow[]; serials: string[]; must?: boolean; hint?: string; onChange: (v: { batches?: BatchRow[]; serials?: string[] }) => void }) {
  const { t, i18n } = useTranslation()
  const place = `branch_id=${branch}&warehouse_id=${warehouse || 0}&product_id=${productId}`
  const lots = useQuery({ queryKey: ['batches', 'pick', place], enabled: !!product.track_batch, queryFn: () => api<Page<Batch>>(`/stock/batches?${place}&page_size=200`) })
  const pieces = useQuery({ queryKey: ['serials', 'pick', place], enabled: !!product.track_serial, queryFn: () => api<Page<Serial>>(`/stock/serials?${place}&status=in_stock&page_size=200`) })
  const of = (b: Batch) => batches.find((x) => x.batch_id === b.id)?.qty ?? ''
  const set = (b: Batch, v: string) => onChange({ batches: [...batches.filter((x) => x.batch_id !== b.id), ...(Number(v) > 0 ? [{ batch_id: b.id, number: b.number, expires_on: b.expires_on ?? '', qty: v }] : [])] })
  return <>{product.track_batch && <div className="trk"><div className="small muted">{must ? t('stk.whichBatch') : hint ?? t('stk.autoBatch')}</div>
    {lots.data?.results.map((b) => <div className="row" key={b.id}><span className="grow small"><b><bdi>{b.number}</bdi></b> · {b.expires_on ? <bdi>{b.expires_on}</bdi> : '—'} · {t('till.inStock', { n: b.qty })}{b.days_left !== null && b.days_left < 0 && <> <span className="pill bad">{t('stk.expired')}</span></>}</span>
      <input className="input" dir="ltr" inputMode="decimal" style={{ width: 80 }} placeholder="0" aria-label={`${nameOf(b, i18n.language)} ${b.number}`} value={of(b)} onChange={(e) => set(b, e.target.value)} /></div>)}</div>}
    {product.track_serial && <SerialInput value={serials} need={Number(qty) || 0} known={pieces.data?.results.map((s) => s.serial)} onChange={(v) => onChange({ serials: v })} />}</>
}

export const batchBody = (product: Tracked, rows: BatchRow[], qty: string) => !product.track_batch ? [] : rows.map((r) => ({ ...(r.batch_id ? { batch_id: r.batch_id } : { number: r.number.trim(), expires_on: r.expires_on || null }),
  qty: rows.length === 1 && !r.batch_id ? qty : r.qty })).filter((r) => Number(r.qty) > 0)
