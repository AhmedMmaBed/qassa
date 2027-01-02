/** What is where, moving goods inside a branch, and the list of warehouses and shelves. */
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, type Branch } from '../api/client'
import { useAuth } from '../auth'
import { ErrorText } from '../components/ErrorText'
import { useSave } from '../components/hooks'
import { Dialog, Icon, nameOf, useToast } from '../components/ui'
import { useFeatures } from '../features'
import { formatKWD } from '../money'
import type { RProduct } from '../pages/Products'
import { plus } from '../purchasing/buy'
import { batchBody, Pager, PlaceSelect, ProductPick, TrackIn, TrackOut, usable, useWarehouses, type BatchRow, type Page, type Warehouse, scanned, type Scan } from './common'

type Level = { id: number; product_id: number; sku: string; name_ar: string; name_en: string; branch_id: number; warehouse_id: number | null; place: string; kind: string; qty: string; reserved: string
  available: string; track_batch: boolean; track_serial: boolean; value?: string }
type MoveLine = { product: RProduct; qty: string; batches: BatchRow[]; serials: string[] }
type Adj = { level: Level; dir: 'in' | 'out'; qty: string; cause: string; reason: string; batches: BatchRow[]; serials: string[] }
type Loc = { id: number; code: string; name: string; warehouse: number | null; products: { id: number; sku: string; name_ar: string; name_en: string }[] }

export const kindPill = (kind: string) => (kind === 'damaged' ? 'bad' : kind === 'quarantine' || kind === 'transit' ? 'warn' : kind === 'floor' ? 'good' : 'info')

