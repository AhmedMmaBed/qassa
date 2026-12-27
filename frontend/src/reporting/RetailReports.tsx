import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useSearchParams } from 'react-router-dom'
import { api, download } from '../api/client'
import { useAuth } from '../auth'
import { useBranch } from '../branch'
import { ErrorText } from '../components/ErrorText'
import { Head, Icon, nameOf, Stat } from '../components/ui'
import { catTree, ProductSearch, useBrands, useCategories } from '../pages/Products'
import { useSuppliers } from '../purchasing/common'
import { usable, useWarehouses } from '../stock/common'
import { opened } from './opened'
import { type Col, DataTable, type Lang, type Row, show, title, type Value } from './common'

type Listed = { code: string; group: 'sales' | 'stock' | 'finance' | 'buying'; ar: string; en: string; note_ar: string; note_en: string; filters: string[] }
type Report = { code: string; from: string; to: string; compare: { from: string; to: string } | null; columns: Col[]; rows: Row[]; totals: Row; facts: (Col & { value: Value })[]; sortable: boolean; count: number; page: number; pages: number }

const GROUPS = ['sales', 'stock', 'buying', 'finance'] as const
const PRINT_PAGES = 20
const TIME = ['day', 'hour', 'month']
const day = (d: Date) => d.toLocaleDateString('en-CA')
/** The business day starts at 04:00 in Kuwait. */
export function span(kind: string, now = new Date()): { from: string; to: string } {
  const to = new Date(now.getTime() - 4 * 3600e3).toLocaleDateString('en-CA', { timeZone: 'Asia/Kuwait' })
  const d = new Date(`${to}T00:00:00`)
  if (kind === 'week') return { from: day(new Date(d.getFullYear(), d.getMonth(), d.getDate() - 6)), to }
  if (kind === 'month') return { from: `${to.slice(0, 8)}01`, to }
  if (kind === 'last') return { from: day(new Date(d.getFullYear(), d.getMonth() - 1, 1)), to: day(new Date(d.getFullYear(), d.getMonth(), 0)) }
  if (kind === 'quarter') return { from: day(new Date(d.getFullYear(), d.getMonth(), d.getDate() - 89)), to }
  if (kind === 'year') return { from: `${to.slice(0, 4)}-01-01`, to }
  return { from: to, to }
}
const SPANS = ['today', 'week', 'month', 'last', 'quarter', 'year']

/** One measure over time, one colour; the table below holds every figure. */
function Columns({ r, lang }: { r: Report; lang: Lang }) {
  const x = r.columns[0], y = r.columns.find((c) => c.key === 'net')
  if (!y || !TIME.includes(x.key) || r.rows.length < 2 || r.rows.length > 62 || r.pages > 1) return null
  const max = Math.max(1, ...r.rows.map((o) => Number(o.net)))
  const short = (v: Value) => (x.key === 'day' ? String(v).slice(8) : x.key === 'month' ? String(v).slice(2) : String(v).slice(0, 2))
  return <div className="card" style={{ marginBottom: 12 }}><div className="small muted">{title(y, lang)}</div>
    <div className="days" role="img" aria-label={title(y, lang)}>{r.rows.map((o, i) => <div key={i} title={`${show(x, o[x.key], lang)} · ${show(y, o.net, lang, true)}`}>
      <span style={{ height: `${Math.max(Number(o.net) / max, 0) * 85}%` }} />{short(o[x.key])}</div>)}</div></div>
}

