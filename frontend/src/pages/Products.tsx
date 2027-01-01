/** The retail catalogue: products with variants, barcodes and packings; price lists; and the shop's own lists. */
import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query'
import { useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { api, upload } from '../api/client'
import { useAuth } from '../auth'
import { useBranch } from '../branch'
import { ErrorText } from '../components/ErrorText'
import { CustomerBox } from '../till/dialogs'
import { useSave } from '../components/hooks'
import { Dialog, Head, Icon, nameOf, useToast } from '../components/ui'
import { TaxRatePick } from '../accounting/TaxRatePick'
import { useFeatures } from '../features'
import { formatKWD, timesQty } from '../money'
import { useBuyingSettings } from '../stock/settings'
import { SupplierNo, useSuppliers, type Supplier } from '../purchasing/common'

export type RUnit = { id: number; code: string; name_ar: string; name_en: string; decimals: number; size: string | null; is_active: boolean }
export type RCategory = { id: number; parent: number | null; name_ar: string; name_en: string; sort: number; is_active: boolean }
export type RProduct = {
  id: number; sku: string; name_ar: string; name_en: string; type: string; kind: string; parent: number | null; attributes: Record<string, string | string[]>
  category: number | null; category_name: string; category_name_en: string; brand: number | null; brand_name: string; base_unit: number | null; unit_name: string; unit_name_en: string
  decimals: number; sale_price: string | null; open_price: boolean; is_active: boolean; stocked: boolean; stock: string | null; reorder_level: string | null; image_url: string
  barcodes: { id: number; code: string; kind: string; product_unit: number | null; is_primary: boolean }[]
  units: { id: number; unit: number; name_ar: string; name_en: string; factor: string; decimals: number; price: string | null; for_sale: boolean; for_purchase: boolean }[]
  track_serial: boolean; track_batch: boolean; stored?: string | null; variant_count: number; avg_cost?: string | null; purchase_price?: string | null
}
type Full = RProduct & {
  description_ar: string; wholesale_price: string | null; min_price: string | null; max_discount_percent: string | null; min_stock: string | null; max_stock: string | null
  is_favorite: boolean; track_expiry: boolean; warranty_months: number; restricted: string; plu: string; origin_country: string; tax_category: string; default_supplier: number | null
  components: { component: number; name_ar: string; qty: string }[]; variants: RProduct[]
}
type Page<T> = { count: number; page: number; page_size: number; results: T[] }
type Group = { id: number; name_ar: string; name_en: string; wholesale: boolean; is_active: boolean }

export const useUnits = () => useQuery({ queryKey: ['r-units'], queryFn: () => api<RUnit[]>('/retail/units') })
export const useCategories = () => useQuery({ queryKey: ['r-cats'], queryFn: () => api<RCategory[]>('/retail/categories') })
export const useBrands = () => useQuery({ queryKey: ['r-brands'], queryFn: () => api<{ id: number; name_ar: string; name_en: string; is_active: boolean }[]>('/retail/brands') })

/** Categories in tree order, each with its depth. */
export function catTree(rows: RCategory[]): (RCategory & { depth: number })[] {
  const out: (RCategory & { depth: number })[] = []
  const walk = (parent: number | null, depth: number) => rows.filter((c) => c.parent === parent).forEach((c) => { out.push({ ...c, depth }); walk(c.id, depth + 1) })
  walk(null, 0)
  return out
}

const CatOptions = ({ rows }: { rows: RCategory[] }) => {
  const { i18n } = useTranslation()
  return <>{catTree(rows).filter((c) => c.is_active).map((c) => <option key={c.id} value={c.id}>{'— '.repeat(c.depth)}{nameOf(c, i18n.language)}</option>)}</>
}

export default function Products() {
  const { t } = useTranslation()
  const { has } = useFeatures()
  const { can } = useAuth()
  const tabs = ['products', ...(has('price_lists') ? ['prices'] : []), ...(has('customer_groups') && can('customers.view') ? ['groups'] : [])]
  const [tab, setTab] = useState('products')
  return <>
    {tabs.length > 1 && <div className="tabs">{tabs.map((x) => <button key={x} className={tab === x ? 'on' : ''} onClick={() => setTab(x)}>{t(`ret.tab.${x}`)}</button>)}</div>}
    {tab === 'products' && <ProductList />}
    {tab === 'prices' && <PriceLists edit={can('catalog.price.change')} />}
    {tab === 'groups' && <Groups />}
  </>
}

// ---------- products ----------
function ProductList() {
  const { t, i18n } = useTranslation()
  useBuyingSettings()      // known before a new product is opened
  const lang = i18n.language as 'ar' | 'en'
  const { can } = useAuth()
  const { branch } = useBranch()
  const [q, setQ] = useState('')
  const [cat, setCat] = useState('')
  const [page, setPage] = useState(1)
  const [open, setOpen] = useState<number | 'new' | null>(null)
  const [bulk, setBulk] = useState(false)
  const cats = useCategories()
  const list = useQuery({
    queryKey: ['r-products', branch?.id, q, cat, page], placeholderData: keepPreviousData,
    queryFn: () => api<Page<RProduct>>(`/retail/products?models=true&page=${page}&page_size=50&q=${encodeURIComponent(q)}&category=${cat}${branch ? `&branch_id=${branch.id}` : ''}`),
  })
  const pages = Math.max(1, Math.ceil((list.data?.count ?? 0) / 50))
  const edit = can('inventory.adjust')
  const labels = useFeatures(branch?.id).has('barcode')
  return <>
    <Head title={t('ret.title')} sub={list.data ? t('ret.count', { n: list.data.count }) : undefined}>
      <Link className="btn" to="/buying-settings"><Icon name="settings" />{t('bset.open')}</Link>
      {can('catalog.price.change') && <button className="btn" onClick={() => setBulk(true)}><Icon name="percent" />{t('ret.bulk')}</button>}
      {edit && <button className="btn primary" onClick={() => setOpen('new')}><Icon name="plus" />{t('inv2.addProduct')}</button>}
    </Head>
    <div className="row" style={{ marginBottom: 12, flexWrap: 'wrap' }}>
      <input className="input" style={{ flex: '1 1 220px' }} type="search" placeholder={t('ret.search')} aria-label={t('ret.search')} value={q} onChange={(e) => { setQ(e.target.value); setPage(1) }} />
      <select className="input" style={{ flex: '0 1 220px' }} aria-label={t('ret.category')} value={cat} onChange={(e) => { setCat(e.target.value); setPage(1) }}>
        <option value="">{t('ret.allCategories')}</option><CatOptions rows={cats.data ?? []} /></select>
    </div>
    <ErrorText error={list.error} />
    <div className="tw"><table><thead><tr><th>{t('inv2.product')}</th><th>{t('inv2.sku')}</th><th>{t('ret.barcode')}</th><th>{t('ret.category')}</th><th className="n">{t('inv2.qty')}</th><th className="n">{t('inv2.salePrice')}</th><th /></tr></thead>
      <tbody>{list.data?.results.map((p) => {
        const low = p.stocked && p.reorder_level != null && Number(p.stock) <= Number(p.reorder_level)
        return <tr key={p.id}>
          <td><div className="row" style={{ flexWrap: 'nowrap' }}>{p.image_url && <img src={p.image_url} alt="" width={36} height={36} style={{ borderRadius: 8, objectFit: 'cover' }} loading="lazy" />}
            <span><Link to={`/products/${p.id}`} style={{ color: 'inherit', textDecoration: 'none' }}><b>{nameOf(p, lang)}</b></Link>{!p.is_active && <> <span className="pill mute">{t('common.inactive')}</span></>}
              {p.type !== 'standard' && <> <span className="pill info">{p.type === 'variable' ? t('ret.variants', { n: p.variant_count }) : t(`ret.type.${p.type}`)}</span></>}</span></div></td>
          <td className="num"><bdi>{p.sku}</bdi></td><td className="num"><bdi>{p.barcodes[0]?.code ?? '—'}</bdi></td><td>{lang === 'en' ? p.category_name_en : p.category_name}</td>
          <td className="n">{p.stocked ? <span className={`pill ${Number(p.stock) <= 0 ? 'bad' : low ? 'warn' : 'good'}`}><bdi>{p.stock}</bdi> {lang === 'en' ? p.unit_name_en : p.unit_name}</span> : '—'}</td>
          <td className="n money">{p.open_price ? <span className="pill info">{t('inv2.openPrice')}</span> : p.sale_price ? formatKWD(p.sale_price, lang) : '—'}</td>
          <td><div className="row" style={{ flexWrap: 'nowrap', gap: 6 }}><Link className="btn sm" to={`/products/${p.id}`}>{t('ret.view')}</Link>{edit && <button className="btn sm" onClick={() => setOpen(p.id)}>{t('common.edit')}</button>}{labels && <Link className="btn sm ghost" to={`/labels?ids=${p.id}:1`} aria-label={t('lab.title')} title={t('lab.title')}><Icon name="tag" /></Link>}</div></td></tr>
      })}
        {list.data?.count === 0 && <tr><td colSpan={7} className="empty">{q || cat ? t('ret.noMatch') : t('ret.none')}</td></tr>}</tbody></table></div>
    {pages > 1 && <div className="row" style={{ justifyContent: 'center', marginTop: 12 }}>
      <button className="btn sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>{t('ret.prev')}</button><bdi className="num">{page} / {pages}</bdi>
      <button className="btn sm" disabled={page >= pages} onClick={() => setPage(page + 1)}>{t('ret.next')}</button></div>}
    {open === 'new' && <ProductDialog product={null} edit onClose={() => setOpen(null)} />}
    {typeof open === 'number' && <ProductLoader id={open} edit={edit} onClose={() => setOpen(null)} />}
    {bulk && <BulkDialog onClose={() => setBulk(false)} />}
  </>
}

export function ProductLoader({ id, edit, onClose }: { id: number; edit: boolean; onClose: () => void }) {
  const { t } = useTranslation()
  const q = useQuery({ queryKey: ['r-product', id], queryFn: () => api<Full>(`/retail/products/${id}`), staleTime: 0, gcTime: 0 })
  if (!q.data) return <Dialog open title={t('common.loading')} onClose={onClose}><ErrorText error={q.error} /></Dialog>
  return <ProductDialog key={q.dataUpdatedAt} product={q.data} edit={edit} onClose={onClose} />
}

/** Chosen on purpose: goods the shop makes itself or buys from nobody in particular. */
const OWN = 'own'

/** The supplier comes first: a new product's code is the supplier's number and a serial of their own. */
function SupplierField({ value, edit, fresh, typed, onChange }: { value: string; edit: boolean; fresh: boolean; typed: boolean; onChange: (v: string) => void }) {
  const { t } = useTranslation()
  const { can } = useAuth()
  const rows = useSuppliers()
  const [add, setAdd] = useState<{ name: string; phone: string; code: string } | null>(null)
  const { save, busy, error, reset } = useSave<Supplier>([['suppliers']], (s) => { onChange(String(s.id)); setAdd(null) })
  const chosen = rows.find((s) => String(s.id) === value)
  return <><div className="row" style={{ alignItems: 'end', flexWrap: 'nowrap' }}>
    <label className="field" style={{ flex: 1 }}>{t('inv2.supplier')}<select className="input" value={value} disabled={!edit} required={fresh && !typed} onChange={(e) => onChange(e.target.value)}>
      <option value="">{fresh ? t('ret.pickSupplier') : '—'}</option>{fresh && <option value={OWN}>{t('ret.noSupplier')}</option>}
      {rows.filter((s) => s.is_active || s === chosen).map((s) => <option key={s.id} value={s.id}>{s.code} · {s.name}</option>)}</select></label>
    {edit && can('inventory.purchase') && <button type="button" className="btn" style={{ marginBottom: 12 }} onClick={() => { reset(); setAdd({ name: '', phone: '', code: '' }) }}><Icon name="plus" />{t('inv2.addSupplier')}</button>}</div>
    {fresh && !typed && chosen && <p className="small muted">{t('ret.codeWillBe')} <bdi className="num">{chosen.code}0001</bdi>{t('ret.codeNext')}</p>}
    {add && <Dialog open title={t('inv2.addSupplier')} onClose={() => setAdd(null)} busy={busy} onSubmit={() => save({ path: '/inventory/suppliers', body: add })}>
      <label className="field">{t('common.name')}<input className="input" value={add.name} onChange={(e) => setAdd({ ...add, name: e.target.value })} required autoFocus /></label>
      <label className="field">{t('org.phone')}<input className="input" dir="ltr" value={add.phone} onChange={(e) => setAdd({ ...add, phone: e.target.value })} /></label>
      <SupplierNo value={add.code} onChange={(code) => setAdd({ ...add, code })} /><ErrorText error={error} /></Dialog>}</>
}

type Form = Record<'name_ar' | 'name_en' | 'sku' | 'type' | 'category' | 'brand' | 'base_unit' | 'sale_price' | 'purchase_price' | 'wholesale_price' | 'min_price' | 'max_discount_percent' | 'reorder_level' | 'max_stock' | 'warranty_months' | 'plu' | 'description_ar' | 'tax_category' | 'restricted' | 'default_supplier', string>
  & { open_price: boolean; is_active: boolean; is_favorite: boolean; track_serial: boolean; track_batch: boolean; track_expiry: boolean }
const NUM = ['default_supplier', 'category', 'brand', 'base_unit', 'sale_price', 'purchase_price', 'wholesale_price', 'min_price', 'max_discount_percent', 'reorder_level', 'max_stock'] as const

function ProductDialog({ product, edit, onClose }: { product: Full | null; edit: boolean; onClose: () => void }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language
  const toast = useToast()
  const qc = useQueryClient()
  const { has } = useFeatures()
  const { can } = useAuth()
  const cats = useCategories(), brands = useBrands(), units = useUnits()
  const s = (v: string | number | null | undefined) => (v == null ? '' : String(v))
  const { settings: start } = useBuyingSettings()
  const [f, setF] = useState<Form>(() => ({
    name_ar: product?.name_ar ?? '', name_en: product?.name_en ?? '', sku: product?.sku ?? '', type: product?.type ?? 'standard', default_supplier: product ? s(product.default_supplier) : '', category: s(product?.category), brand: s(product?.brand),
    base_unit: s(product?.base_unit), sale_price: s(product?.sale_price), purchase_price: s(product?.purchase_price), wholesale_price: s(product?.wholesale_price), min_price: s(product?.min_price),
    max_discount_percent: s(product?.max_discount_percent), reorder_level: product ? s(product.reorder_level) : start.reorder_level == null ? '' : String(Number(start.reorder_level)), max_stock: s(product?.max_stock), warranty_months: s(product?.warranty_months || ''), plu: product?.plu ?? '', tax_category: product?.tax_category ?? '', restricted: product?.restricted ?? '',
    description_ar: product?.description_ar ?? '', open_price: product?.open_price ?? false, is_favorite: product?.is_favorite ?? false, is_active: product?.is_active ?? true,
    track_serial: product?.track_serial ?? false, track_batch: product?.track_batch ?? false, track_expiry: product?.track_expiry ?? false,
  }))
  const [packs, setPacks] = useState(() => (product?.units ?? []).map((u) => ({ unit: String(u.unit), factor: u.factor, price: s(u.price) })))
  const unitOf = (pu: number | null) => String(product?.units.find((u) => u.id === pu)?.unit ?? '')
  const [codes, setCodes] = useState(() => (product?.barcodes ?? []).map((b) => ({ code: b.code, unit: unitOf(b.product_unit), make: false })))
  const [comps, setComps] = useState(() => (product?.components ?? []).map((c) => ({ component: c.component, name: c.name_ar, qty: c.qty })))
  const refresh = () => { qc.invalidateQueries({ queryKey: ['r-products'] }); qc.invalidateQueries({ queryKey: ['products'] }) }
  const { save, busy, error } = useSave<Full>([], () => { refresh(); toast(t('common.saved')); onClose() })
  const std = useSave<unknown>([['r-units']])
  const base = f.base_unit || s(!product && units.data?.find((u) => u.id === start.base_unit && u.is_active)?.id || '') || String(units.data?.find((u) => u.code === 'pc')?.id ?? '')
  const unitName = (id: string) => { const u = units.data?.find((x) => String(x.id) === id); return u ? nameOf(u, lang) : '' }
  const set = <K extends keyof Form>(k: K, v: Form[K]) => setF((o) => ({ ...o, [k]: v }))
  const priceEdit = edit && (!product || can('catalog.price.change'))
  const types = ['standard', ...(has('weighed_products') ? ['weighted'] : []), ...(has('variants') && !product?.parent ? ['variable'] : []), 'bundle', 'nonstock', 'digital']
  const text = (k: keyof Form, label: string, o: { req?: boolean; ltr?: boolean; num?: boolean; off?: boolean } = {}) =>
    <label className="field">{label}<input className="input" dir={o.ltr || o.num ? 'ltr' : undefined} inputMode={o.num ? 'decimal' : undefined} required={o.req} disabled={!edit || o.off} value={f[k] as string} onChange={(e) => set(k, e.target.value as never)} /></label>
  const flag = (k: 'open_price' | 'is_favorite' | 'is_active' | 'track_serial' | 'track_batch' | 'track_expiry', label: string) =>
    <label className="chk">{label}<input type="checkbox" className="sw" disabled={!edit || (k === 'open_price' && !priceEdit)} checked={f[k]} onChange={(e) => set(k, e.target.checked)} /></label>

  // ---- the screen in parts: what every product needs first, the rest one tap away
  const many = f.type === 'variable', counted = !['variable', 'bundle', 'nonstock', 'digital'].includes(f.type)
  const parts = ['basic', ...(has('units') && !many ? ['units'] : []), 'prices', 'stock', 'more', ...(product && many ? ['variants'] : [])]
  const [part, setPart] = useState(product && many ? 'variants' : 'basic')
  const at = parts.includes(part) ? part : 'basic'
  const box = useRef<HTMLDivElement>(null)
  /** Something needed is missing in a part that is not being looked at: go there, so the browser can point at it. */
  const missing = () => (!f.name_ar.trim() || (!product && !f.sku && !f.default_supplier) ? 'basic' : has('units') && !many && packs.some((x) => x.unit && !x.factor.trim()) ? 'units' : '')
  const pick = (i: number, id: string) => setPacks(packs.map((y, j) => {
    if (j !== i) return y
    const size = (x: string) => { const n = units.data?.find((u) => String(u.id) === x)?.size; return n ? String(Number(n)) : '' }
    return { ...y, unit: id, factor: !y.factor || y.factor === size(y.unit) ? size(id) : y.factor }      // a count that was typed stays
  }))

  const submit = () => {
    const gap = missing()
    if (gap) { setPart(gap); setTimeout(() => box.current?.closest('form')?.reportValidity()); return }
    const body: Record<string, unknown> = { ...f, base_unit: base, warranty_months: Number(f.warranty_months || 0) }
    NUM.forEach((k) => { body[k] = body[k] === '' ? null : body[k] })
    if (body.default_supplier === OWN) body.default_supplier = null
    if (!f.sku) delete body.sku
    if (product && !('purchase_price' in product)) delete body.purchase_price
    if (!priceEdit) { delete body.sale_price; delete body.wholesale_price; delete body.min_price; delete body.open_price; delete body.max_discount_percent }
    if (!has('wholesale_pricing')) delete body.wholesale_price
    if (has('units') && f.type !== 'variable') body.units = packs.filter((x) => x.unit && x.factor).map((x) => ({ unit: Number(x.unit), factor: x.factor, price: x.price || null }))
    if (has('barcode') && f.type !== 'variable') body.barcodes = codes.filter((c) => c.code.trim() || c.make).map((c) => ({ code: c.code.trim(), unit_id: c.unit ? Number(c.unit) : null }))
    if (f.type === 'bundle') body.components = comps.map((c) => ({ component: c.component, qty: c.qty }))
    save({ path: product ? `/retail/products/${product.id}` : '/retail/products', method: product ? 'PATCH' : 'POST', body })
  }
  return <Dialog open wide title={product ? nameOf(product, lang) : t('inv2.addProduct')} onClose={onClose} busy={busy} onSubmit={edit ? submit : undefined}>
    <div className="tabs" role="tablist" ref={box}>{parts.map((x) => <button key={x} type="button" role="tab" aria-selected={x === at} className={x === at ? 'on' : ''} onClick={() => setPart(x)}>{t(`ret.part.${x}`)}{x === 'units' && packs.length > 0 && <> <span className="pill mute">{packs.length}</span></>}</button>)}</div>

    {at === 'basic' && <>
    <div className="two">{text('name_ar', t('common.nameAr'), { req: true })}{text('name_en', t('common.nameEn'), { ltr: true })}</div>
    <SupplierField value={f.default_supplier} edit={edit} fresh={!product} typed={!!f.sku} onChange={(v) => set('default_supplier', v)} />
    <div className="two"><label className="field">{t('ret.category')}<select className="input" disabled={!edit} value={f.category} onChange={(e) => set('category', e.target.value)}><option value="">—</option><CatOptions rows={cats.data ?? []} /></select></label><label className="field">{t('ret.typeLabel')}<select className="input" disabled={!edit} value={f.type} onChange={(e) => set('type', e.target.value)}>{[...new Set([...types, f.type])].map((x) => <option key={x} value={x}>{t(`ret.type.${x}`)}</option>)}</select></label></div>
    <div className="two"><label className="field">{t('ret.baseUnit')}<select className="input" disabled={!edit} value={base} onChange={(e) => set('base_unit', e.target.value)}>{units.data?.filter((u) => u.is_active || String(u.id) === base).map((u) => <option key={u.id} value={u.id}>{nameOf(u, lang)}</option>)}</select></label>
      {text('sale_price', `${t('inv2.salePrice')} (${unitName(base) || 'KWD'})`, { num: true, off: !priceEdit || f.open_price })}</div>
    {edit && units.data?.length === 0 && <div className="row small" style={{ marginBottom: 10 }}>{t('ret.noUnits')}<button type="button" className="btn sm" disabled={std.busy} onClick={() => std.save({ path: '/retail/units/standard' })}>{t('ret.standardUnits')}</button><ErrorText error={std.error} /></div>}
    {f.type === 'weighted' && text('plu', t('ret.plu'), { ltr: true })}
    {has('barcode') && !many && <fieldset className="card" style={{ marginBlock: 10 }}><legend><b>{t('ret.barcodes')}</b></legend>
      {codes.map((c, i) => <div className="row" key={i} style={{ marginBottom: 6 }}>
        <input className="input" dir="ltr" style={{ flex: 1 }} disabled={!edit} aria-label={t('ret.barcode')} placeholder={c.make ? t('ret.willMake') : t('ret.scanHere')} value={c.code} autoFocus={!c.code && !c.make && i > 0}
          onKeyDown={(e) => { if (e.key === 'Enter') e.preventDefault() }} onChange={(e) => setCodes(codes.map((x, j) => (j === i ? { ...x, code: e.target.value } : x)))} />
        {packs.length > 0 && <select className="input" style={{ width: 130 }} disabled={!edit} aria-label={t('inv2.unit')} value={c.unit} onChange={(e) => setCodes(codes.map((x, j) => (j === i ? { ...x, unit: e.target.value } : x)))}>
          <option value="">{unitName(base)}</option>{packs.filter((x) => x.unit).map((x) => <option key={x.unit} value={x.unit}>{unitName(x.unit)}</option>)}</select>}
        {edit && <button type="button" className="btn ghost sm" aria-label={t('common.remove')} onClick={() => setCodes(codes.filter((_, j) => j !== i))}><Icon name="close" /></button>}</div>)}
      {edit && <div className="row"><button type="button" className="btn sm" onClick={() => setCodes([...codes, { code: '', unit: '', make: false }])}><Icon name="plus" />{t('ret.addBarcode')}</button>
        <button type="button" className="btn sm" onClick={() => setCodes([...codes, { code: '', unit: '', make: true }])}>{t('ret.makeBarcode')}</button></div>}</fieldset>}
    {f.type === 'bundle' && <fieldset className="card" style={{ marginBlock: 10 }}><legend><b>{t('ret.components')}</b></legend>
      {comps.map((c, i) => <div className="row" key={c.component} style={{ marginBottom: 6 }}><span style={{ flex: 1 }}>{c.name}</span>
        <input className="input" style={{ width: 90 }} dir="ltr" inputMode="decimal" aria-label={t('inv2.qty')} disabled={!edit} value={c.qty} onChange={(e) => setComps(comps.map((y, j) => (j === i ? { ...y, qty: e.target.value } : y)))} />
        {edit && <button type="button" className="btn ghost sm" aria-label={t('common.remove')} onClick={() => setComps(comps.filter((_, j) => j !== i))}><Icon name="close" /></button>}</div>)}
      {edit && <ProductSearch onPick={(p) => !comps.some((c) => c.component === p.id) && setComps([...comps, { component: p.id, name: nameOf(p, lang), qty: '1' }])} />}</fieldset>}
    </>}

    {at === 'units' && <fieldset className="card" style={{ marginBlock: 10 }}><legend><b>{t('ret.packs')}</b></legend>
      <p className="small muted">{t('ret.packsHelp')}</p>
      {packs.map((x, i) => {
        const auto = f.open_price ? '' : timesQty(f.sale_price, x.factor)
        return <div className="packrow" key={i}>
          <label className="field">{t('inv2.unit')}<select className="input" disabled={!edit} value={x.unit} onChange={(e) => pick(i, e.target.value)}><option value="">—</option>
            {units.data?.filter((u) => String(u.id) === x.unit || (u.is_active && String(u.id) !== base && !packs.some((y) => y.unit === String(u.id)))).map((u) => <option key={u.id} value={u.id}>{nameOf(u, lang)}{u.size ? ` (${Number(u.size)})` : ''}</option>)}</select></label>
          <label className="field">{t('ret.factor')} ({unitName(base)})<input className="input" dir="ltr" inputMode="decimal" required={!!x.unit} disabled={!edit} value={x.factor} onChange={(e) => setPacks(packs.map((y, j) => (j === i ? { ...y, factor: e.target.value } : y)))} /></label>
          <label className="field"><span className="row" style={{ justifyContent: 'space-between' }}>{t('ret.packPrice')}<span className={`pill ${x.price ? 'warn' : 'good'}`}>{t(x.price ? 'ret.priceTyped' : 'ret.priceAuto')}</span></span>
            <input className="input" dir="ltr" inputMode="decimal" disabled={!priceEdit} placeholder={auto} value={x.price} onChange={(e) => setPacks(packs.map((y, j) => (j === i ? { ...y, price: e.target.value } : y)))} /></label>
          {edit && <button type="button" className="btn ghost sm" aria-label={t('common.remove')} onClick={() => setPacks(packs.filter((_, j) => j !== i))}><Icon name="close" /></button>}
          {x.price && auto && x.price !== auto && <div className="small muted packnote">{t('ret.autoWouldBe')} <bdi>{formatKWD(auto, lang as 'ar' | 'en')}</bdi>{priceEdit && <> <button type="button" className="btn sm" onClick={() => setPacks(packs.map((y, j) => (j === i ? { ...y, price: '' } : y)))}>{t('ret.useAuto')}</button></>}</div>}
        </div>})}
      {edit && <button type="button" className="btn sm" onClick={() => setPacks([...packs, { unit: '', factor: '', price: '' }])}><Icon name="plus" />{t('ret.addPack')}</button>}</fieldset>}

    {at === 'prices' && <>
    {product && 'avg_cost' in product && product.stocked && <p className="small">{t('ret.avgCost')}: <b className="num">{product.avg_cost == null ? '—' : formatKWD(Number(product.avg_cost).toFixed(3), lang as 'ar' | 'en')}</b></p>}
    <div className="two">{(!product || 'purchase_price' in product) && text('purchase_price', t('ret.purchasePrice'), { num: true })}{text('min_price', t('ret.minPrice'), { num: true, off: !priceEdit })}</div>
    <div className="two">{has('wholesale_pricing') && text('wholesale_price', t('ret.wholesale'), { num: true, off: !priceEdit })}{text('max_discount_percent', t('ret.maxDiscount'), { num: true, off: !priceEdit })}</div>
    {flag('open_price', t('inv2.openPriceQ'))}
    {has('tax') && <TaxRatePick value={f.tax_category} onChange={(tax_category) => setF({ ...f, tax_category })} />}
    {product && can('catalog.price.change') && <History id={product.id} />}
    </>}

    {at === 'stock' && <>
    {counted && <div className="two">{text('reorder_level', t('ret.reorder'), { num: true })}{text('max_stock', t('ret.maxStock'), { num: true })}</div>}
    {has('serials') && flag('track_serial', t('ret.trackSerial'))}
    {has('batches') && flag('track_batch', t('ret.trackBatch'))}
    {has('expiry') && flag('track_expiry', t('ret.trackExpiry'))}
    {has('warranty') && text('warranty_months', t('ret.warranty'), { num: true })}
    {!counted && !['serials', 'batches', 'expiry', 'warranty'].some(has) && <p className="muted">{t('ret.notCounted')}</p>}
    </>}

    {at === 'more' && <>
    <div className="two">{text('sku', t('inv2.sku') + ' ' + (product ? '' : t('ret.auto')), { ltr: true })}<label className="field">{t('ret.brand')}<select className="input" disabled={!edit} value={f.brand} onChange={(e) => set('brand', e.target.value)}><option value="">—</option>{brands.data?.map((b) => <option key={b.id} value={b.id}>{nameOf(b, lang)}</option>)}</select></label></div>
    <label className="field">{t('ret.restricted')}<select className="input" disabled={!edit} value={f.restricted} onChange={(e) => set('restricted', e.target.value)}><option value="">{t('ret.restrictedNone')}</option>
      {['tobacco', 'energy'].map((g) => <option key={g} value={g}>{t(`goods.${g}`)}</option>)}</select></label>
    {flag('is_favorite', t('till.favorite'))}
    {product && flag('is_active', t('common.active'))}
    {product && edit && <ImageRow product={product} onDone={refresh} />}
    </>}

    {at === 'variants' && product && <Variants product={product} edit={edit} onDone={refresh} />}
    <ErrorText error={error} />
  </Dialog>
}

/** Find a product by name, code or barcode, then pick it. */
export function ProductSearch({ onPick, placeholder }: { onPick: (p: RProduct) => void; placeholder?: string }) {
  const { t, i18n } = useTranslation()
  const [q, setQ] = useState('')
  const r = useQuery({ queryKey: ['r-search', q], enabled: q.trim().length > 1, queryFn: () => api<Page<RProduct>>(`/retail/products?page_size=8&q=${encodeURIComponent(q.trim())}`) })
  const label = placeholder ?? t('ret.search')
  return <div><input className="input" type="search" placeholder={label} aria-label={label} value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') e.preventDefault() }} />
    {q.trim().length > 1 && <div className="row" style={{ flexWrap: 'wrap', marginTop: 6 }}>{r.data?.results.filter((p) => p.type !== 'variable').map((p) =>
      <button key={p.id} type="button" className="btn sm" onClick={() => { onPick(p); setQ('') }}>{nameOf(p, i18n.language)} <bdi className="muted">{p.sku}</bdi></button>)}
      {r.data?.count === 0 && <span className="small muted">{t('ret.noMatch')}</span>}</div>}</div>
}

function ImageRow({ product, onDone }: { product: Full; onDone: () => void }) {
  const { t } = useTranslation()
  const ref = useRef<HTMLInputElement>(null)
  const [url, setUrl] = useState(product.image_url)
  const [err, setErr] = useState<unknown>(null)
  const send = async (f: File) => {
    setErr(null)
    const body = new FormData(); body.append('file', f)
    try { setUrl((await upload<{ image_url: string }>(`/retail/products/${product.id}/image`, body)).image_url); onDone() } catch (e) { setErr(e) }
  }
  return <div className="row" style={{ marginBlock: 10 }}>{url && <img src={url} alt="" width={64} height={64} style={{ borderRadius: 10, objectFit: 'cover' }} />}
    <input ref={ref} type="file" accept="image/*" hidden onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ''; if (f) send(f) }} />
    <button type="button" className="btn sm" onClick={() => ref.current?.click()}>{url ? t('ret.changeImage') : t('ret.addImage')}</button><ErrorText error={err} /></div>
}

