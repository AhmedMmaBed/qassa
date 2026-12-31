import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, upload } from '../api/client'
import { useAuth } from '../auth'
import { useBranch } from '../branch'
import { ErrorText } from '../components/ErrorText'
import { useSave } from '../components/hooks'
import { Pager } from '../components/Pager'
import { Dialog, Head, Icon, nameOf, useToast } from '../components/ui'

const TEXT = ['name_ar', 'name_en', 'licence_number', 'phone', 'whatsapp', 'email', 'address'] as const
const LONG = ['about_ar', 'about_en', 'returns_ar', 'returns_en'] as const
const MOST: Record<string, number> = { name_ar: 80, name_en: 80, licence_number: 40, phone: 20, whatsapp: 20, email: 254, address: 300, about_ar: 1000, about_en: 1000, returns_ar: 3000, returns_en: 3000 }
type Details = Record<(typeof TEXT)[number] | (typeof LONG)[number], string> & { branch: number | null; keep_back: number; colour: string }
type Selling = { sells: boolean; pickup: boolean; delivers: boolean; cod_max: string | null; hold_hours: number }
type Shop = Details & Selling & { is_open: boolean; logo_url: string; address_url: string; missing: string[]; blocked: string; listed: number }
type Row = { id: number; name_ar: string; name_en: string; category_name: string; image_url: string; sale_price: string | null; listed: boolean; featured: boolean; photos: number }
type Photo = { id: number; image_url: string }
const GAP = { display: 'grid', gap: 14 }
const KEY = [['shop']]

/** Pick a picture and send it. */
function PictureButton({ path, onDone }: { path: string; onDone: () => void }) {
  const { t } = useTranslation()
  const [s, setS] = useState<{ busy: boolean; error: unknown }>({ busy: false, error: null })
  const send = async (f?: File) => {
    if (!f) return
    setS({ busy: true, error: null })
    try { const body = new FormData(); body.append('file', f); await upload(path, body); setS({ busy: false, error: null }); onDone() } catch (error) { setS({ busy: false, error }) }
  }
  return <div><label className="btn sm"><Icon name="plus" />{t(s.busy ? 'common.loading' : 'shop.upload')}<input type="file" accept="image/jpeg,image/png,image/webp" hidden disabled={s.busy} onChange={(e) => { send(e.target.files?.[0]); e.target.value = '' }} /></label><ErrorText error={s.error} /></div>
}

