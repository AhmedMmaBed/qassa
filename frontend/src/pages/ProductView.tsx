/** One product and everything that happened to it: sales, purchases, corrections, transfers and stocktakes. */
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { api } from '../api/client'
import { useAuth } from '../auth'
import { useBranch } from '../branch'
import { ErrorText } from '../components/ErrorText'
import { Head, Icon, nameOf, Stat } from '../components/ui'
import { formatKWD } from '../money'
import { ProductLoader, type RProduct } from './Products'

type Row = {
  id: string; at: string; type: string; qty: string; after: string | null; document: string; invoice_id: number | null; party: string; reason: string; amount: string | null; batch: string
  counted: string | null; expected: string | null; product_id: number; name_ar: string; name_en: string; branch_name: string; branch_name_en: string; place: string; by: string
  avg_after: string | null; field: string; old: string | null; new: string | null
}
type Place = { product_id: number; name_ar: string; name_en: string; branch_id: number; branch_name: string; branch_name_en: string; place: string; qty: string; average: string; value: string; layers: { on: string; qty: string; unit_cost: string; value: string }[] | null }
type History = {
  count: number; results: Row[]
  costs?: { average: string | null; value: string; places: Place[] } | null      // only for whoever may see costs
  totals: { sold: string; last_sale: string | null; bought: string; last_purchase: string | null; adjusted: string; count_difference: string; last_count: string | null; on_hand: string | null }
}
const GROUPS = ['all', 'sales', 'purchases', 'adjustments', 'counts', 'transfers', 'costs'] as const
const TONE: Record<string, string> = { sale: 'info', return: 'warn', receipt: 'good', supplier: 'warn', damage: 'bad', expiry: 'bad', count: 'mute', adjust: 'warn', price: 'info' }
const SIZE = 50
const NAMED = ['count', 'opening', 'price', 'cost_landed', 'cost_bill', 'cost_return', 'cost_writedown', 'cost_writeback']
const fils = (v: string) => Number(v).toFixed(3)      // a cost is kept to six places and shown to the fils
const signed = (q: string) => (Number(q) > 0 ? `+${q}` : q)