/** "S, M, L" style input: commas in either language. */
export const splitValues = (v: string) => [...new Set(v.split(/[,،\n]/).map((x) => x.trim()).filter(Boolean))]

function Variants({ product, edit, onDone }: { product: Full; edit: boolean; onDone: () => void }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { has } = useFeatures()
  const [rows, setRows] = useState(product.variants)
  const start = Object.entries(product.attributes).map(([k, v]) => ({ name: k, values: Array.isArray(v) ? v.join('، ') : '' }))
  const [axes, setAxes] = useState(start.length ? start : [{ name: t('ret.size'), values: '' }, { name: t('ret.color'), values: '' }])
  const [codes, setCodes] = useState(false)
  const { save, busy, error } = useSave<{ created: number; variants: RProduct[] }>([], (r) => { setRows(r.variants); onDone() })
  const used = axes.filter((a) => a.name.trim() && splitValues(a.values).length)
  const total = used.length ? used.reduce((n, a) => n * splitValues(a.values).length, 1) : 0
  return <fieldset className="card" style={{ marginBlock: 10 }}><legend><b>{t('ret.variantsTitle')}</b></legend>
    {edit && <>{axes.map((a, i) => <div className="row" key={i} style={{ marginBottom: 6 }}>
      <input className="input" style={{ width: 110 }} aria-label={t('ret.axis')} value={a.name} onChange={(e) => setAxes(axes.map((x, j) => (j === i ? { ...x, name: e.target.value } : x)))} />
      <input className="input" style={{ flex: 1 }} aria-label={t('ret.values')} placeholder={t('ret.valuesPh')} value={a.values} onChange={(e) => setAxes(axes.map((x, j) => (j === i ? { ...x, values: e.target.value } : x)))} /></div>)}
      <button type="button" className="btn sm" onClick={() => setAxes([...axes, { name: '', values: '' }])}><Icon name="plus" />{t('ret.addAxis')}</button>
      {has('barcode') && <label className="chk">{t('ret.withBarcodes')}<input type="checkbox" className="sw" checked={codes} onChange={(e) => setCodes(e.target.checked)} /></label>}
      <button type="button" className="btn primary sm" disabled={!total || busy} onClick={() => save({ path: `/retail/products/${product.id}/variants`, body: { axes: Object.fromEntries(used.map((a) => [a.name.trim(), splitValues(a.values)])), with_barcodes: codes } })}>
        {t('ret.makeVariants', { n: total })}</button></>}
    <ErrorText error={error} />
    {rows.length > 0 && <div className="tw" style={{ marginTop: 8 }}><table><thead><tr><th>{t('ret.variant')}</th><th>{t('inv2.sku')}</th><th>{t('ret.barcode')}</th><th className="n">{t('inv2.qty')}</th><th className="n">{t('inv2.salePrice')}</th></tr></thead>
      <tbody>{rows.map((v) => <tr key={v.id}><td>{Object.values(v.attributes).join(' / ')}</td><td className="num"><bdi>{v.sku}</bdi></td><td className="num"><bdi>{v.barcodes[0]?.code ?? '—'}</bdi></td>
        <td className="n num"><bdi>{v.stock}</bdi></td><td className="n money">{v.sale_price ? formatKWD(v.sale_price, lang) : '—'}</td></tr>)}</tbody></table></div>}</fieldset>
}