function DetailsForm({ shop, owner }: { shop: Shop; owner: boolean }) {
  const { t, i18n } = useTranslation()
  const toast = useToast()
  const qc = useQueryClient()
  const { branches: every } = useBranch()
  const [d, setD] = useState<Details>(() => Object.fromEntries([...TEXT, ...LONG, 'branch', 'keep_back', 'colour'].map((k) => [k, shop[k as keyof Details]])) as Details)
  const set = (x: Partial<Details>) => setD((o) => ({ ...o, ...x }))
  const save = useSave<Shop>(KEY, () => toast(t('common.saved')))
  const drop = useSave(KEY)
  const label = (k: string) => <>{t(`shop.f.${k}`)}{shop.missing.includes(k === 'branch' ? 'branch_id' : k) && ' *'}</>
  const branches = every.filter((b) => b.business_type === 'retail' || b.id === shop.branch)
  return <div className="card" style={GAP}>
    <fieldset disabled={!owner} style={{ ...GAP, border: 0, padding: 0, margin: 0, minWidth: 0 }}>
      <div className="two">
        {TEXT.map((k) => <label className="field" key={k}>{label(k)}<input className="input" dir="auto" type={k === 'email' ? 'email' : ['phone', 'whatsapp'].includes(k) ? 'tel' : 'text'} maxLength={MOST[k]} value={d[k]} onChange={(e) => set({ [k]: e.target.value })} />{k === 'whatsapp' && <span className="small muted">{t('shop.h.whatsapp')}</span>}</label>)}
        <label className="field">{label('branch')}<select className="input" value={d.branch ?? ''} onChange={(e) => set({ branch: Number(e.target.value) || null })}><option value="">—</option>{branches.map((b) => <option key={b.id} value={b.id}>{nameOf(b, i18n.language)}</option>)}</select><span className="small muted">{t('shop.h.branch')}</span></label>
        <label className="field">{label('keep_back')}<input className="input" type="number" min={0} max={100} value={d.keep_back} onChange={(e) => set({ keep_back: Math.max(0, Math.min(100, Math.trunc(Number(e.target.value)) || 0)) })} /><span className="small muted">{t('shop.h.keep_back')}</span></label>
        <label className="field">{label('colour')}<input className="input" type="color" style={{ height: 44, padding: 4 }} value={d.colour} onChange={(e) => set({ colour: e.target.value })} /></label>
      </div>
      <div className="two">{LONG.map((k) => <label className="field" key={k}>{label(k)}<textarea className="input" dir="auto" rows={k.startsWith('returns') ? 6 : 3} maxLength={MOST[k]} value={d[k]} onChange={(e) => set({ [k]: e.target.value })} />{k === 'returns_ar' && <span className="small muted">{t('shop.h.returns_ar')}</span>}</label>)}</div>
    </fieldset>
    <ErrorText error={save.error} />
    {owner && <button className="btn primary" style={{ justifySelf: 'start' }} disabled={save.busy} onClick={() => save.save({ path: '/shop', method: 'PATCH', body: d })}>{t('common.save')}</button>}
    <div className="row" style={{ gap: 12 }}><b>{t('shop.logo')}</b>{shop.logo_url && <img src={shop.logo_url} alt="" style={{ width: 64, height: 64, objectFit: 'contain' }} />}
      {owner && <PictureButton path="/shop/logo" onDone={() => qc.invalidateQueries({ queryKey: ['shop'] })} />}
      {owner && shop.logo_url && <button className="btn sm ghost" disabled={drop.busy} onClick={() => drop.save({ path: '/shop/logo', method: 'DELETE' })}>{t('common.delete')}</button>}</div>
    <ErrorText error={drop.error} />
  </div>
}

function Photos({ row, onClose }: { row: Row; onClose: () => void }) {
  const { t, i18n } = useTranslation()
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['shop', 'photos', row.id], queryFn: () => api<Photo[]>(`/shop/products/${row.id}/photos`) })
  const drop = useSave(KEY)
  return <Dialog open title={nameOf(row, i18n.language)} onClose={onClose}>
    <p className="small muted">{t('shop.photosHelp')}</p>
    <ErrorText error={q.error ?? drop.error} />
    <div className="row" style={{ flexWrap: 'wrap', gap: 10 }}>{q.data?.map((p) => <span key={p.id} style={{ display: 'grid', gap: 4 }}><img src={p.image_url} alt="" style={{ width: 96, height: 96, objectFit: 'cover', borderRadius: 10 }} />
      <button type="button" className="btn sm ghost" disabled={drop.busy} onClick={() => drop.save({ path: `/shop/photos/${p.id}`, method: 'DELETE' })}>{t('common.delete')}</button></span>)}
      {q.data?.length === 0 && <span className="muted">{t('shop.noPhotos')}</span>}</div>
    {(q.data?.length ?? 8) < 8 && <PictureButton path={`/shop/products/${row.id}/photos`} onDone={() => qc.invalidateQueries({ queryKey: ['shop'] })} />}
  </Dialog>
}