export function Levels({ branch, low }: { branch: Branch; low: number }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { can } = useAuth()
  const { has } = useFeatures(branch.id)
  const toast = useToast()
  const [q, setQ] = useState('')
  const [wh, setWh] = useState('all')
  const [page, setPage] = useState(1)
  const [move, setMove] = useState<{ from: string; to: string; reason: string; lines: MoveLine[] } | null>(null)
  const [adj, setAdj] = useState<Adj | null>(null)
  const [down, setDown] = useState<{ level: Level; back: boolean; unit: string; reason: string } | null>(null)
  const [key, setKey] = useState(() => crypto.randomUUID())
  const houses = useWarehouses(branch.id, has('warehouses'))
  const list = useQuery({ queryKey: ['stock-levels', branch.id, wh, q, page], placeholderData: keepPreviousData,
    queryFn: () => api<Page<Level> & { value?: string }>(`/stock/levels?branch_id=${branch.id}&warehouse_id=${wh}&page=${page}&q=${encodeURIComponent(q.trim())}`) })
  const done = () => { toast(t('common.saved')); setMove(null); setAdj(null); setDown(null); setKey(crypto.randomUUID()) }
  const all: (string | number)[][] = [['stock-levels'], ['stock-alerts'], ['products'], ['moves'], ['batches'], ['serials']]
  const save = useSave<unknown>(all, done)
  const cost = list.data?.value !== undefined
  const setLine = (i: number, v: Partial<MoveLine>) => setMove((m) => m && { ...m, lines: m.lines.map((l, j) => (j === i ? { ...l, ...v } : l)) })
  const pick = (p: RProduct, scan?: Scan) => setMove((m) => {
    if (!m) return m
    const serial = scan?.serial
    const at = m.lines.findIndex((l) => l.product.id === p.id)
    if (at < 0) return { ...m, lines: [...m.lines, { product: p, qty: scanned(scan), batches: [], serials: serial ? [serial] : [] }] }
    return { ...m, lines: m.lines.map((l, j) => (j !== at ? l : serial ? (l.serials.includes(serial) ? l : { ...l, serials: [...l.serials, serial], qty: String(l.serials.length + 1) }) : { ...l, qty: plus(l.qty, scanned(scan)) })) }
  })
  const tracked = adj ? { track_batch: adj.level.track_batch, track_serial: adj.level.track_serial } : {}
  const causes = adj?.dir === 'in' ? ['count'] : ['count', 'damaged', ...(has('expiry') ? ['expired'] : []), 'shrinkage', 'consumed']
  return <>
    <div className="row" style={{ marginBottom: 12 }}>
      <input className="input" type="search" style={{ width: 260 }} placeholder={t('stk.pick')} aria-label={t('stk.pick')} value={q} onChange={(e) => { setQ(e.target.value); setPage(1) }} />
      {has('warehouses') && <select className="input" style={{ width: 'auto' }} aria-label={t('stk.place')} value={wh} onChange={(e) => { setWh(e.target.value); setPage(1) }}><option value="all">{t('stk.allPlaces')}</option><option value="0">{t('stk.floor')}</option>
        {houses.data?.filter((w) => w.is_active).map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}</select>}
      {low > 0 && <span className="pill warn">{t('stk.low', { n: low })}</span>}
      {cost && <span className="pill mute">{t('stk.value')}: {formatKWD(list.data!.value!, lang)}</span>}
      <span className="grow" />
      {has('warehouses') && can('inventory.transfer') && <button className="btn primary" disabled={usable(houses.data).length === 0} title={usable(houses.data).length === 0 ? t('stk.needWarehouse') : undefined}
        onClick={() => { save.reset(); setMove({ from: String(usable(houses.data)[0]?.id ?? ''), to: '', reason: '', lines: [] }) }}><Icon name="refresh" />{t('stk.move')}</button>}</div>
    <ErrorText error={list.error} />
    <div className="tw"><table><thead><tr><th>{t('inv2.product')}</th><th>{t('stk.place')}</th><th className="n">{t('stk.onHand')}</th><th className="n">{t('stk.reserved')}</th><th className="n">{t('stk.available')}</th>{cost && <th className="n">{t('stk.value')}</th>}<th /></tr></thead>
      <tbody>{list.data?.results.map((x) => <tr key={x.id}><td><b>{nameOf(x, lang)}</b> <bdi className="cap muted">{x.sku}</bdi></td><td><span className={`pill ${kindPill(x.kind)}`}>{x.kind === 'transit' ? t('stk.k.transit') : x.place || t('stk.floor')}</span></td>
        <td className="n"><bdi>{x.qty}</bdi></td><td className="n muted"><bdi>{x.reserved === '0' ? '—' : x.reserved}</bdi></td><td className="n"><b><bdi>{x.available}</bdi></b></td>{cost && <td className="n money">{formatKWD(x.value ?? '0', lang)}</td>}
        <td>{can('inventory.adjust') && x.kind !== 'transit' && <button className="btn sm" onClick={() => { save.reset(); setAdj({ level: x, dir: 'out', qty: '', cause: 'damaged', reason: '', batches: [], serials: [] }) }}>{t('inv2.adjust')}</button>} {cost && has('warehouses') && can('inventory.adjust') && x.kind !== 'transit' && Number(x.qty) > 0 && <button className="btn ghost sm" onClick={() => { save.reset(); setDown({ level: x, back: false, unit: '', reason: '' }) }}>{t('stk.writeDown')}</button>}</td></tr>)}
        {!list.data?.results.length && <tr><td colSpan={7} className="empty">{list.isPending ? t('common.loading') : t('common.empty')}</td></tr>}</tbody></table></div>
    <Pager page={list.data} onPage={setPage} />

    <Dialog open={!!move} wide title={t('stk.move')} onClose={() => setMove(null)} busy={save.busy || !move?.lines.length || move.from === move.to} submitLabel={t('stk.moveNow')}
      onSubmit={() => save.save({ path: '/stock/relocate', idempotencyKey: key, body: { branch_id: branch.id, from_warehouse_id: Number(move!.from) || null, to_warehouse_id: Number(move!.to) || null, reason: move!.reason,
        lines: move!.lines.map((l) => ({ product_id: l.product.id, qty: l.qty, batches: l.batches.map((b) => ({ batch_id: b.batch_id, qty: b.qty })), serials: l.serials })) } })}>
      {move && <><p className="small muted">{t('stk.moveHelp')}</p>
        <div className="two"><PlaceSelect label={t('stk.from')} value={move.from} warehouses={houses.data} onChange={(from) => setMove({ ...move, from, lines: move.lines.map((l) => ({ ...l, batches: [], serials: [] })) })} />
          <PlaceSelect label={t('stk.to')} value={move.to} warehouses={houses.data} onChange={(to) => setMove({ ...move, to })} /></div>
        <ProductPick branch={branch.id} onPick={pick} />
        <div className="list">{move.lines.map((l, i) => <div className="li top" key={l.product.id}><div className="grow"><b>{nameOf(l.product, lang)}</b> <bdi className="cap muted">{l.product.sku}</bdi>
          <TrackOut product={l.product} productId={l.product.id} branch={branch.id} warehouse={move.from} qty={l.qty} batches={l.batches} serials={l.serials} onChange={(v) => setLine(i, v)} /></div>
          <input className="input" dir="ltr" inputMode="decimal" style={{ width: 90 }} aria-label={t('inv2.qty')} value={l.qty} onChange={(e) => setLine(i, { qty: e.target.value })} />
          <button type="button" className="btn ghost sm danger" aria-label={t('till.remove')} onClick={() => setMove({ ...move, lines: move.lines.filter((_, j) => j !== i) })}><Icon name="close" /></button></div>)}</div>
        <label className="field">{t('book.reason')}<input className="input" value={move.reason} onChange={(e) => setMove({ ...move, reason: e.target.value })} /></label>
        <ErrorText error={save.error} /></>}
    </Dialog>

    <Dialog open={!!adj} title={adj ? `${t('inv2.adjust')}: ${nameOf(adj.level, lang)}` : ''} onClose={() => setAdj(null)} busy={save.busy}
      onSubmit={() => save.save({ path: '/inventory/adjust', idempotencyKey: key, body: { branch_id: branch.id, warehouse_id: adj!.level.warehouse_id, product_id: adj!.level.product_id, qty_delta: `${adj!.dir === 'out' ? '-' : ''}${adj!.qty}`,
        cause: adj!.cause, reason: adj!.reason, batches: batchBody(tracked, adj!.batches, adj!.qty), serials: adj!.serials } })}>
      {adj && <><div className="small muted">{adj.level.place || t('stk.floor')} · {t('till.inStock', { n: adj.level.qty })}</div>
        <div className="seg">{(['out', 'in'] as const).map((d) => <button type="button" key={d} className={adj.dir === d ? 'on' : ''} onClick={() => setAdj({ ...adj, dir: d, cause: 'count', batches: [], serials: [] })}>{t(`stk.dir.${d}`)}</button>)}</div>
        <div className="two"><label className="field">{t('inv2.qty')}<input className="input" dir="ltr" inputMode="decimal" value={adj.qty} onChange={(e) => setAdj({ ...adj, qty: e.target.value.replace(/[^\d.]/g, '') })} required /></label>
          <label className="field">{t('inv2.cause')}<select className="input" value={adj.cause} onChange={(e) => setAdj({ ...adj, cause: e.target.value })}>{causes.map((c) => <option key={c} value={c}>{t(`inv2.causes.${c}`)}</option>)}</select></label></div>
        {adj.dir === 'out' ? <TrackOut product={tracked} productId={adj.level.product_id} branch={branch.id} warehouse={String(adj.level.warehouse_id ?? '')} qty={adj.qty} batches={adj.batches} serials={adj.serials} onChange={(v) => setAdj({ ...adj, ...v })} />
          : <TrackIn product={tracked} qty={adj.qty} batches={adj.batches} serials={adj.serials} onChange={(v) => setAdj({ ...adj, ...v })} />}
        <label className="field">{t('book.reason')}<input className="input" value={adj.reason} onChange={(e) => setAdj({ ...adj, reason: e.target.value })} required /></label>
        <ErrorText error={save.error} /></>}
    </Dialog>

    <Dialog open={!!down} title={down ? `${t(down.back ? 'stk.writeBack' : 'stk.writeDown')}: ${nameOf(down.level, lang)}` : ''} onClose={() => setDown(null)} busy={save.busy}
      onSubmit={() => save.save({ path: down!.back ? '/inventory/write-back' : '/inventory/write-down', idempotencyKey: key, body: { branch_id: branch.id, warehouse_id: down!.level.warehouse_id, product_id: down!.level.product_id, unit_value: down!.unit, reason: down!.reason } })}>
      {down && <><div className="seg">{[false, true].map((back) => <button type="button" key={String(back)} className={down.back === back ? 'on' : ''} onClick={() => { save.reset(); setDown({ ...down, back }) }}>{t(back ? 'stk.writeBack' : 'stk.writeDown')}</button>)}</div>
        <p className="small muted">{t(down.back ? 'stk.writeBackHelp' : 'stk.writeDownHelp')}</p>
        <div className="small muted">{down.level.place || t('stk.floor')} · {t('till.inStock', { n: down.level.qty })} · {t('stk.value')}: {formatKWD(down.level.value ?? '0', lang)}</div>
        <label className="field">{t('stk.unitValue')} (KWD)<input className="input" dir="ltr" inputMode="decimal" value={down.unit} onChange={(e) => setDown({ ...down, unit: e.target.value.replace(/[^\d.]/g, '') })} required /></label>
        <label className="field">{t('book.reason')}<input className="input" maxLength={200} value={down.reason} onChange={(e) => setDown({ ...down, reason: e.target.value })} required /></label>
        <ErrorText error={save.error} /></>}
    </Dialog>
  </>
}