function History({ id }: { id: number }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const [open, setOpen] = useState(false)
  const q = useQuery({ queryKey: ['r-history', id], enabled: open, queryFn: () => api<{ field: string; old: string | null; new: string | null; by: string; at: string }[]>(`/retail/products/${id}/prices`) })
  const label = (f: string) => (f.startsWith('unit:') || f.startsWith('list:') ? f.slice(5) : t(`ret.field.${f}`))
  return <details onToggle={(e) => setOpen(e.currentTarget.open)}><summary>{t('ret.history')}</summary>
    {q.data?.length === 0 && <p className="small muted">{t('common.empty')}</p>}
    {!!q.data?.length && <div className="tw"><table><tbody>{q.data.map((h, i) => <tr key={i}><td className="small">{new Date(h.at).toLocaleString(lang === 'ar' ? 'ar-KW' : 'en-GB', { dateStyle: 'short', timeStyle: 'short', timeZone: 'Asia/Kuwait' })}</td>
      <td>{label(h.field)}</td><td className="money">{h.old ? formatKWD(h.old, lang) : '—'}</td><td className="money"><b>{h.new ? formatKWD(h.new, lang) : '—'}</b></td><td className="small muted">{h.by}</td></tr>)}</tbody></table></div>}</details>
}

type Change = { id: number; name_ar: string; old: string | null; new: string }
function BulkDialog({ onClose }: { onClose: () => void }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const toast = useToast()
  const cats = useCategories(), brands = useBrands()
  const { has } = useFeatures()
  const [f, setF] = useState({ category: '', brand: '', field: 'sale_price', mode: 'percent', value: '', rounding: '0.005' })
  const [prev, setPrev] = useState<{ count: number; changes: Change[] } | null>(null)
  const { save, busy, error } = useSave<{ applied: boolean; count: number; changes: Change[] }>([['r-products'], ['products']], (r) => { if (r.applied) { toast(t('ret.bulkDone', { n: r.count })); onClose() } else setPrev(r) })
  const send = (apply: boolean) => save({ path: '/retail/prices/bulk', body: { ...f, category: f.category ? Number(f.category) : null, brand: f.brand ? Number(f.brand) : null, apply } })
  const set = (k: keyof typeof f, v: string) => { setF({ ...f, [k]: v }); setPrev(null) }
  return <Dialog open title={t('ret.bulk')} onClose={onClose} busy={busy || (!f.category && !f.brand) || prev?.count === 0} onSubmit={() => send(!!prev)} submitLabel={prev ? t('ret.bulkApply', { n: prev.count }) : t('ret.bulkPreview')}>
    <div className="two"><label className="field">{t('ret.category')}<select className="input" value={f.category} onChange={(e) => set('category', e.target.value)}><option value="">—</option><CatOptions rows={cats.data ?? []} /></select></label>
      <label className="field">{t('ret.brand')}<select className="input" value={f.brand} onChange={(e) => set('brand', e.target.value)}><option value="">—</option>{brands.data?.map((b) => <option key={b.id} value={b.id}>{nameOf(b, lang)}</option>)}</select></label></div>
    <div className="two"><label className="field">{t('ret.which')}<select className="input" value={f.field} onChange={(e) => set('field', e.target.value)}>{['sale_price', ...(has('wholesale_pricing') ? ['wholesale_price'] : []), 'min_price'].map((x) => <option key={x} value={x}>{t(`ret.field.${x}`)}</option>)}</select></label>
      <label className="field">{t('ret.how')}<select className="input" value={f.mode} onChange={(e) => set('mode', e.target.value)}>{['percent', 'amount', 'set'].map((x) => <option key={x} value={x}>{t(`ret.mode.${x}`)}</option>)}</select></label></div>
    <div className="two"><label className="field">{t('ret.value')}<input className="input" dir="ltr" required placeholder={f.mode === 'percent' ? '10 / -5' : '0.100'} value={f.value} onChange={(e) => set('value', e.target.value)} /></label>
      <label className="field">{t('ret.rounding')}<select className="input" value={f.rounding} onChange={(e) => set('rounding', e.target.value)}>{['0.001', '0.005', '0.010', '0.050', '0.100'].map((x) => <option key={x} value={x}>{x}</option>)}</select></label></div>
    {prev && (prev.count ? <div className="tw" style={{ maxHeight: 260, overflow: 'auto' }}><table><tbody>{prev.changes.map((c) => <tr key={c.id}><td>{c.name_ar}</td><td className="n money muted">{c.old ? formatKWD(c.old, lang) : '—'}</td><td className="n money"><b>{formatKWD(c.new, lang)}</b></td></tr>)}</tbody></table></div>
      : <p className="muted">{t('ret.bulkNothing')}</p>)}
    <ErrorText error={error} />
  </Dialog>
}

