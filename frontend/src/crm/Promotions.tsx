/** Offers at the till: what is given, on what, when, to whom, and how many times. The server decides which offer a cart gets. */
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import { useAuth } from '../auth'
import { useBranch } from '../branch'
import { ErrorText } from '../components/ErrorText'
import { useSave } from '../components/hooks'
import { Dialog, Head, Icon, nameOf, useToast } from '../components/ui'
import { useFeatures } from '../features'
import { formatKWD } from '../money'
import { catTree, ProductSearch, useBrands, useCategories } from '../pages/Products'

const KINDS = ['percent', 'amount', 'price', 'buy_get', 'mix', 'bundle', 'basket_percent', 'basket_amount'] as const
type Kind = typeof KINDS[number]
type Role = 'in' | 'get' | 'out'
type Item = { role: Role; product: number | null; category: number | null; brand: number | null; qty: number; name_ar: string; name_en?: string }
type Promo = { id: number; name_ar: string; name_en: string; kind: Kind; value: string; buy_qty: number; get_qty: number; min_qty: string; min_total: string; max_times: number | null; max_discount: string | null
  max_uses: number | null; max_uses_per_customer: number | null; budget: string | null; branches: number[]; customer_groups: number[]; valid_from: string | null; valid_to: string | null; weekdays: number[]
  time_from: string | null; time_to: string | null; priority: number; combine: boolean; with_coupon: boolean; on_special_price: boolean; below_minimum: boolean; needs_code: boolean; is_active: boolean; items: Item[]; used: number; given: string }
type Form = Omit<Promo, 'id' | 'used' | 'given'> & { id?: number }
type Named = { id: number; name_ar: string; name_en?: string }

const today = () => new Date().toLocaleDateString('en-CA', { timeZone: 'Asia/Kuwait' })
const BLANK: Form = { name_ar: '', name_en: '', kind: 'percent', value: '10', buy_qty: 2, get_qty: 1, min_qty: '0', min_total: '0', max_times: null, max_discount: null, max_uses: null, max_uses_per_customer: null, budget: null,
  branches: [], customer_groups: [], valid_from: null, valid_to: null, weekdays: [], time_from: null, time_to: null, priority: 10, combine: false, with_coupon: true, on_special_price: true, below_minimum: false, needs_code: false, is_active: true, items: [] }
const isPercent = (k: Kind) => ['percent', 'buy_get', 'basket_percent'].includes(k)
const isBasket = (k: Kind) => k.startsWith('basket')
/** Monday is 0, as the server counts them; the week is shown from Saturday. */
const WEEK = [5, 6, 0, 1, 2, 3, 4]
const dayName = (d: number, lang: string) => new Date(Date.UTC(2024, 0, 1 + d)).toLocaleDateString(lang === 'ar' ? 'ar-KW' : 'en-GB', { weekday: 'short', timeZone: 'UTC' })