export default function ProductView() {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const id = Number(useParams().id)
  const { can } = useAuth()
  const { branch, branches } = useBranch()
  const [params, setParams] = useSearchParams()
  const group = GROUPS.find((g) => g === params.get('tab')) ?? 'all'
  const [all, setAll] = useState(false)
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const [page, setPage] = useState(1)
  const [open, setOpen] = useState(false)
  const at = !all && branch ? `&branch_id=${branch.id}` : ''
  const p = useQuery({ queryKey: ['r-products', 'one', id], queryFn: () => api<RProduct>(`/retail/products/${id}`) })
  const h = useQuery({ queryKey: ['r-product-log', id, group, at, from, to, page], placeholderData: keepPreviousData, staleTime: 0, enabled: !!branch,
    queryFn: () => api<History>(`/retail/products/${id}/history?group=${group}&page=${page}&page_size=${SIZE}${at}${from ? `&from=${from}` : ''}${to ? `&to=${to}` : ''}`) })
  const day = (d: string, o: Intl.DateTimeFormatOptions = { dateStyle: 'short' }) => new Date(d).toLocaleString(lang === 'ar' ? 'ar-KW' : 'en-GB', { ...o, timeZone: 'Asia/Kuwait' })
  const last = (d: string | null) => (d ? t('ret.log.last', { at: day(d) }) : t('ret.log.never'))
  if (!p.data) return p.error ? <ErrorText error={p.error} /> : <p className="muted">{t('common.loading')}</p>
  const x = p.data, s = h.data?.totals, unit = lang === 'en' ? x.unit_name_en : x.unit_name
  const pages = Math.max(1, Math.ceil((h.data?.count ?? 0) / SIZE))
  const counts = group === 'counts', balance = group === 'all' && s?.on_hand != null, model = x.type === 'variable'
  const amounts = !!h.data?.results.some((r) => r.amount != null)
  const averages = balance && !!h.data?.results.some((r) => r.avg_after != null), costs = h.data?.costs
  const layered = costs?.places.filter((c) => c.layers?.length) ?? []
  const priceOf = (x: string) => (x.startsWith('unit:') || x.startsWith('list:') ? x.slice(5) : t(`ret.field.${x}`))
  const cols = 5 + (model ? 1 : 0) + (averages ? 1 : 0) + (counts ? 2 : 0) + (balance ? 1 : 0) + (amounts ? 1 : 0)
  return <>
    <Link className="btn sm ghost" to="/products">{t('common.back')}</Link>
    <Head title={nameOf(x, lang)} sub={[x.sku, x.barcodes[0]?.code, lang === 'en' ? x.category_name_en : x.category_name, x.sale_price && !x.open_price ? formatKWD(x.sale_price, lang) : ''].filter(Boolean).join(' · ')}>
      <button className="btn" onClick={() => setOpen(true)}><Icon name="tag" />{can('inventory.adjust') ? t('common.edit') : t('ret.log.data')}</button>
    </Head>
    {s && <div className="grid stats" style={{ marginBottom: 14 }}>
      <Stat label={`${t('stk.onHand')}${unit ? ` (${unit})` : ''}`} value={<bdi>{s.on_hand ?? '—'}</bdi>} sub={all ? t('ret.log.allBranches') : branch && nameOf(branch, lang)} />
      <Stat label={t('ret.log.sold')} value={<bdi>{s.sold}</bdi>} sub={last(s.last_sale)} />
      <Stat label={t('ret.log.bought')} value={<bdi>{s.bought}</bdi>} sub={last(s.last_purchase)} />
      <Stat label={t('ret.log.fixed')} value={<bdi>{signed(s.adjusted)}</bdi>} sub={<>{t('ret.log.countDiff')} <bdi>{signed(s.count_difference)}</bdi> · {last(s.last_count)}</>} />
      {costs && <Stat label={t('ret.avgCost')} value={costs.average == null ? '—' : formatKWD(fils(costs.average), lang)} sub={<>{t('ret.log.worth')} {formatKWD(costs.value, lang)}</>} />}
    </div>}
    {costs && costs.places.length > 1 && <details className="card" style={{ marginBottom: 14 }}><summary><b>{t('ret.log.byPlace')}</b></summary>
      <div className="tw" style={{ marginTop: 8 }}><table><thead><tr>{model && <th>{t('ret.variant')}</th>}<th>{t('stk.place')}</th><th className="n">{t('stk.onHand')}</th><th className="n">{t('ret.avgCost')}</th><th className="n">{t('inv2.value')}</th></tr></thead>
        <tbody>{costs.places.map((c, i) => <tr key={i}>{model && <td>{nameOf(c, lang)}</td>}<td>{c.place || t('stk.floor')}<div className="small muted">{lang === 'en' ? c.branch_name_en || c.branch_name : c.branch_name}</div></td>
          <td className="n"><bdi>{c.qty}</bdi></td><td className="n money">{formatKWD(fils(c.average), lang)}</td><td className="n money">{formatKWD(c.value, lang)}</td></tr>)}</tbody></table></div></details>}
    {layered.length > 0 && <details className="card" style={{ marginBottom: 14 }}><summary><b>{t('ret.log.layers')}</b></summary>
      <p className="small muted">{t('ret.log.layersHelp')}</p>
      <div className="tw"><table><thead><tr>{model && <th>{t('ret.variant')}</th>}<th>{t('stk.place')}</th><th>{t('ret.log.boughtOn')}</th><th className="n">{t('ret.log.left')}</th><th className="n">{t('ret.log.pieceCost')}</th><th className="n">{t('inv2.value')}</th></tr></thead>
        <tbody>{layered.flatMap((c) => c.layers!.map((l, i) => <tr key={`${c.product_id}-${c.branch_id}-${c.place}-${i}`}>{model && <td>{nameOf(c, lang)}</td>}<td>{c.place || t('stk.floor')}<div className="small muted">{lang === 'en' ? c.branch_name_en || c.branch_name : c.branch_name}</div></td>
          <td className="num">{l.on}</td><td className="n"><bdi>{l.qty}</bdi></td><td className="n money">{formatKWD(fils(l.unit_cost), lang)}</td><td className="n money">{formatKWD(l.value, lang)}</td></tr>))}</tbody></table></div></details>}
    <div className="tabs">{GROUPS.map((g) => <button key={g} className={group === g ? 'on' : ''} onClick={() => { setPage(1); setParams({ tab: g }, { replace: true }) }}>{t(`ret.log.g.${g}`)}</button>)}</div>
    <div className="row" style={{ marginBottom: 12, flexWrap: 'wrap' }}>
      <label className="row small">{t('ret.from')}<input type="date" className="input" style={{ width: 'auto' }} value={from} max={to || undefined} onChange={(e) => { setFrom(e.target.value); setPage(1) }} /></label>
      <label className="row small">{t('ret.to')}<input type="date" className="input" style={{ width: 'auto' }} value={to} min={from || undefined} onChange={(e) => { setTo(e.target.value); setPage(1) }} /></label>
      {branches.length > 1 && <label className="row small"><input type="checkbox" checked={all} onChange={(e) => { setAll(e.target.checked); setPage(1) }} />{t('ret.log.allBranches')}</label>}
    </div>
    <ErrorText error={h.error} />
    <div className="tw"><table><thead><tr><th>{t('inv.time')}</th><th>{t('inv2.moveKind')}</th>{model && <th>{t('ret.variant')}</th>}
      {counts && <><th className="n">{t('stk.expected')}</th><th className="n">{t('stk.counted')}</th></>}<th className="n">{counts ? t('stk.difference') : t('inv2.qty')}</th>{balance && <th className="n">{t('ret.log.after')}</th>}
      {amounts && <th className="n">{t('inv2.value')}</th>}{averages && <th className="n">{t('ret.log.avgAfter')}</th>}<th>{t('stk.place')}</th><th>{t('ret.log.by')}</th></tr></thead>
      <tbody>{h.data?.results.map((r) => <tr key={r.id}>
        <td className="small" style={{ whiteSpace: 'nowrap' }}>{day(r.at)}<div className="muted">{day(r.at, { timeStyle: 'short' })}</div></td>
        <td><span className={`pill ${TONE[r.type] ?? 'mute'}`}>{NAMED.includes(r.type) ? t(`ret.log.${r.type}`) : t(`inv2.mk.${r.type}`)}</span>
          {r.document && <div className="num">{r.invoice_id ? <Link to={`/invoices?open=${r.invoice_id}`} style={{ color: 'inherit' }}><bdi>{r.document}</bdi></Link> : <bdi>{r.document}</bdi>}</div>}
          {r.type === 'price' && <div className="small">{priceOf(r.field)}: <bdi>{r.old ? formatKWD(r.old, lang) : '—'}</bdi> {t('ret.log.became')} <b><bdi>{r.new ? formatKWD(r.new, lang) : '—'}</bdi></b></div>}
          {(r.party || r.batch || r.reason) && <div className="small muted">{[r.party, r.batch && `${t('stk.batchNo')} ${r.batch}`, r.reason].filter(Boolean).join(' · ')}</div>}</td>
        {model && <td>{nameOf(r, lang)}</td>}
        {counts && <><td className="n"><bdi>{r.expected ?? '—'}</bdi></td><td className="n"><bdi>{r.counted ?? '—'}</bdi></td></>}
        <td className="n"><b><bdi>{r.type === 'price' || r.type.startsWith('cost_') ? '—' : Number(r.qty) === 0 && r.type === 'count' ? t('ret.log.same') : signed(r.qty)}</bdi></b></td>
        {balance && <td className="n"><bdi>{r.after}</bdi></td>}
        {amounts && <td className="n money">{r.amount == null ? '—' : formatKWD(r.amount, lang)}</td>}
        {averages && <td className="n money">{r.avg_after == null ? '—' : formatKWD(fils(r.avg_after), lang)}</td>}
        <td className="small">{r.type === 'price' ? '—' : r.place || t('stk.floor')}{all && r.branch_name && <div className="muted">{lang === 'en' ? r.branch_name_en || r.branch_name : r.branch_name}</div>}</td><td className="small">{r.by || '—'}</td></tr>)}
        {h.data?.count === 0 && <tr><td colSpan={cols} className="empty">{t(`ret.log.none.${group}`)}</td></tr>}</tbody></table></div>
    {amounts && <p className="small muted">{t('ret.log.valueNote')}</p>}
    {pages > 1 && <div className="row" style={{ justifyContent: 'center', marginTop: 12 }}>
      <button className="btn sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>{t('ret.prev')}</button><bdi className="num">{page} / {pages}</bdi>
      <button className="btn sm" disabled={page >= pages} onClick={() => setPage(page + 1)}>{t('ret.next')}</button></div>}
    {open && <ProductLoader id={id} edit={can('inventory.adjust')} onClose={() => setOpen(false)} />}
  </>
}