// ---------- price lists ----------
type PList = { id: number; name: string; branch: number | null; customer_group: number | null; customer?: number | null; customer_name?: string; priority: number; valid_from: string | null; valid_to: string | null; is_active: boolean; item_count: number }
type PItem = { product: number | null; product_name: string; category: number | null; product_unit: number | null; min_qty: string; method: string; value: string | null }   // null: made from the cost, hidden from whoever may not see costs

function PriceLists({ edit }: { edit: boolean }) {
  const { t, i18n } = useTranslation()
  const { branches } = useBranch()
  const { has } = useFeatures()
  const groups = useQuery({ queryKey: ['r-groups'], enabled: has('customer_groups'), queryFn: () => api<Group[]>('/retail/customer-groups') })
  const q = useQuery({ queryKey: ['r-plists'], queryFn: () => api<PList[]>('/retail/price-lists') })
  const [open, setOpen] = useState<number | 'new' | null>(null)
  const nm = (rows: { id: number; name_ar: string; name_en?: string }[] | undefined, id: number | null, all: string) => { const x = rows?.find((r) => r.id === id); return x ? nameOf(x, i18n.language) : all }
  return <>
    <Head title={t('ret.priceLists')} sub={t('ret.priceListsSub')}>{edit && <button className="btn primary" onClick={() => setOpen('new')}><Icon name="plus" />{t('ret.newList')}</button>}</Head>
    <ErrorText error={q.error} />
    <div className="tw"><table><thead><tr><th>{t('common.name')}</th><th>{t('ret.forBranch')}</th><th>{t('ret.forGroup')}</th><th>{t('ret.period')}</th><th className="n">{t('ret.priority')}</th><th className="n">{t('ret.rules')}</th><th /></tr></thead>
      <tbody>{q.data?.map((x) => <tr key={x.id}><td><b>{x.name}</b>{!x.is_active && <> <span className="pill mute">{t('common.inactive')}</span></>}</td><td>{nm(branches, x.branch, t('ret.all'))}</td><td>{x.customer_name || nm(groups.data, x.customer_group, t('ret.all'))}</td>
        <td className="num small">{x.valid_from || x.valid_to ? <bdi>{x.valid_from ?? '…'} → {x.valid_to ?? '…'}</bdi> : t('ret.always')}</td><td className="n num">{x.priority}</td><td className="n num">{x.item_count}</td>
        <td><button className="btn sm" onClick={() => setOpen(x.id)}>{edit ? t('common.edit') : t('ret.view')}</button></td></tr>)}
        {q.data?.length === 0 && <tr><td colSpan={7} className="empty">{t('ret.noLists')}</td></tr>}</tbody></table></div>
    {open !== null && <PriceListDialog id={open === 'new' ? null : open} edit={edit} groups={groups.data ?? []} onClose={() => setOpen(null)} />}
  </>
}