export function Places({ branch }: { branch: Branch }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { can } = useAuth()
  const toast = useToast()
  const [edit, setEdit] = useState<{ id?: number; name: string; kind: string; is_active: boolean } | null>(null)
  const [loc, setLoc] = useState<{ id?: number; code: string; name: string; products: Loc['products'] } | null>(null)
  const [at, setAt] = useState('')
  const houses = useWarehouses(branch.id)
  const locs = useQuery({ queryKey: ['locations', branch.id, at], queryFn: () => api<Loc[]>(`/stock/locations?branch_id=${branch.id}&warehouse_id=${at || 0}`) })
  const save = useSave<Warehouse>([['warehouses'], ['stock-places']], () => { toast(t('common.saved')); setEdit(null) })
  const saveLoc = useSave<unknown>([['locations']], () => { toast(t('common.saved')); setLoc(null) })
  const boss = can('org.manage'), shelf = can('inventory.adjust')
  return <>
    <div className="card"><div className="row sb"><h2>{t('stk.warehouses')}</h2>{boss && <button className="btn primary sm" onClick={() => { save.reset(); setEdit({ name: '', kind: 'storage', is_active: true }) }}><Icon name="plus" />{t('stk.addWarehouse')}</button>}</div>
      <p className="small muted">{t('stk.warehousesHelp')}</p><ErrorText error={houses.error} />
      <div className="list"><div className="li"><span className="grow"><b>{t('stk.floor')}</b><span className="cap muted"> · {t('stk.floorHelp')}</span></span></div>
        {houses.data?.filter((w) => w.kind !== 'transit').map((w) => <div className="li" key={w.id}><span className="grow"><b>{w.name}</b> <span className={`pill ${kindPill(w.kind)}`}>{t(`stk.k.${w.kind}`)}</span>{w.receives && <> <span className="pill good">{t('stk.receives')}</span></>}{!w.is_active && <> <span className="pill mute">{t('common.inactive')}</span></>}</span>
          {boss && <button className="btn sm" onClick={() => { save.reset(); setEdit({ id: w.id, name: w.name, kind: w.kind, is_active: w.is_active }) }}>{t('common.edit')}</button>}</div>)}</div></div>
    <div className="card" style={{ marginTop: 14 }}><div className="row sb"><h2>{t('stk.shelves')}</h2>{shelf && <button className="btn primary sm" onClick={() => { saveLoc.reset(); setLoc({ code: '', name: '', products: [] }) }}><Icon name="plus" />{t('stk.addShelf')}</button>}</div>
      <p className="small muted">{t('stk.shelvesHelp')}</p>
      <div style={{ maxWidth: 260 }}><PlaceSelect label={t('stk.place')} value={at} onChange={setAt} warehouses={houses.data} /></div><ErrorText error={locs.error} />
      <div className="list">{locs.data?.map((l) => <div className="li" key={l.id}><span className="grow"><b><bdi>{l.code}</bdi></b>{l.name && ` · ${l.name}`}<span className="cap muted" style={{ display: 'block' }}>{l.products.slice(0, 6).map((p) => nameOf(p, lang)).join('، ')}{l.products.length > 6 && ` +${l.products.length - 6}`}</span></span>
        {shelf && <button className="btn sm" onClick={() => { saveLoc.reset(); setLoc({ id: l.id, code: l.code, name: l.name, products: l.products }) }}>{t('common.edit')}</button>}</div>)}
        {locs.data?.length === 0 && <div className="empty">{t('common.empty')}</div>}</div></div>

    <Dialog open={!!edit} title={edit?.id ? t('common.edit') : t('stk.addWarehouse')} onClose={() => setEdit(null)} busy={save.busy}
      onSubmit={() => { const { id, ...b } = edit!; save.save({ path: id ? `/stock/warehouses/${id}` : '/stock/warehouses', method: id ? 'PATCH' : 'POST', body: id ? b : { ...b, branch_id: branch.id } }) }}>
      {edit && <><label className="field">{t('stk.name')}<input className="input" maxLength={80} value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} required /></label>
        <label className="field">{t('inv2.kind')}<select className="input" value={edit.kind} onChange={(e) => setEdit({ ...edit, kind: e.target.value })}>{['storage', 'central', 'damaged', 'quarantine'].map((k) => <option key={k} value={k}>{t(`stk.k.${k}`)}</option>)}</select>
          <span className="cap muted">{t(`stk.kh.${edit.kind}`)}</span></label>
        {edit.id && <label className="chk">{t('common.active')}<input type="checkbox" className="sw" checked={edit.is_active} onChange={(e) => setEdit({ ...edit, is_active: e.target.checked })} /></label>}
        <ErrorText error={save.error} /></>}
    </Dialog>
    <Dialog open={!!loc} title={loc?.id ? t('common.edit') : t('stk.addShelf')} onClose={() => setLoc(null)} busy={saveLoc.busy}
      onSubmit={() => { const b = { code: loc!.code, name: loc!.name, product_ids: loc!.products.map((p) => p.id) }; saveLoc.save({ path: loc!.id ? `/stock/locations/${loc!.id}` : '/stock/locations', method: loc!.id ? 'PATCH' : 'POST', body: loc!.id ? b : { ...b, branch_id: branch.id, warehouse_id: Number(at) || null } }) }}>
      {loc && <><div className="two"><label className="field">{t('stk.code')}<input className="input" dir="ltr" maxLength={30} placeholder="A-01" value={loc.code} onChange={(e) => setLoc({ ...loc, code: e.target.value })} required /></label>
        <label className="field">{t('stk.name')}<input className="input" maxLength={80} value={loc.name} onChange={(e) => setLoc({ ...loc, name: e.target.value })} /></label></div>
        <ProductPick branch={branch.id} label={t('stk.shelfProduct')} onPick={(p) => setLoc((l) => l && (l.products.some((x) => x.id === p.id) ? l : { ...l, products: [...l.products, p] }))} />
        <div className="row chips">{loc.products.map((p) => <button type="button" key={p.id} className="pill info" onClick={() => setLoc({ ...loc, products: loc.products.filter((x) => x.id !== p.id) })}>{nameOf(p, lang)} ×</button>)}</div>
        <ErrorText error={saveLoc.error} />
        {loc.id && <button type="button" className="btn sm danger" onClick={() => saveLoc.save({ path: `/stock/locations/${loc.id}`, method: 'DELETE' })}><Icon name="trash" />{t('stk.deleteShelf')}</button>}</>}
    </Dialog>
  </>
}
