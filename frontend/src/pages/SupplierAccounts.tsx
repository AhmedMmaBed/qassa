/** Suppliers' accounts: pick a supplier to see what came from them, what was paid to them and what is left; print the statement or
 *  the paper the supplier signs: cleared when nothing is left, otherwise a confirmation of the balance. */
import { useQuery } from '@tanstack/react-query'
import { useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { useSearchParams } from 'react-router-dom'
import { api } from '../api/client'
import { ErrorText } from '../components/ErrorText'
import { Dialog, Head, Icon, nameOf, Stat } from '../components/ui'
import { formatKWD } from '../money'

type Entity = { id: number; name_ar: string; name_en: string }
type Line = { id: number; code: string; name: string; phone: string; is_active: boolean; balance: string; unbilled: string }
type Move = { date: string; kind: string; number: string; reference: string; method: string; due_date: string | null; note: string; branch: string; branch_en: string; by: string; amount: string; balance: string }
type Clearance = { clear: boolean; why: string; as_of: string; bought: string; returned: string; paid: string; refunded: string; balance: string; unbilled: string; claimed: string; uncounted: string; entity: Entity & { registration: string; address: string } }
type Account = {
  supplier: { id: number; code: string; name: string; phone: string; contact: string; tax_number: string; address: string }; entities: Entity[]; from: string; to: string; opening: string; closing: string; recorded_later: string
  rows: Move[]; totals: Record<'goods' | 'cost' | 'return' | 'payment' | 'paid_cash' | 'paid_transfer' | 'refund', string>
  goods: { product_id: number; sku: string; name_ar: string; name_en: string; qty: string; returned: string; value: string }[]
  unbilled: { number: string; date: string; branch: string; branch_en: string; value: string }[]
  claims: { number: string; reference: string; date: string; name_ar: string; name_en: string; qty: string; value: string }[]; uncounted: { number: string; reference: string; date: string; value: string }[]; returned_early: { number: string; date: string; reference: string; value: string }[]; clearance: Clearance | null
}
const iso = (d: Date) => new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Kuwait' }).format(d)
const abs = (v: string) => v.replace('-', '')
const plus = (v: string) => Number(v) > 0
/** Keeps a date, a number or a name in its own direction inside a sentence of the other language. */
const iso1 = (v: string) => `\u2068${v}\u2069`
const TONE: Record<string, string> = { goods: 'good', cost: 'info', payment: 'info', return: 'warn', refund: 'mute' }

export default function SupplierAccounts() {
  const { t } = useTranslation()
  const [params, setParams] = useSearchParams()
  const id = Number(params.get('id')) || null
  const list = useQuery({ queryKey: ['supplier-accounts'], queryFn: () => api<{ suppliers: Line[] }>('/purchasing/accounts'), staleTime: 0 })
  const rows = list.data?.suppliers ?? []
  const pick = (v: string) => setParams(v ? { id: v } : {})
  return <>
    <Head title={t('sacc.title')} sub={t('sacc.sub')}>
      <select className="input" style={{ minWidth: 240 }} aria-label={t('sacc.pick')} value={id ?? ''} onChange={(e) => pick(e.target.value)}><option value="">{t('sacc.pick')}</option>
        {rows.filter((s) => s.is_active || s.id === id).map((s) => <option key={s.id} value={s.id}>{s.code} · {s.name}</option>)}</select>
    </Head>
    <ErrorText error={list.error} />
    {id ? <OneAccount key={id} id={id} onBack={() => pick('')} /> : <Everyone rows={rows} ready={!!list.data} onPick={(x) => pick(String(x))} />}
  </>
}

function Balance({ v }: { v: string }) {
  const { t, i18n } = useTranslation()
  const n = Number(v)
  return <span className={n > 0 ? 'pill warn' : n < 0 ? 'pill info' : 'pill good'}>{n ? <>{t(n > 0 ? 'sacc.forThem' : 'sacc.forUs')} {formatKWD(abs(v), i18n.language as 'ar' | 'en')}</> : t('sacc.settled')}</span>
}

function Everyone({ rows, ready, onPick }: { rows: Line[]; ready: boolean; onPick: (id: number) => void }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const [q, setQ] = useState('')
  const f = q.trim().toLowerCase()
  const seen = rows.filter((s) => !f || s.name.toLowerCase().includes(f) || s.code.includes(f) || s.phone.includes(f))
  return <>
    <input className="input" type="search" style={{ maxWidth: 360, marginBottom: 12 }} placeholder={t('sacc.search')} aria-label={t('sacc.search')} value={q} onChange={(e) => setQ(e.target.value)} />
    <div className="tw"><table><thead><tr><th>{t('inv2.supNo')}</th><th>{t('inv2.supplier')}</th><th>{t('sacc.balance')}</th><th className="n">{t('sacc.unbilled')}</th><th /></tr></thead>
      <tbody>{seen.map((s) => <tr key={s.id} className="click" onClick={() => onPick(s.id)}><td className="num"><bdi>{s.code}</bdi></td><td><b>{s.name}</b> <bdi className="cap muted">{s.phone}</bdi></td>
        <td><Balance v={s.balance} /></td><td className="n money">{plus(s.unbilled) ? formatKWD(s.unbilled, lang) : '—'}</td><td><button className="btn sm" onClick={(e) => { e.stopPropagation(); onPick(s.id) }}>{t('pur.statement')}</button></td></tr>)}
        {ready && !seen.length && <tr><td colSpan={5} className="empty">{t('common.empty')}</td></tr>}</tbody></table></div>
  </>
}

function OneAccount({ id, onBack }: { id: number; onBack: () => void }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const today = iso(new Date())
  const [span, setSpan] = useState({ from: `${today.slice(0, 4)}-01-01`, to: today })
  const [entity, setEntity] = useState('')
  const [tab, setTab] = useState<'moves' | 'goods'>('moves')
  const [paper, setPaper] = useState<'statement' | 'clearance' | null>(null)
  const q = useQuery({ queryKey: ['supplier-accounts', id, span, entity], staleTime: 0, placeholderData: (p) => p,
    queryFn: () => api<Account>(`/purchasing/accounts/${id}?from=${span.from}&to=${span.to}${entity ? `&entity_id=${entity}` : ''}`) })
  const a = q.data
  if (!a) return q.error ? <ErrorText error={q.error} /> : <p className="muted">{t('common.loading')}</p>
  const c = a.clearance, money = (v: string) => formatKWD(v, lang), manyPlaces = new Set(a.rows.map((r) => r.branch)).size > 1
  return <>
    <button className="btn sm ghost" onClick={onBack}>{t('common.back')}</button>
    <div className="row sb" style={{ marginBlock: 10, flexWrap: 'wrap' }}><div><h2 style={{ margin: 0 }}><bdi className="muted">{a.supplier.code}</bdi> {a.supplier.name}</h2>
      <div className="small muted">{[a.supplier.contact, a.supplier.phone].filter(Boolean).join(' · ')}</div></div>
      <div className="row"><button className="btn" onClick={() => setPaper('statement')}><Icon name="printer" />{t('sacc.printStatement')}</button>
        <button className="btn primary" disabled={!c || c.why === 'partial' || c.why === 'nothing'} onClick={() => setPaper('clearance')}><Icon name="file" />{t(c && !c.clear ? 'sacc.confirmation' : 'sacc.clearance')}</button></div></div>
    <div className="row" style={{ marginBottom: 12, flexWrap: 'wrap' }}>
      {(['from', 'to'] as const).map((k) => <label className="row small" key={k}>{t(`ret.${k}`)}<input className="input" style={{ width: 'auto' }} type="date" value={span[k]} min={k === 'to' ? span.from : undefined} max={k === 'from' ? span.to : undefined}
        onChange={(e) => e.target.value && setSpan({ ...span, [k]: e.target.value })} /></label>)}
      {a.entities.length > 1 && <label className="row small">{t('sacc.entity')}<select className="input" style={{ width: 'auto' }} value={entity} onChange={(e) => setEntity(e.target.value)}><option value="">{t('ret.all')}</option>
        {a.entities.map((e) => <option key={e.id} value={e.id}>{nameOf(e, lang)}</option>)}</select></label>}
    </div>
    <ErrorText error={q.error} />
    <div className="grid stats" style={{ marginBottom: 12 }}>
      <Stat label={t('sacc.received')} value={money(String((Number(a.totals.goods) + Number(a.totals.cost)).toFixed(3)))} sub={plus(a.totals.cost) ? `${t('sacc.k.cost')} ${money(a.totals.cost)}` : t('sacc.inPeriod')} />
      <Stat label={t('sacc.paid')} value={money(a.totals.payment)} sub={`${t('sacc.cash')} ${money(a.totals.paid_cash)} · ${t('sacc.transfer')} ${money(a.totals.paid_transfer)}`} />
      <Stat label={t('sacc.returned')} value={money(a.totals.return)} sub={plus(a.totals.refund) ? `${t('sacc.k.refund')} ${money(a.totals.refund)}` : t('sacc.inPeriod')} />
      <Stat label={t('pur.closing')} value={money(abs(a.closing))} sub={<Balance v={a.closing} />} />
    </div>
    {!c ? <div className="notice info">{t('sacc.pickEntity')}</div> : c.clear ? <div className="notice good">{t('sacc.why.clear')}</div>
      : <div className="notice">{t(`sacc.why.${c.why}`, { v: money(c.why === 'unbilled' ? c.unbilled : c.why === 'claim' ? c.claimed : c.why === 'counting' ? c.uncounted : abs(c.balance)) })}</div>}
    {plus(a.recorded_later) && <div className="notice info">{t('sacc.later', { v: money(a.recorded_later), to: iso1(a.to) })}</div>}
    {a.uncounted.length > 0 && <div className="card" style={{ marginBlock: 10 }}><b>{t('sacc.uncounted')}</b><p className="small muted">{t('sacc.uncountedHelp')}</p><div className="list">{a.uncounted.map((x) => <div className="li" key={x.number}><span className="grow"><bdi>{x.number}</bdi> · {t('inv2.bill')} <bdi>{x.reference}</bdi> · <bdi>{x.date}</bdi></span><span className="money">{money(x.value)}</span></div>)}</div></div>}
    {a.unbilled.length > 0 && <div className="card" style={{ marginBlock: 10 }}><b>{t('sacc.unbilled')}</b><div className="list">{a.unbilled.map((g) => <div className="li" key={g.number}><span className="grow"><bdi>{g.number}</bdi> · <bdi>{g.date}</bdi></span><span className="money">{money(g.value)}</span></div>)}</div></div>}
    {a.claims.length > 0 && <div className="card" style={{ marginBlock: 10 }}><b>{t('sacc.claims')}</b><p className="small muted">{t('sacc.claimsHelp')}</p><div className="list">{a.claims.map((x, i) => <div className="li" key={i}><span className="grow"><b>{nameOf(x, lang)}</b> (<bdi>{x.qty}</bdi>) <span className="small muted">{t('inv2.bill')} <bdi>{x.reference}</bdi></span></span><span className="money">{money(x.value)}</span></div>)}</div></div>}
    {a.returned_early.length > 0 && <div className="card" style={{ marginBlock: 10 }}><b>{t('sacc.early')}</b><p className="small muted">{t('sacc.earlyHelp')}</p><div className="list">{a.returned_early.map((x) => <div className="li" key={x.number}><span className="grow"><bdi>{x.number}</bdi> · <bdi>{x.date}</bdi></span><span className="money">{money(x.value)}</span></div>)}</div></div>}
    <div className="tabs">{(['moves', 'goods'] as const).map((x) => <button key={x} className={tab === x ? 'on' : ''} onClick={() => setTab(x)}>{t(`sacc.tab.${x}`)}</button>)}</div>
    {tab === 'moves' ? <div className="tw"><Moves a={a} place={manyPlaces} /></div>
      : <div className="tw"><table><thead><tr><th>{t('inv2.product')}</th><th>{t('inv2.sku')}</th><th className="n">{t('sacc.came')}</th><th className="n">{t('sacc.wentBack')}</th><th className="n">{t('inv2.value')}</th></tr></thead>
        <tbody>{a.goods.map((g) => <tr key={g.product_id}><td><b>{nameOf(g, lang)}</b></td><td className="num"><bdi>{g.sku}</bdi></td><td className="n"><bdi>{g.qty}</bdi></td><td className="n"><bdi>{plus(g.returned) ? g.returned : '—'}</bdi></td><td className="n money">{money(g.value)}</td></tr>)}
          {!a.goods.length && <tr><td colSpan={5} className="empty">{t('common.empty')}</td></tr>}</tbody></table></div>}
    {paper === 'statement' && <Paper title={t('sacc.statementOf')} a={a} onClose={() => setPaper(null)}><p>{t('ret.from')} <bdi>{a.from}</bdi> {t('ret.to')} <bdi>{a.to}</bdi></p><Moves a={a} place={manyPlaces} />
      {plus(a.recorded_later) && <p>{t('sacc.later', { v: money(a.recorded_later), to: iso1(a.to) })}</p>}
      {a.uncounted.length > 0 && <p>{t('sacc.uncounted')}: {a.uncounted.map((x) => `${x.reference} (${money(x.value)})`).join('، ')}</p>}
      {a.unbilled.length > 0 && <p>{t('sacc.unbilled')}: {a.unbilled.map((g) => `${g.number} (${money(g.value)})`).join('، ')}</p>}
      {a.claims.length > 0 && <p>{t('sacc.claims')}: {a.claims.map((x) => `${nameOf(x, lang)} (${x.qty}) ${money(x.value)}`).join('، ')}</p>}</Paper>}
    {paper === 'clearance' && c && <Letter a={a} c={c} onClose={() => setPaper(null)} />}
  </>
}

/** Two money columns, as on any statement: what we owe for, and what lowered it. */
function Moves({ a, place }: { a: Account; place: boolean }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const cols = place ? 4 : 3
  return <table className="sacc"><thead><tr><th>{t('pur.date')}</th><th>{t('inv2.moveKind')}</th>{place && <th className="by">{t('sacc.branch')}</th>}<th className="by">{t('ret.log.by')}</th><th className="n by">{t('sacc.fromThem')}</th><th className="n by">{t('sacc.toThem')}</th><th className="n">{t('sacc.balance')}</th></tr></thead>
    <tbody><tr><td><bdi>{a.from}</bdi></td><td>{t('pur.opening')}</td><td className="by" colSpan={cols} /><td className="n money"><bdi>{formatKWD(a.opening, lang)}</bdi></td></tr>
      {a.rows.map((r, i) => <tr key={i}><td><bdi>{r.date}</bdi></td>
        <td><span className={`pill ${TONE[r.kind]}`}>{t(`sacc.k.${r.kind}`)}</span>{r.method && <> {t(`sacc.${r.method}`)}</>} {r.number && <bdi className="docno">{r.number}</bdi>}<b className="amt money">{formatKWD(abs(r.amount), lang)}</b>
          {(r.reference || r.note) && <div className="small muted">{r.reference && <>{t(r.kind === 'goods' || r.kind === 'cost' ? 'inv2.bill' : 'pur.reference')} <bdi>{r.reference}</bdi></>}{r.reference && r.note && ' · '}{r.kind === 'payment' && r.note ? <>{t('inv2.bill')} <bdi>{r.note}</bdi></> : r.note}</div>}</td>
        {place && <td className="small by">{lang === 'en' ? r.branch_en || r.branch : r.branch}</td>}<td className="small by">{r.by}</td>
        <td className="n money by">{plus(r.amount) ? formatKWD(r.amount, lang) : ''}</td><td className="n money by">{plus(r.amount) ? '' : formatKWD(abs(r.amount), lang)}</td><td className="n money"><bdi>{formatKWD(r.balance, lang)}</bdi></td></tr>)}
      <tr><td><bdi>{a.to}</bdi></td><td><b>{t('pur.closing')}</b></td><td className="by" colSpan={cols} /><td className="n money"><b><bdi>{formatKWD(a.closing, lang)}</bdi></b></td></tr></tbody></table>
}

/** What is on the screen is what comes out of the printer. */
function Paper({ title, a, onClose, children }: { title: string; a: Account; onClose: () => void; children: ReactNode }) {
  const { t, i18n } = useTranslation()
  const c = a.clearance?.entity, s = a.supplier
  return <Dialog open wide title={title} onClose={onClose} submitLabel={t('inv.print')} onSubmit={() => window.print()}>
    <div id="printArea" className="a4"><h2 style={{ textAlign: 'center' }}>{title}</h2>
      <p>{(c ? [c] : a.entities).map((e) => <b key={e.id}>{nameOf(e, i18n.language)} </b>)}{c?.registration && <> · {t('org.cr')} <bdi>{c.registration}</bdi></>}<br />
        {t('inv2.supplier')}: <b>{s.name}</b> · {t('inv2.supNo')} <bdi>{s.code}</bdi>{s.phone && <> · <bdi>{s.phone}</bdi></>}</p>{children}</div></Dialog>
}

function Letter({ a, c, onClose }: { a: Account; c: Clearance; onClose: () => void }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const v = { supplier: iso1(a.supplier.name), company: iso1(nameOf(c.entity, lang)), date: `\u2066${c.as_of}\u2069`, amount: iso1(formatKWD(abs(c.balance), lang)), unbilled: iso1(formatKWD(c.unbilled, lang)), claimed: iso1(formatKWD(c.claimed, lang)), uncounted: iso1(formatKWD(c.uncounted, lang)) }
  const sum: [string, string][] = [['bought', c.bought], ['returned', c.returned], ['paid', c.paid], ['refunded', c.refunded], ['left', c.balance]]
  const line = (k: string) => <p key={k}>{t(`sacc.sign.${k}`)}: ............................................</p>
  return <Paper title={t(c.clear ? 'sacc.clearance' : 'sacc.confirmation')} a={a} onClose={onClose}>
    <p>{t('pur.date')}: <bdi>{c.as_of}</bdi></p>
    <p style={{ lineHeight: 2 }}>{c.clear ? t('sacc.text.clear', v) : t(Number(c.balance) < 0 ? 'sacc.text.credit' : Number(c.balance) > 0 ? 'sacc.text.owed' : 'sacc.text.zero', v)}{!c.clear && plus(c.unbilled) && <> {t('sacc.text.unbilled', v)}</>}{!c.clear && plus(c.claimed) && <> {t('sacc.text.claimed', v)}</>}{!c.clear && plus(c.uncounted) && <> {t('sacc.text.uncounted', v)}</>}</p>
    <table><tbody>{sum.filter(([k, x]) => k !== 'refunded' || plus(x)).map(([k, x]) => <tr key={k}><td>{t(`sacc.sum.${k}`)}</td><td className="n money"><b><bdi>{formatKWD(x, lang)}</bdi></b></td></tr>)}</tbody></table>
    <div className="two" style={{ marginTop: 28 }}><div><b>{t('sacc.sign.them')}</b>{['name', 'civil', 'signature', 'stamp'].map(line)}</div><div><b>{t('sacc.sign.us')}</b>{['name', 'signature', 'stamp'].map(line)}</div></div>
  </Paper>
}