function PriceListDialog({ id, edit, groups, onClose }: { id: number | null; edit: boolean; groups: Group[]; onClose: () => void }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language
  const toast = useToast()
  const { branches } = useBranch()
  const cats = useCategories()
  const hasGroups = useFeatures().has('customer_groups')
  const q = useQuery({ queryKey: ['r-plist', id], enabled: id !== null, staleTime: 0, gcTime: 0, queryFn: () => api<PList & { items: PItem[] }>(`/retail/price-lists/${id}`) })
  const [edited, setEdited] = useState<(Omit<PList, 'id' | 'item_count'> & { items: PItem[] }) | null>(null)
  const blank = { name: '', branch: null, customer_group: null, customer: null as number | null, customer_name: '', priority: 10, valid_from: null, valid_to: null, is_active: true, items: [] as PItem[] }
  const f = edited ?? (id === null ? blank : q.data)
  const { save, busy, error } = useSave<unknown>([['r-plists']], () => { toast(t('common.saved')); onClose() })
  if (!f) return <Dialog open title={t('common.loading')} onClose={onClose}><ErrorText error={q.error} /></Dialog>
  const set = (p: Partial<typeof blank> | Partial<PList>) => setEdited({ ...f, ...p } as typeof edited)
  const item = (i: number, p: Partial<PItem>) => set({ items: f.items.map((x, j) => (j === i ? { ...x, ...p } : x)) })
  const body = { name: f.name, branch: f.branch, customer_group: f.customer ? null : f.customer_group, ...(f.customer !== undefined ? { customer: f.customer } : {}), priority: f.priority, valid_from: f.valid_from || null, valid_to: f.valid_to || null, is_active: f.is_active,
    items: f.items.map((x) => ({ product: x.product, category: x.category, product_unit: x.product_unit, min_qty: x.min_qty || '0', method: x.method, value: x.value })) }
  return <Dialog open wide title={f.name || t('ret.newList')} onClose={onClose} busy={busy} onSubmit={edit ? () => save({ path: id ? `/retail/price-lists/${id}` : '/retail/price-lists', method: id ? 'PATCH' : 'POST', body }) : undefined}>
    <div className="two"><label className="field">{t('common.name')}<input className="input" required value={f.name} onChange={(e) => set({ name: e.target.value })} /></label>
      <label className="field">{t('ret.priority')}<input className="input" type="number" min={0} max={1000} value={f.priority} onChange={(e) => set({ priority: Number(e.target.value) })} /></label></div>
    <div className="two"><label className="field">{t('ret.forBranch')}<select className="input" value={f.branch ?? ''} onChange={(e) => set({ branch: e.target.value ? Number(e.target.value) : null })}><option value="">{t('ret.all')}</option>{branches.map((b) => <option key={b.id} value={b.id}>{nameOf(b, lang)}</option>)}</select></label>
      <label className="field">{t('ret.forGroup')}<select className="input" value={f.customer_group ?? ''} onChange={(e) => set({ customer_group: e.target.value ? Number(e.target.value) : null })}><option value="">{t('ret.all')}</option>{groups.map((g) => <option key={g.id} value={g.id}>{nameOf(g, lang)}</option>)}</select></label></div>
    {hasGroups && <div className="field">{t('crm.forCustomer')}{f.customer ? <div className="row"><b className="grow">{f.customer_name}</b>{edit && <button type="button" className="btn ghost sm" aria-label={t('common.remove')} onClick={() => set({ customer: null, customer_name: '' })}><Icon name="close" /></button>}</div>
      : edit && <CustomerBox customer={null} inputId="plist-customer" onChange={(c) => c && set({ customer: c.id, customer_name: c.full_name, customer_group: null })} />}</div>}
    <div className="two"><label className="field">{t('ret.from')}<input className="input" type="date" value={f.valid_from ?? ''} onChange={(e) => set({ valid_from: e.target.value })} /></label>
      <label className="field">{t('ret.to')}<input className="input" type="date" value={f.valid_to ?? ''} onChange={(e) => set({ valid_to: e.target.value })} /></label></div>
    <label className="chk">{t('common.active')}<input type="checkbox" className="sw" checked={f.is_active} onChange={(e) => set({ is_active: e.target.checked })} /></label>
    <div className="tw"><table><thead><tr><th>{t('ret.appliesTo')}</th><th>{t('ret.minQty')}</th><th>{t('ret.how')}</th><th>{t('ret.value')}</th><th /></tr></thead><tbody>
      {f.items.map((x, i) => <tr key={i}><td>{x.product ? x.product_name : <select className="input" aria-label={t('ret.category')} value={x.category ?? ''} onChange={(e) => item(i, { category: e.target.value ? Number(e.target.value) : null })}><option value="">{t('ret.everything')}</option><CatOptions rows={cats.data ?? []} /></select>}</td>
        <td><input className="input" style={{ width: 80 }} dir="ltr" inputMode="decimal" aria-label={t('ret.minQty')} value={x.min_qty} onChange={(e) => item(i, { min_qty: e.target.value })} /></td>
        <td><select className="input" aria-label={t('ret.how')} value={x.method} onChange={(e) => item(i, { method: e.target.value, value: x.value ?? '' })}>{[...(x.product ? ['fixed'] : []), 'percent', 'markup', 'margin'].map((m) => <option key={m} value={m}>{t(`ret.method.${m}`)}</option>)}</select></td>
        <td><input className="input" style={{ width: 100 }} dir="ltr" inputMode="decimal" required={x.value !== null} placeholder={x.value === null ? '•••' : undefined} aria-label={t('ret.value')} value={x.value ?? ''} onChange={(e) => item(i, { value: e.target.value })} /></td>
        <td>{edit && <button type="button" className="btn ghost sm" aria-label={t('common.remove')} onClick={() => set({ items: f.items.filter((_, j) => j !== i) })}><Icon name="close" /></button>}</td></tr>)}
      {f.items.length === 0 && <tr><td colSpan={5} className="empty">{t('ret.noRules')}</td></tr>}</tbody></table></div>
    {edit && <div style={{ marginTop: 8 }}><ProductSearch placeholder={t('ret.addProductRule')} onPick={(p) => set({ items: [...f.items, { product: p.id, product_name: nameOf(p, lang), category: null, product_unit: null, min_qty: '0', method: 'fixed', value: p.sale_price ?? '' }] })} />
      <button type="button" className="btn sm" style={{ marginTop: 6 }} onClick={() => set({ items: [...f.items, { product: null, product_name: '', category: null, product_unit: null, min_qty: '0', method: 'percent', value: '' }] })}><Icon name="plus" />{t('ret.addCategoryRule')}</button></div>}
    <ErrorText error={error} />
  </Dialog>
}