export default function Promotions() {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { can } = useAuth()
  const edit = can('marketing.manage')
  const q = useQuery({ queryKey: ['promotions'], queryFn: () => api<Promo[]>('/promotions') })
  const [form, setForm] = useState<Form | null>(null)
  const [codes, setCodes] = useState<Promo | null>(null)
  const [uses, setUses] = useState<Promo | null>(null)
  const what = (p: Promo) => {
    const v = isPercent(p.kind) ? `${Number(p.value)}%` : formatKWD(p.value, lang)
    return t(`promo.say.${p.kind}`, { v, b: p.buy_qty, g: p.get_qty })
  }
  const state = (p: Promo) => !p.is_active ? ['mute', 'off'] : p.valid_to && p.valid_to < today() ? ['mute', 'over'] : p.valid_from && p.valid_from > today() ? ['info', 'soon']
    : (p.max_uses !== null && p.used >= p.max_uses) || (p.budget !== null && Number(p.given) >= Number(p.budget)) ? ['warn', 'spent'] : ['good', 'on']
  return <>
    <Head title={t('promo.title')} sub={t('promo.sub')}>{edit && <button className="btn primary" onClick={() => setForm({ ...BLANK })}><Icon name="plus" />{t('promo.add')}</button>}</Head>
    <ErrorText error={q.error} />
    <div className="tw"><table><thead><tr><th>{t('common.name')}</th><th>{t('promo.gives')}</th><th>{t('promo.when')}</th><th className="n">{t('promo.used')}</th><th className="n">{t('promo.given')}</th><th>{t('org.status')}</th><th /></tr></thead>
      <tbody>{q.data?.map((p) => { const s = state(p); return <tr key={p.id}>
        <td><b>{nameOf(p, lang)}</b>{p.needs_code && <> <span className="pill info">{t('promo.needsCodeShort')}</span></>}</td>
        <td>{what(p)}<div className="cap muted">{p.items.filter((i) => i.role !== 'out').slice(0, 3).map((i) => nameOf(i, lang)).join('، ') || t('promo.everything')}{p.items.filter((i) => i.role !== 'out').length > 3 && '…'}</div></td>
        <td className="small">{p.valid_from || p.valid_to ? <bdi>{p.valid_from ?? '…'} → {p.valid_to ?? '…'}</bdi> : t('ret.always')}{p.time_from && <div className="cap muted"><bdi>{p.time_from.slice(0, 5)}–{p.time_to?.slice(0, 5)}</bdi></div>}{p.weekdays.length > 0 && <div className="cap muted">{WEEK.filter((d) => p.weekdays.includes(d)).map((d) => dayName(d, lang)).join('، ')}</div>}</td>
        <td className="n num">{p.used}{p.max_uses !== null && ` / ${p.max_uses}`}</td><td className="n money">{formatKWD(p.given, lang)}{p.budget !== null && <div className="cap muted">/ {formatKWD(p.budget, lang)}</div>}</td>
        <td><span className={`pill ${s[0]}`}>{t(`promo.st.${s[1]}`)}</span></td>
        <td>{edit && <div className="row" style={{ flexWrap: 'nowrap' }}><button className="btn sm" onClick={() => setForm({ ...p })}>{t('common.edit')}</button>
          {p.needs_code && <button className="btn sm" onClick={() => setCodes(p)}>{t('promo.codes')}</button>}{p.used !== 0 && <button className="btn sm ghost" onClick={() => setUses(p)}>{t('promo.uses')}</button>}</div>}</td></tr> })}
        {q.data?.length === 0 && <tr><td colSpan={7} className="empty">{t('promo.none')}</td></tr>}{q.isPending && <tr><td colSpan={7} className="empty">{t('common.loading')}</td></tr>}</tbody></table></div>
    {form && <Editor start={form} onClose={() => setForm(null)} />}
    {codes && <Codes promo={codes} onClose={() => setCodes(null)} />}
    {uses && <Uses promo={uses} onClose={() => setUses(null)} />}
  </>
}

/** Products, categories or brands the offer is about. */
function Targets({ role, items, onChange, qty }: { role: Role; items: Item[]; onChange: (i: Item[]) => void; qty?: boolean }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language
  const cats = useCategories(), brands = useBrands()
  const mine = items.filter((i) => i.role === role)
  const add = (x: Partial<Item> & Named, key: 'product' | 'category' | 'brand') => { if (!mine.some((i) => i[key] === x.id)) onChange([...items, { role, product: null, category: null, brand: null, qty: 1, name_ar: x.name_ar, name_en: x.name_en, [key]: x.id }]) }
  return <div className="field">{t(`promo.role.${role}`)}
    {mine.map((i, n) => <div className="row" key={n} style={{ flexWrap: 'nowrap', marginBottom: 4 }}><span className="pill mute">{t(`promo.t.${i.product ? 'product' : i.category ? 'category' : 'brand'}`)}</span><span className="grow">{nameOf(i, lang)}</span>
      {qty && <input className="input mini" type="number" min={1} max={999} aria-label={t('pos.qty')} value={i.qty} onChange={(e) => onChange(items.map((x) => (x === i ? { ...x, qty: Number(e.target.value) || 1 } : x)))} />}
      <button type="button" className="btn ghost sm" aria-label={t('common.remove')} onClick={() => onChange(items.filter((x) => x !== i))}><Icon name="close" /></button></div>)}
    <ProductSearch placeholder={t('promo.addProduct')} onPick={(p) => add(p, 'product')} />
    <div className="two" style={{ marginTop: 6 }}><select className="input" aria-label={t('promo.addCategory')} value="" onChange={(e) => { const c = cats.data?.find((x) => x.id === Number(e.target.value)); if (c) add(c, 'category') }}><option value="">{t('promo.addCategory')}</option>
      {catTree(cats.data ?? []).filter((c) => c.is_active).map((c) => <option key={c.id} value={c.id}>{'— '.repeat(c.depth)}{nameOf(c, lang)}</option>)}</select>
      <select className="input" aria-label={t('promo.addBrand')} value="" onChange={(e) => { const b = brands.data?.find((x) => x.id === Number(e.target.value)); if (b) add(b, 'brand') }}><option value="">{t('promo.addBrand')}</option>
        {brands.data?.filter((b) => b.is_active).map((b) => <option key={b.id} value={b.id}>{nameOf(b, lang)}</option>)}</select></div></div>
}