function ProductList({ editor }: { editor: boolean }) {
  const { t, i18n } = useTranslation()
  const toast = useToast()
  const [f, setF] = useState({ search: '', listed: '', page: 1 })
  const [sure, setSure] = useState<boolean | null>(null)
  const [photos, setPhotos] = useState<Row | null>(null)
  const q = useQuery({ queryKey: ['shop', 'products', f], queryFn: () => api<{ count: number; page_size: number; results: Row[] }>(`/shop/products?${new URLSearchParams({ search: f.search, listed: f.listed, page: String(f.page) })}`), placeholderData: keepPreviousData })
  const all = useQuery({ queryKey: ['shop', 'matching', f.search], queryFn: () => api<{ count: number }>(`/shop/products?${new URLSearchParams({ search: f.search })}`), enabled: sure !== null })
  const save = useSave<{ changed: number }>(KEY, (r) => { toast(t('shop.changed', { n: r.changed })); setSure(null) })
  const x = q.data
  return <div className="card" style={GAP}>
    <div className="row" style={{ flexWrap: 'wrap', gap: 10 }}>
      <input className="input" style={{ flex: '1 1 220px' }} type="search" maxLength={60} placeholder={t('shop.search')} aria-label={t('shop.search')} value={f.search} onChange={(e) => setF({ ...f, search: e.target.value, page: 1 })} />
      <select className="input" style={{ width: 'auto' }} aria-label={t('shop.inShop')} value={f.listed} onChange={(e) => setF({ ...f, listed: e.target.value, page: 1 })}><option value="">{t('shop.allState')}</option><option value="yes">{t('shop.onlyOn')}</option><option value="no">{t('shop.onlyOff')}</option></select>
      {editor && !!x?.count && f.listed === '' && <><button className="btn sm" onClick={() => { save.reset(); setSure(true) }}>{t('shop.showAll', { n: x.count })}</button><button className="btn sm ghost" onClick={() => { save.reset(); setSure(false) }}>{t('shop.hideAll', { n: x.count })}</button></>}
    </div>
    <ErrorText error={q.error ?? (sure === null ? save.error : null)} />
    {x?.results.map((r) => <div className="row sb" key={r.id} style={{ borderTop: '1px solid var(--line)', paddingTop: 10, flexWrap: 'wrap', gap: 10 }}>
      <span className="row" style={{ gap: 10, minWidth: 0, flex: '1 1 220px' }}>{r.image_url ? <img src={r.image_url} alt="" loading="lazy" style={{ width: 44, height: 44, objectFit: 'cover', borderRadius: 8 }} /> : <Icon name="box" />}<span style={{ minWidth: 0 }}><b>{nameOf(r, i18n.language)}</b><br /><span className="small muted">{r.category_name} {r.sale_price && <bdi>{r.sale_price}</bdi>}</span></span></span>
      <span className="row" style={{ gap: 14, flexWrap: 'wrap' }}>
        {editor && <button className="btn sm ghost" onClick={() => setPhotos(r)}>{t('shop.photos', { n: r.photos })}</button>}
        {r.listed && <label className="chk"><span>{t('shop.featured')}</span><input type="checkbox" className="sw" disabled={!editor || save.busy} checked={r.featured} onChange={(e) => save.save({ path: '/shop/products', body: { ids: [r.id], featured: e.target.checked } })} /></label>}
        <label className="chk"><span>{t('shop.inShop')}</span><input type="checkbox" className="sw" disabled={!editor || save.busy} checked={r.listed} onChange={(e) => save.save({ path: '/shop/products', body: { ids: [r.id], listed: e.target.checked } })} /></label>
      </span></div>)}
    {!x && !q.error && <div className="empty">{t('common.loading')}</div>}
    {x && !x.results.length && <div className="empty">{t('shop.none')}</div>}
    {x && <Pager page={f.page} count={x.count} size={x.page_size} onPage={(page) => setF({ ...f, page })} />}
    <Dialog open={sure !== null} title={t('shop.title')} submitLabel={t('common.save')} busy={save.busy || !all.data} onClose={() => setSure(null)} onSubmit={() => save.save({ path: '/shop/products', body: { everything: true, search: f.search, listed: sure } })}>
      <p>{t(sure ? 'shop.sureShow' : 'shop.sureHide', { n: all.data?.count ?? '…' })}</p><ErrorText error={save.error} />
    </Dialog>
    {photos && <Photos row={photos} onClose={() => setPhotos(null)} />}
  </div>
}

type Zone = { id: number; name_ar: string; name_en: string; price: string; minimum: string; free_from: string | null; is_active: boolean }