// ---------- the shop's own lists ----------
type Row = { id: number; name_ar?: string; name_en?: string; is_active: boolean; [k: string]: unknown }
type Field = { key: string; label: string; kind?: 'text' | 'num' | 'bool' | 'parent' | 'holds' | 'opt'; req?: boolean; show?: boolean }

/** Who gets which prices and credit: a matter of customers, so it stays beside the price lists. */
function Groups() {
  const { t } = useTranslation()
  const { has } = useFeatures()
  const { can } = useAuth()
  const ar: Field = { key: 'name_ar', label: t('common.nameAr'), req: true }, en: Field = { key: 'name_en', label: t('common.nameEn') }
  return <SmallList path="customer-groups" qk="r-groups" title={t('ret.groups')} edit={can('customers.manage')} fields={[ar, en, ...(has('wholesale_pricing') ? [{ key: 'wholesale', label: t('ret.groupWholesale'), kind: 'bool', show: true } as Field] : []), ...(has('credit_limits') && can('customers.credit') ? [{ key: 'credit_limit', label: t('crm.limit'), kind: 'opt', show: true }, { key: 'payment_days', label: t('crm.days'), kind: 'opt', show: true }] as Field[] : [])]} />
}

export function Lists({ edit }: { edit: boolean }) {
  const { t } = useTranslation()
  const { has } = useFeatures()
  const ar: Field = { key: 'name_ar', label: t('common.nameAr'), req: true }, en: Field = { key: 'name_en', label: t('common.nameEn') }
  return <div style={{ display: 'grid', gap: 18, gridTemplateColumns: 'minmax(0,1fr)' }}>
    <SmallList path="categories" qk="r-cats" title={t('ret.categories')} edit={edit} fields={[ar, en, { key: 'parent', label: t('ret.parent'), kind: 'parent' }]} />
    <SmallList path="brands" qk="r-brands" title={t('ret.brands')} edit={edit} fields={[ar, en, { key: 'manufacturer', label: t('ret.manufacturer'), show: true }]} />
    <SmallList path="units" qk="r-units" title={t('ret.units')} edit={edit} standard fields={[{ key: 'code', label: t('ret.code'), req: true, show: true }, ar, en, { key: 'size', label: t('ret.unitSize'), kind: 'opt', show: true }, { key: 'decimals', label: t('ret.decimals'), kind: 'num', show: true }]} help={t('ret.unitSizeHelp')} />
    {has('weighed_products') && <SmallList path="scale-formats" qk="r-scales" title={t('ret.scales')} help={t('ret.scalesHelp')} edit={edit} fields={[{ key: 'prefix', label: t('ret.prefix'), req: true, show: true }, { key: 'item_digits', label: t('ret.itemDigits'), kind: 'num', show: true },
      { key: 'holds', label: t('ret.holds'), kind: 'holds', show: true }, { key: 'value_digits', label: t('ret.valueDigits'), kind: 'num', show: true }, { key: 'value_decimals', label: t('ret.valueDecimals'), kind: 'num', show: true }]} />}
  </div>
}