export default function RetailReports() {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as Lang
  const { membership, can } = useAuth()
  const { branch, branches, company } = useBranch()
  const [sp, setSp] = useSearchParams()
  const [printing, setPrinting] = useState<Report | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<unknown>(null)
  const list = useQuery({ queryKey: ['rrep-list'], queryFn: () => api<Listed[]>('/reports/retail') })
  const code = sp.get('r') ?? 'sales_daily'
  const cur = list.data?.find((x) => x.code === code) ?? list.data?.[0]
  const seen = cur?.code, shop = membership?.tenant_id
  useEffect(() => { if (seen && shop) opened(shop, seen) }, [seen, shop])
  const has = (f: string) => !!cur?.filters.includes(f)
  const get = (k: string, d = '') => sp.get(k) ?? d
  const set = (o: Record<string, string>) => { const n = new URLSearchParams(sp); Object.entries(o).forEach(([k, v]) => (v || k === 'branch' ? n.set(k, v) : n.delete(k))); if (!('page' in o)) n.delete('page'); setSp(n, { replace: true }) }
  const month = span('month')
  const from = get('from', month.from), to = get('to', month.to)
  const where = get('branch', membership?.all_branches && company ? '' : String(branch?.id ?? ''))
  const cats = useCategories(), brands = useBrands(), suppliers = useSuppliers(), places = useWarehouses(where ? Number(where) : undefined, has('place'))
  const q = new URLSearchParams({ lang })
  if (has('period')) { q.set('from', from); q.set('to', to) }
  if (has('branch') && where) q.set('branch_id', where)
  if (has('place') && get('place')) q.set('warehouse_id', get('place'))
  for (const f of ['product', 'category', 'brand', 'supplier']) if (has(f) && get(f)) q.set(`${f}_id`, get(f))
  if (has('days')) q.set('days', get('days', '30'))
  if (has('compare') && get('compare')) q.set('compare', get('compare'))
  const path = `/reports/retail/${cur?.code}`
  const page = (n: number) => { const p = new URLSearchParams(q); p.set('page', String(n)); if (get('sort')) p.set('sort', get('sort')); return api<Report>(`${path}?${p}`) }
  const n = Number(get('page', '1'))
  const rep = useQuery({ queryKey: ['rrep', cur?.code, q.toString(), get('sort'), n], enabled: !!cur, placeholderData: (d: Report | undefined) => (d?.code === cur?.code ? d : undefined), queryFn: () => page(n) })
  const d = rep.data
  const act = async (fn: () => Promise<void>) => { setBusy(true); setErr(null); try { await fn() } catch (e) { setErr(e) } finally { setBusy(false) } }
  const save = (type: string) => act(() => download(`${path}/file?${q}&type=${type}`, `qassa-${cur!.code}-${to}.${type}`))
  const print = () => act(async () => {
    const one = await page(1), rows = [...one.rows]
    for (let i = 2; i <= Math.min(one.pages, PRINT_PAGES); i++) rows.push(...(await page(i)).rows)
    setPrinting({ ...one, rows })
    window.addEventListener('afterprint', () => setPrinting(null), { once: true })
    setTimeout(() => window.print(), 50)
  })
  const onSort = (k: string) => set({ sort: get('sort') === `-${k}` ? k : `-${k}` })
  const groups = GROUPS.map((g) => [g, (list.data ?? []).filter((x) => x.group === g)] as const).filter(([, x]) => x.length)
  const select = (key: string, label: string, rows: { id: number | string; label: string }[], first = t('rrep.all')) => has(key) && <label className="field">{label}<select className="input" value={get(key)} onChange={(e) => set({ [key]: e.target.value })}>
    <option value="">{first}</option>{rows.map((x) => <option key={x.id} value={x.id}>{x.label}</option>)}</select></label>
  const branchName = branches.find((b) => String(b.id) === where)
  return <>
    <Head title={t('rrep.title')} sub={t('rrep.sub')} />
    <ErrorText error={list.error} />
    <div className="rrep">
      <nav className="card rlist" aria-label={t('rrep.title')}>{groups.map(([g, rows]) => <div key={g}><h3>{t(`rrep.g.${g}`)}</h3>{rows.map((x) =>
        <button key={x.code} type="button" className={`btn ghost ${x.code === cur?.code ? 'on' : ''}`} aria-current={x.code === cur?.code} onClick={() => set({ r: x.code, sort: '' })}>{title(x, lang)}</button>)}</div>)}</nav>
      <label className="field rpick">{t('rrep.pick')}<select className="input" value={cur?.code ?? ''} onChange={(e) => set({ r: e.target.value, sort: '' })}>{groups.map(([g, rows]) => <optgroup key={g} label={t(`rrep.g.${g}`)}>{rows.map((x) => <option key={x.code} value={x.code}>{title(x, lang)}</option>)}</optgroup>)}</select></label>
      {cur && <section>
        <div className="row sb"><h2>{title(cur, lang)}</h2><div className="row">
          <button type="button" className="btn sm" disabled={busy || !d?.count} onClick={print}><Icon name="printer" />{t('rrep.print')}</button>
          {can('data.export') && <><button type="button" className="btn sm" disabled={busy || !d?.count} onClick={() => save('xlsx')}><Icon name="download" />Excel</button>
            <button type="button" className="btn sm" disabled={busy || !d?.count} onClick={() => save('csv')}><Icon name="download" />CSV</button></>}</div></div>
        {(cur.note_ar || cur.note_en) && <p className="small muted">{title({ ar: cur.note_ar, en: cur.note_en }, lang)}</p>}
        <div className="card rfilters">
          {has('period') && <><label className="field">{t('rrep.period')}<select className="input" value={SPANS.find((s) => span(s).from === from && span(s).to === to) ?? ''} onChange={(e) => e.target.value && set(span(e.target.value))}>
            <option value="">{t('rrep.s.custom')}</option>{SPANS.map((s) => <option key={s} value={s}>{t(`rrep.s.${s}`)}</option>)}</select></label>
            <label className="field">{t('ret.from')}<input type="date" className="input" value={from} max={to} onChange={(e) => e.target.value && set({ from: e.target.value })} /></label>
            <label className="field">{t('ret.to')}<input type="date" className="input" value={to} min={from} onChange={(e) => e.target.value && set({ to: e.target.value })} /></label></>}
          {has('compare') && <label className="field">{t('rrep.compare')}<select className="input" value={get('compare')} onChange={(e) => set({ compare: e.target.value })}><option value="">{t('rrep.none')}</option><option value="previous">{t('rrep.previous')}</option><option value="year">{t('rrep.lastYear')}</option></select></label>}
          {has('branch') && branches.length > 1 && <label className="field">{t('rrep.branch')}<select className="input" value={where} onChange={(e) => set({ branch: e.target.value, place: '' })}><option value="">{t('rrep.allMine')}</option>{branches.map((b) => <option key={b.id} value={b.id}>{nameOf(b, lang)}</option>)}</select></label>}
          {!!usable(places.data).length && select('place', t('rrep.place'), [{ id: '0', label: t('stk.floor') }, ...usable(places.data).map((w) => ({ id: w.id, label: w.name }))])}
          {select('category', t('rrep.category'), catTree(cats.data ?? []).map((c) => ({ id: c.id, label: `${'— '.repeat(c.depth)}${nameOf(c, lang)}` })))}
          {!!brands.data?.length && select('brand', t('rrep.brand'), brands.data.map((b) => ({ id: b.id, label: nameOf(b, lang) })))}
          {can('inventory.view') && !!suppliers.length && select('supplier', t('rrep.supplier'), suppliers.map((s) => ({ id: s.id, label: s.name })))}
          {has('days') && <label className="field">{t('rrep.within')}<select className="input" value={get('days', '30')} onChange={(e) => set({ days: e.target.value })}>{[7, 14, 30, 60, 90, 180].map((x) => <option key={x} value={x}>{t('rrep.nDays', { n: x })}</option>)}</select></label>}
          {has('product') && <div className="field">{t('rrep.product')}{get('product') ? <button type="button" className="btn" onClick={() => set({ product: '', pname: '' })}><bdi>{get('pname')}</bdi> <Icon name="close" /></button>
            : <ProductSearch placeholder={t('rrep.anyProduct')} onPick={(p) => set({ product: String(p.id), pname: nameOf(p, lang) })} />}</div>}
        </div>
        <ErrorText error={err ?? rep.error} />
        {d?.compare && <p className="small muted">{t('rrep.against')} <bdi>{d.compare.from} → {d.compare.to}</bdi></p>}
        {!!d?.count && d.facts.length > 0 && <div className="grid stats" style={{ marginBottom: 12 }}>{d.facts.map((f) => <Stat key={f.key} label={title(f, lang)} value={<bdi>{show(f, f.value, lang, true) || '—'}</bdi>} />)}</div>}
        {d && <Columns r={d} lang={lang} />}
        {d && (d.count ? <DataTable cols={d.columns} rows={d.rows} totals={d.totals} sort={get('sort')} onSort={d.sortable ? onSort : undefined} /> : <div className="card empty">{t('rrep.empty')}</div>)}
        {rep.isPending && <div className="card empty">{t('app.loading')}</div>}
        {d && d.pages > 1 && <div className="row sb" style={{ marginTop: 10 }}><button type="button" className="btn sm" disabled={d.page <= 1} onClick={() => set({ page: String(d.page - 1) })}>{t('ret.prev')}</button>
          <span className="small muted"><bdi>{d.page} / {d.pages}</bdi> · {t('rrep.rows', { n: d.count })}</span><button type="button" className="btn sm" disabled={d.page >= d.pages} onClick={() => set({ page: String(d.page + 1) })}>{t('ret.next')}</button></div>}
        <div id="printArea" className="a4" hidden={!printing}>{printing && <><h2>{membership?.tenant_name}</h2>
          <p><b>{title(cur, lang)}</b>{has('period') && <> · <bdi>{printing.from} → {printing.to}</bdi></>}{has('branch') && <> · {branchName ? nameOf(branchName, lang) : t('rrep.allMine')}</>}{get('pname') && has('product') && <> · {get('pname')}</>}</p>
          {printing.facts.length > 0 && <p>{printing.facts.map((f) => `${title(f, lang)}: ${show(f, f.value, lang, true) || '—'}`).join(' · ')}</p>}
          <DataTable cols={printing.columns} rows={printing.rows} totals={printing.totals} />
          {printing.pages > PRINT_PAGES && <p>{t('rrep.cut', { n: printing.rows.length, all: printing.count })}</p>}</>}</div>
      </section>}
    </div></>
}