function Editor({ start, onClose }: { start: Form; onClose: () => void }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language
  const toast = useToast()
  const { branches } = useBranch()
  const { has } = useFeatures()
  const { can } = useAuth()
  const groups = useQuery({ queryKey: ['r-groups'], enabled: has('customer_groups') && can('customers.view'), queryFn: () => api<Named[]>('/retail/customer-groups') })
  const [f, setF] = useState<Form>(start)
  const { save, busy, error } = useSave<unknown>([['promotions']], () => { toast(t('common.saved')); onClose() })
  const del = useSave<unknown>([['promotions']], onClose)
  const set = (p: Partial<Form>) => setF((x) => ({ ...x, ...p }))
  const flip = (list: number[], id: number) => (list.includes(id) ? list.filter((x) => x !== id) : [...list, id])
  const num = (key: 'max_uses' | 'max_uses_per_customer' | 'max_times', label: string) => <label className="field">{label}<input className="input" type="number" min={1} placeholder="∞" value={f[key] ?? ''} onChange={(e) => set({ [key]: e.target.value ? Number(e.target.value) : null })} /></label>
  const kd = (key: 'budget' | 'max_discount', label: string) => <label className="field">{label}<input className="input" dir="ltr" inputMode="decimal" placeholder="∞" value={f[key] ?? ''} onChange={(e) => set({ [key]: e.target.value || null })} /></label>
  const yes = (key: 'combine' | 'with_coupon' | 'on_special_price' | 'below_minimum' | 'needs_code' | 'is_active', label: string, help?: string) =>
    <label className="chk"><span>{label}{help && <small>{help}</small>}</span><input type="checkbox" className="sw" checked={f[key]} onChange={(e) => set({ [key]: e.target.checked })} /></label>
  const submit = () => {
    const { id, items, ...rest } = f
    const roles: Role[] = f.kind === 'buy_get' ? ['in', 'get', 'out'] : ['in', 'out']
    save({ path: id ? `/promotions/${id}` : '/promotions', method: id ? 'PATCH' : 'POST', body: { ...rest, min_qty: f.min_qty || '0', min_total: f.min_total || '0', valid_from: f.valid_from || null, valid_to: f.valid_to || null, time_from: f.time_from || null, time_to: f.time_to || null,
      items: items.filter((i) => roles.includes(i.role)).map(({ role, product, category, brand, qty }) => ({ role, product, category, brand, qty })) } })
  }
  return <Dialog open wide title={f.id ? f.name_ar : t('promo.add')} onClose={onClose} onSubmit={submit} busy={busy}>
    <div className="two"><label className="field">{t('common.nameAr')}<input className="input" required maxLength={120} value={f.name_ar} onChange={(e) => set({ name_ar: e.target.value })} /></label>
      <label className="field">{t('common.nameEn')}<input className="input" dir="ltr" maxLength={120} value={f.name_en} onChange={(e) => set({ name_en: e.target.value })} /></label></div>
    <div className="two"><label className="field">{t('promo.kind')}<select className="input" value={f.kind} onChange={(e) => set({ kind: e.target.value as Kind })}>{KINDS.map((k) => <option key={k} value={k}>{t(`promo.k.${k}`)}</option>)}</select></label>
      <label className="field">{t(`promo.v.${f.kind}`)}<input className="input" dir="ltr" inputMode="decimal" required value={f.value} onChange={(e) => set({ value: e.target.value })} /></label></div>
    <div className="small muted">{t(`promo.help.${f.kind}`)}</div>
    {(f.kind === 'buy_get' || f.kind === 'mix') && <div className="two"><label className="field">{t(f.kind === 'mix' ? 'promo.mixQty' : 'promo.buyQty')}<input className="input" type="number" min={f.kind === 'mix' ? 2 : 1} value={f.buy_qty} onChange={(e) => set({ buy_qty: Number(e.target.value) })} /></label>
      {f.kind === 'buy_get' && <label className="field">{t('promo.getQty')}<input className="input" type="number" min={1} value={f.get_qty} onChange={(e) => set({ get_qty: Number(e.target.value) })} /></label>}</div>}
    <Targets role="in" items={f.items} qty={f.kind === 'bundle'} onChange={(items) => set({ items })} />
    {f.kind === 'buy_get' && <Targets role="get" items={f.items} onChange={(items) => set({ items })} />}
    <h3>{t('promo.when')}</h3>
    <div className="two"><label className="field">{t('ret.from')}<input className="input" type="date" value={f.valid_from ?? ''} onChange={(e) => set({ valid_from: e.target.value })} /></label>
      <label className="field">{t('ret.to')}<input className="input" type="date" value={f.valid_to ?? ''} onChange={(e) => set({ valid_to: e.target.value })} /></label></div>
    <div className="two"><label className="field">{t('promo.hourFrom')}<input className="input" type="time" value={f.time_from?.slice(0, 5) ?? ''} onChange={(e) => set({ time_from: e.target.value })} /></label>
      <label className="field">{t('promo.hourTo')}<input className="input" type="time" value={f.time_to?.slice(0, 5) ?? ''} onChange={(e) => set({ time_to: e.target.value })} /></label></div>
    <div className="field">{t('promo.days')}<div className="row">{WEEK.map((d) => <button type="button" key={d} aria-pressed={f.weekdays.includes(d)} className={`btn sm ${f.weekdays.includes(d) ? 'primary' : ''}`} onClick={() => set({ weekdays: flip(f.weekdays, d) })}>{dayName(d, lang)}</button>)}</div><small className="muted">{t('promo.noneAll')}</small></div>
    {branches.length > 1 && <div className="field">{t('promo.branches')}<div className="row">{branches.map((b) => <button type="button" key={b.id} aria-pressed={f.branches.includes(b.id)} className={`btn sm ${f.branches.includes(b.id) ? 'primary' : ''}`} onClick={() => set({ branches: flip(f.branches, b.id) })}>{nameOf(b, lang)}</button>)}</div><small className="muted">{t('promo.noneAll')}</small></div>}
    {!!groups.data?.length && <div className="field">{t('promo.groups')}<div className="row">{groups.data.map((g) => <button type="button" key={g.id} aria-pressed={f.customer_groups.includes(g.id)} className={`btn sm ${f.customer_groups.includes(g.id) ? 'primary' : ''}`} onClick={() => set({ customer_groups: flip(f.customer_groups, g.id) })}>{nameOf(g, lang)}</button>)}</div><small className="muted">{t('promo.noneAll')}</small></div>}
    <details><summary className="small">{t('promo.limits')}</summary>
      <div className="two" style={{ marginTop: 8 }}>{num('max_uses', t('promo.maxUses'))}{num('max_uses_per_customer', t('promo.perCustomer'))}</div>
      <div className="two">{kd('budget', t('promo.budget'))}{kd('max_discount', t('promo.maxDiscount'))}</div>
      <div className="two">{num('max_times', t('promo.maxTimes'))}<label className="field">{t('promo.minTotal')}<input className="input" dir="ltr" inputMode="decimal" value={f.min_total} onChange={(e) => set({ min_total: e.target.value })} /></label></div>
      <div className="two">{!isBasket(f.kind) && <label className="field">{t('promo.minQty')}<input className="input" dir="ltr" inputMode="decimal" value={f.min_qty} onChange={(e) => set({ min_qty: e.target.value })} /></label>}
        <label className="field">{t('ret.priority')}<input className="input" type="number" min={0} max={1000} value={f.priority} onChange={(e) => set({ priority: Number(e.target.value) })} /><small className="muted">{t('promo.priorityHelp')}</small></label></div>
      <Targets role="out" items={f.items} onChange={(items) => set({ items })} />
      {yes('combine', t('promo.combine'), t('promo.combineHelp'))}{yes('with_coupon', t('promo.withCoupon'))}{yes('on_special_price', t('promo.onSpecial'))}{yes('below_minimum', t('promo.belowMin'), t('promo.belowMinHelp'))}{yes('needs_code', t('promo.needsCode'), t('promo.needsCodeHelp'))}</details>
    {yes('is_active', t('common.active'))}
    <ErrorText error={error || del.error} />
    {f.id && <button type="button" className="btn ghost sm danger" disabled={del.busy} onClick={() => del.save({ path: `/promotions/${f.id}`, method: 'DELETE' })}>{t('common.delete')}</button>}
  </Dialog>
}