function Zones({ owner }: { owner: boolean }) {
  const { t, i18n } = useTranslation()
  const q = useQuery({ queryKey: ['shop', 'zones'], queryFn: () => api<Zone[]>('/orders/zones') })
  const [edit, setEdit] = useState<Omit<Zone, 'id'> & { id?: number } | null>(null)
  const save = useSave<Zone>(KEY, () => setEdit(null))
  const drop = useSave(KEY, () => setEdit(null))
  const open = (z: typeof edit) => { save.reset(); drop.reset(); setEdit(z) }
  return <div className="card" style={GAP}>
    <div className="row sb"><b>{t('shop.zones')}</b>{owner && <button className="btn sm" onClick={() => open({ name_ar: '', name_en: '', price: '', minimum: '0', free_from: null, is_active: true })}><Icon name="plus" />{t('shop.zoneNew')}</button>}</div>
    <ErrorText error={q.error} />
    {q.data?.map((z) => <div className="row sb" key={z.id} style={{ borderTop: '1px solid var(--line)', paddingTop: 10, flexWrap: 'wrap', gap: 10 }}>
      <span><b>{nameOf(z, i18n.language)}</b> {!z.is_active && <span className="pill mute">{t('shop.zoneOff')}</span>}<br /><span className="small muted">{t('shop.z.price')} <bdi>{z.price}</bdi> · {t('shop.z.minimum')} <bdi>{z.minimum}</bdi>{z.free_from && <> · {t('shop.z.free_from')} <bdi>{z.free_from}</bdi></>}</span></span>
      {owner && <button className="btn sm ghost" onClick={() => open(z)}>{t('common.edit')}</button>}</div>)}
    {q.data?.length === 0 && <div className="empty">{t('shop.noZones')}</div>}
    {edit && <Dialog open title={t(edit.id ? 'shop.zoneEdit' : 'shop.zoneNew')} submitLabel={t('common.save')} busy={save.busy} onClose={() => setEdit(null)} onSubmit={() => save.save({ path: edit.id ? `/orders/zones/${edit.id}` : '/orders/zones', method: edit.id ? 'PATCH' : 'POST', body: { ...edit, minimum: edit.minimum || '0', free_from: edit.free_from || null } })}>
      <div className="two">{(['name_ar', 'name_en', 'price', 'minimum', 'free_from'] as const).map((k) => <label className="field" key={k}>{t(`shop.z.${k}`)}<input className="input" dir={k === 'name_ar' ? 'rtl' : 'ltr'} maxLength={60} inputMode={k.startsWith('name') ? 'text' : 'decimal'} required={k === 'name_ar' || k === 'price'} value={edit[k] ?? ''} onChange={(e) => setEdit({ ...edit, [k]: e.target.value })} /></label>)}</div>
      <label className="chk"><span>{t('shop.zoneOn')}</span><input type="checkbox" className="sw" checked={edit.is_active} onChange={(e) => setEdit({ ...edit, is_active: e.target.checked })} /></label>
      <ErrorText error={save.error ?? drop.error} />
      {edit.id && <button type="button" className="btn sm ghost" disabled={drop.busy} onClick={() => drop.save({ path: `/orders/zones/${edit.id}`, method: 'DELETE' })}>{t('common.delete')}</button>}
    </Dialog>}
  </div>
}