function SmallList({ path, qk, title, help, fields, edit, standard }: { path: string; qk: string; title: string; help?: string; fields: Field[]; edit: boolean; standard?: boolean }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language
  const q = useQuery({ queryKey: [qk], queryFn: () => api<Row[]>(`/retail/${path}`) })
  const [f, setF] = useState<Record<string, unknown> | null>(null)
  const { save, busy, error, reset } = useSave<unknown>([[qk]], () => setF(null))
  const DEF: Record<string, unknown> = path === 'scale-formats' ? { prefix: '20', item_digits: 5, holds: 'weight', value_digits: 5, value_decimals: 3 } : path === 'units' ? { decimals: 0 } : {}
  const rows = path === 'categories' ? catTree((q.data ?? []) as unknown as RCategory[]) as unknown as (Row & { depth: number })[] : (q.data ?? []) as (Row & { depth?: number })[]
  const cell = (r: Row, x: Field) => (x.kind === 'bool' ? (r[x.key] ? t('common.yes') : '—') : x.kind === 'holds' ? t(`ret.holdsKind.${r[x.key]}`) : x.key === 'size' ? (r.size == null ? '—' : String(Number(r.size))) : x.kind === 'opt' ? String(r[x.key] ?? '—') : String(r[x.key] || (r[x.key] === 0 ? 0 : '—')))
  const shown = fields.filter((x) => x.show)
  return <section className="card"><div className="head"><div><h2>{title}</h2>{help && <div className="small muted">{help}</div>}</div>{edit && <div className="row">
    {standard && <button className="btn sm" disabled={busy} onClick={() => save({ path: '/retail/units/standard' })}>{t('ret.standardUnits')}</button>}
    <button className="btn sm" onClick={() => { reset(); setF({ ...DEF, is_active: true }) }}><Icon name="plus" />{t('ret.add')}</button></div>}</div>
    <ErrorText error={q.error ?? (f ? null : error)} />
    <div className="tw"><table><thead><tr>{path !== 'scale-formats' && <th>{t('common.name')}</th>}{shown.map((x) => <th key={x.key}>{x.label}</th>)}<th /></tr></thead><tbody>
      {rows.map((r) => <tr key={r.id}>{path !== 'scale-formats' && <td style={{ paddingInlineStart: 12 + (r.depth ?? 0) * 22 }}>{nameOf({ name_ar: r.name_ar ?? '', name_en: r.name_en }, lang)}{!r.is_active && <> <span className="pill mute">{t('common.inactive')}</span></>}</td>}
        {shown.map((x) => <td key={x.key}><bdi>{cell(r, x)}</bdi></td>)}<td>{edit && <button className="btn sm" onClick={() => { reset(); setF(r) }}>{t('common.edit')}</button>}</td></tr>)}
      {q.data?.length === 0 && <tr><td colSpan={shown.length + 2} className="empty">{t('common.empty')}</td></tr>}</tbody></table></div>
    <Dialog open={!!f} title={title} onClose={() => setF(null)} busy={busy} onSubmit={() => {
      const body = Object.fromEntries([...fields.map((x) => x.key), 'is_active'].filter((k) => f![k] !== undefined).map((k) => [k, f![k]]))
      save({ path: `/retail/${path}${f!.id ? `/${f!.id}` : ''}`, method: f!.id ? 'PATCH' : 'POST', body }) }}>
      {f && <>{fields.map((x) => x.kind === 'bool' ? <label className="chk" key={x.key}>{x.label}<input type="checkbox" className="sw" checked={!!f[x.key]} onChange={(e) => setF({ ...f, [x.key]: e.target.checked })} /></label>
        : <label className="field" key={x.key}>{x.label}{x.kind === 'parent' ? <select className="input" value={String(f.parent ?? '')} onChange={(e) => setF({ ...f, parent: e.target.value ? Number(e.target.value) : null })}><option value="">—</option><CatOptions rows={((q.data ?? []) as unknown as RCategory[]).filter((c) => c.id !== f.id)} /></select>
          : x.kind === 'holds' ? <select className="input" value={String(f.holds)} onChange={(e) => setF({ ...f, holds: e.target.value })}>{['weight', 'price'].map((h) => <option key={h} value={h}>{t(`ret.holdsKind.${h}`)}</option>)}</select>
            : <input className="input" type={x.kind === 'num' ? 'number' : 'text'} min={0} required={x.req} value={String(f[x.key] ?? '')} onChange={(e) => setF({ ...f, [x.key]: x.kind === 'num' ? Number(e.target.value) : x.kind === 'opt' ? e.target.value || null : e.target.value })} />}</label>)}
        <label className="chk">{t('common.active')}<input type="checkbox" className="sw" checked={!!f.is_active} onChange={(e) => setF({ ...f, is_active: e.target.checked })} /></label><ErrorText error={error} /></>}
    </Dialog></section>
}