type Code = { id: number; code: string; used_count: number; max_uses: number | null; valid_from: string; valid_to: string; is_active: boolean }
function Codes({ promo, onClose }: { promo: Promo; onClose: () => void }) {
  const { t, i18n } = useTranslation()
  const toast = useToast()
  const q = useQuery({ queryKey: ['promo-codes', promo.id], queryFn: () => api<Code[]>(`/promotions/${promo.id}/codes`) })
  const [f, setF] = useState({ count: '100', prefix: '', max_uses: '1', valid_from: today(), valid_to: promo.valid_to ?? today() })
  const { save, busy, error } = useSave<{ codes: string[] }>([['promo-codes', promo.id]], (r) => toast(t('promo.made', { n: r.codes.length })))
  const copy = () => navigator.clipboard?.writeText((q.data ?? []).filter((c) => c.is_active && (c.max_uses === null || c.used_count < c.max_uses)).map((c) => c.code).join('\n')).then(() => toast(t('usr.copied')))
  return <Dialog open wide title={`${t('promo.codes')} · ${nameOf(promo, i18n.language)}`} onClose={onClose} busy={busy} submitLabel={t('promo.make')}
    onSubmit={() => save({ path: `/promotions/${promo.id}/codes`, body: { ...f, count: Number(f.count), max_uses: f.max_uses ? Number(f.max_uses) : null } })}>
    <div className="two"><label className="field">{t('promo.howMany')}<input className="input" type="number" min={1} max={1000} required value={f.count} onChange={(e) => setF({ ...f, count: e.target.value })} /></label>
      <label className="field">{t('promo.prefix')}<input className="input" dir="ltr" maxLength={8} pattern="[A-Za-z0-9]*" value={f.prefix} onChange={(e) => setF({ ...f, prefix: e.target.value.toUpperCase() })} /></label></div>
    <label className="field">{t('promo.codeUses')}<input className="input" type="number" min={1} placeholder="∞" value={f.max_uses} onChange={(e) => setF({ ...f, max_uses: e.target.value })} /></label>
    <div className="two"><label className="field">{t('ret.from')}<input className="input" type="date" required value={f.valid_from} onChange={(e) => setF({ ...f, valid_from: e.target.value })} /></label>
      <label className="field">{t('ret.to')}<input className="input" type="date" required value={f.valid_to} onChange={(e) => setF({ ...f, valid_to: e.target.value })} /></label></div>
    <ErrorText error={error || q.error} />
    {!!q.data?.length && <><div className="row sb"><span className="small muted">{t('promo.codeCount', { n: q.data.length, u: q.data.filter((c) => c.used_count > 0).length })}</span><button type="button" className="btn sm" onClick={copy}><Icon name="copy" />{t('promo.copyUnused')}</button></div>
      <div className="row" style={{ maxHeight: 220, overflow: 'auto' }}>{q.data.slice(0, 200).map((c) => <span key={c.id} className={`pill ${c.used_count ? 'mute' : 'info'}`}><bdi>{c.code}</bdi></span>)}</div></>}
  </Dialog>
}