function SellingForm({ shop, owner }: { shop: Shop; owner: boolean }) {
  const { t } = useTranslation()
  const { can } = useAuth()
  const toast = useToast()
  const [d, setD] = useState<Selling>({ sells: shop.sells, pickup: shop.pickup, delivers: shop.delivers, cod_max: shop.cod_max, hold_hours: shop.hold_hours })
  const save = useSave<Shop>(KEY, () => toast(t('common.saved')))
  const off = !owner || save.busy
  return <><div className="card" style={GAP}>
    {(['sells', 'pickup', 'delivers'] as const).map((k) => <label className="chk" key={k}><span>{t(`shop.s.${k}`)}<br /><span className="small muted">{t(`shop.sh.${k}`)}</span></span><input type="checkbox" className="sw" disabled={off} checked={d[k]} onChange={(e) => setD({ ...d, [k]: e.target.checked })} /></label>)}
    <div className="two">
      <label className="field">{t('shop.s.cod_max')}<input className="input" dir="ltr" inputMode="decimal" disabled={off} value={d.cod_max ?? ''} onChange={(e) => setD({ ...d, cod_max: e.target.value || null })} /><span className="small muted">{t('shop.sh.cod_max')}</span></label>
      <label className="field">{t('shop.s.hold_hours')}<input className="input" type="number" min={1} max={168} disabled={off} value={d.hold_hours} onChange={(e) => setD({ ...d, hold_hours: Math.trunc(Number(e.target.value)) || 0 })} /><span className="small muted">{t('shop.sh.hold_hours')}</span></label></div>
    <p className="small muted" style={{ margin: 0 }}>{t('shop.sellNotes')}</p>
    <ErrorText error={save.error} />
    {owner && <button className="btn primary" style={{ justifySelf: 'start' }} disabled={save.busy} onClick={() => save.save({ path: '/shop', method: 'PATCH', body: d })}>{t('common.save')}</button>}
  </div>{can('orders.manage') && <Zones owner={owner} />}</>
}

export default function OnlineShop() {
  const { t } = useTranslation()
  const { can } = useAuth()
  const owner = can('org.manage')
  const [tab, setTab] = useState<'products' | 'details' | 'selling'>('products')
  const q = useQuery({ queryKey: ['shop', 'details'], queryFn: () => api<Shop>('/shop'), refetchOnWindowFocus: false })
  const turn = useSave(KEY)
  const x = q.data
  const head = <Head title={t('shop.title')} sub={t('shop.sub')} />
  if (!x) return <>{head}{q.error ? <ErrorText error={q.error} /> : <div className="empty">{t('common.loading')}</div>}</>
  return <div style={GAP}>
    <div>{head}</div>
    <div className="card" style={GAP}>
      <div className="row sb" style={{ flexWrap: 'wrap', gap: 10 }}>
        <span className="row" style={{ gap: 10 }}><span className={`pill ${x.is_open ? 'good' : 'mute'}`}>{t(x.is_open ? 'shop.isOpen' : 'shop.isShut')}</span><span className="muted">{t('shop.listed_count', { n: x.listed })}</span></span>
        <span className="row" style={{ gap: 10 }}>{x.is_open && x.address_url && <a className="btn sm" href={x.address_url} target="_blank" rel="noreferrer"><Icon name="link" />{t('shop.visit')}</a>}
          {owner && <button className={`btn sm ${x.is_open ? 'ghost' : 'primary'}`} disabled={turn.busy || (!x.is_open && (!!x.missing.length || !x.address_url || !!x.blocked))} onClick={() => turn.save({ path: '/shop', method: 'PATCH', body: { is_open: !x.is_open } })}>{t(x.is_open ? 'shop.shut' : 'shop.open')}</button>}</span>
      </div>
      {!x.address_url && <div className="notice"><Icon name="info" />{t('shop.noAddress')}</div>}
      {x.blocked && <div className="notice"><Icon name="info" />{t(`errors.${x.blocked}`)}</div>}
      {!!x.missing.length && <p style={{ margin: 0 }}>{t('shop.needs')} {x.missing.map((k) => t(`shop.f.${k}`)).join('، ')}</p>}
      <p className="small muted" style={{ margin: 0 }}>{t(x.sells ? 'shop.sellsNow' : 'shop.viewOnly')} {x.is_open && t('shop.delay')}</p>
      <ErrorText error={turn.error} />
    </div>
    <div className="row" style={{ gap: 8 }} role="tablist">{(['products', 'details', 'selling'] as const).map((k) => <button key={k} role="tab" aria-selected={tab === k} className={`btn sm ${tab === k ? 'primary' : ''}`} onClick={() => setTab(k)}>{t(k === 'products' ? 'shop.tabProducts' : k === 'details' ? 'shop.tabDetails' : 'shop.tabSelling')}</button>)}</div>
    {tab === 'products' ? <ProductList editor={can('inventory.adjust')} /> : tab === 'details' ? <DetailsForm shop={x} owner={owner} /> : <SellingForm shop={x} owner={owner} />}
  </div>
}