type Use = { id: number; invoice: string; invoice_id: number; credit_note: string; customer: string; uses: number; discount: string; at: string }
function Uses({ promo, onClose }: { promo: Promo; onClose: () => void }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const [page, setPage] = useState(1)
  const q = useQuery({ queryKey: ['promo-uses', promo.id, page], queryFn: () => api<{ results: Use[]; count: number }>(`/promotions/${promo.id}/uses?page=${page}`) })
  return <Dialog open wide title={`${t('promo.uses')} · ${nameOf(promo, lang)}`} onClose={onClose}><ErrorText error={q.error} />
    <div className="tw"><table><thead><tr><th>{t('inv.number')}</th><th>{t('cust.name')}</th><th className="n">{t('pos.discount')}</th></tr></thead><tbody>
      {q.data?.results.map((u) => <tr key={u.id}><td><bdi>{u.credit_note || u.invoice}</bdi>{u.credit_note && <> <span className="pill warn">{t('inv.returned')}</span></>}</td><td>{u.customer || '—'}</td><td className="n money">{formatKWD(u.discount, lang)}</td></tr>)}</tbody></table></div>
    <div className="row"><button type="button" className="btn sm" disabled={page === 1} onClick={() => setPage(page - 1)}>{t('common.back')}</button><span className="grow" /><button type="button" className="btn sm" disabled={!q.data || q.data.results.length === 0 || page * q.data.results.length >= q.data.count} onClick={() => setPage(page + 1)}>{t('promo.more')}</button></div></Dialog>
}

type Rule = { product: number | null; category: number | null; brand: number | null; multiplier: string; name_ar: string }
/** Goods whose points are multiplied, or give none (×0). */
export function EarnRules({ edit }: { edit: boolean }) {
  const { t, i18n } = useTranslation()
  const toast = useToast()
  const q = useQuery({ queryKey: ['earn-rules'], queryFn: () => api<Rule[]>('/loyalty/earn-rules') })
  const cats = useCategories()
  const [edited, setEdited] = useState<Rule[] | null>(null)
  const rows = edited ?? q.data ?? []
  const { save, busy, error } = useSave<Rule[]>([['earn-rules']], () => { setEdited(null); toast(t('common.saved')) })
  const add = (key: 'product' | 'category', x: Named) => { if (!rows.some((r) => r[key] === x.id)) setEdited([...rows, { product: null, category: null, brand: null, multiplier: '2', name_ar: nameOf(x, i18n.language), [key]: x.id }]) }
  return <div className="card" style={{ maxWidth: 560, marginTop: 14 }}><h3>{t('promo.earnTitle')}</h3><div className="small muted" style={{ marginBottom: 8 }}>{t('promo.earnHelp')}</div>
    {rows.map((r, i) => <div className="row" key={i} style={{ flexWrap: 'nowrap', marginBottom: 4 }}><span className="grow">{r.name_ar}</span><span>×</span><input className="input mini" dir="ltr" inputMode="decimal" disabled={!edit} aria-label={t('mkt.tierMul')} value={r.multiplier} onChange={(e) => setEdited(rows.map((x, j) => (j === i ? { ...x, multiplier: e.target.value } : x)))} />
      {edit && <button type="button" className="btn ghost sm" aria-label={t('common.remove')} onClick={() => setEdited(rows.filter((_, j) => j !== i))}><Icon name="close" /></button>}</div>)}
    {edit && <><ProductSearch placeholder={t('promo.addProduct')} onPick={(p) => add('product', p)} />
      <select className="input" style={{ marginTop: 6 }} aria-label={t('promo.addCategory')} value="" onChange={(e) => { const c = cats.data?.find((x) => x.id === Number(e.target.value)); if (c) add('category', c) }}><option value="">{t('promo.addCategory')}</option>
        {catTree(cats.data ?? []).filter((c) => c.is_active).map((c) => <option key={c.id} value={c.id}>{'— '.repeat(c.depth)}{nameOf(c, i18n.language)}</option>)}</select>
      <ErrorText error={error || q.error} />
      <button type="button" className="btn primary" style={{ marginTop: 8 }} disabled={busy || !edited} onClick={() => save({ path: '/loyalty/earn-rules', body: rows.map(({ product, category, brand, multiplier }) => ({ product, category, brand, multiplier })) })}>{t('common.save')}</button></>}
  </div>
}
