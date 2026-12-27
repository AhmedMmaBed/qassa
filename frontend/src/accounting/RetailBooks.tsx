/** Retail accounting: chart and posting rules, one account's movements, cash flow, stock cost, books check, settlements of own payment methods. */
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import { useAuth } from '../auth'
import { useBranch } from '../branch'
import { ErrorText } from '../components/ErrorText'
import { useSave } from '../components/hooks'
import { Dialog, Head, Icon, nameOf, Stat, useToast } from '../components/ui'
import { formatKWD } from '../money'
import { today, useEntity, type Named } from './common'

type Acc = Named & { id: number; code: string; type: string; parent: number | null; is_postable: boolean; is_control: boolean; is_active: boolean; used: boolean }
type Setup = { accounts: Acc[]; roles: (Named & { role: string; account_id: number | null })[]; templates: (Named & { code: string; accounts: (Named & { code: string; added: boolean })[] })[] }
type Move = { id: number; number: string; date: string; memo: string; description: string; branch_ar: string; branch_en: string; debit: string; credit: string; balance: string }
type Ledger = { count: number; page: number; page_size: number; results: Move[]; opening: string; closing: string }
type Flow = { opening: string; closing: string; net: string; balanced: boolean; groups: { key: string; section: string; amount: string; accounts: (Named & { account_id: number; code: string; amount: string })[] }[] }
type Cost = { value: string; found: number; ledger?: string; difference?: string
  rows: (Named & { product_id: number; sku: string; branch_ar: string; branch_en: string; warehouse: string; qty: string; cost: string; last_cost: string | null; price: string | null; reasons: string[] })[] }
type Problem = { check: string; expected?: string; actual?: string; difference?: string; documents?: (string | number)[] }
type Methods = { ledger: string; open: string; methods: (Named & { id: number; is_active: boolean; taken: string; settled: string; fees: string; open: string })[]
  rows: { id: number; method_ar: string; method_en: string; settled_on: string; gross: string; fees: string; net: string; reference: string; cancelled: boolean }[] }

const TABS = ['flow', 'ledger', 'cost', 'check', 'settle', 'setup'] as const
const COMPANY = new Set(['check', 'settle', 'setup'])      // these belong to the whole company

export default function RetailBooks() {
  const { t } = useTranslation()
  const { membership } = useAuth()
  const { e, q } = useEntity()
  const tabs = TABS.filter((x) => membership?.all_branches || !COMPANY.has(x))
  const [tab, setTab] = useState<(typeof TABS)[number]>('flow')
  const [account, setAccount] = useState('')
  const show = (id: number) => { setAccount(String(id)); setTab('ledger') }
  return <>
    <Head title={t('acr.title')} sub={t('acr.sub')} />
    <div className="tabs">{tabs.map((x) => <button key={x} className={tab === x ? 'on' : ''} onClick={() => setTab(x)}>{t(`acr.tab.${x}`)}</button>)}</div>
    {e && tab === 'flow' && <CashFlow q={q} onAccount={show} />}
    {e && tab === 'ledger' && <AccountLedger q={q} account={account} onAccount={setAccount} />}
    {e && tab === 'cost' && <CostCheck q={q} />}
    {e && tab === 'check' && <BooksCheck q={q} />}
    {e && tab === 'settle' && <Settle q={q} />}
    {e && tab === 'setup' && <Chart q={q} />}
  </>
}

/** Dates and "this branch / whole company": a member of some branches always sees one branch. */
function useFilter(dates = true) {
  const { t, i18n } = useTranslation()
  const { membership } = useAuth()
  const { branch } = useBranch()
  const all = !!membership?.all_branches
  const [f, setF] = useState({ from: `${today().slice(0, 7)}-01`, to: today(), whole: all })
  const b = f.whole && all ? '' : branch ? `&branch_id=${branch.id}` : ''
  const bar = <div className="row" style={{ marginBottom: 14 }}>
    {dates && <><label className="field">{t('acc.from')}<input className="input" type="date" value={f.from} max={f.to} onChange={(e) => setF({ ...f, from: e.target.value || f.from })} /></label>
      <label className="field">{t('acc.to')}<input className="input" type="date" value={f.to} min={f.from} onChange={(e) => setF({ ...f, to: e.target.value || f.to })} /></label></>}
    {all && branch && <div className="seg"><button type="button" className={f.whole ? 'on' : ''} onClick={() => setF({ ...f, whole: true })}>{t('acr.whole')}</button><button type="button" className={f.whole ? '' : 'on'} onClick={() => setF({ ...f, whole: false })}>{nameOf(branch, i18n.language)}</button></div>}
  </div>
  return { bar, ready: all || !!branch, params: `${dates ? `&from=${f.from}&to=${f.to}` : ''}${b}` }
}

function CashFlow({ q, onAccount }: { q: string; onAccount: (id: number) => void }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const f = useFilter()
  const r = useQuery({ enabled: f.ready, queryKey: ['cash-flow', q, f.params], queryFn: () => api<Flow>(`/accounting/cash-flow${q}${f.params}`) })
  const d = r.data
  return <>{f.bar}<ErrorText error={r.error} />
    {d && <div className="card stmt"><div className="r"><b>{t('acr.opening')}</b><b className="money">{formatKWD(d.opening, lang)}</b></div><hr />
      {['operating', 'investing', 'financing'].map((s) => { const rows = d.groups.filter((g) => g.section === s); return rows.length > 0 && <div key={s}><b>{t(`acr.sec.${s}`)}</b>
        {rows.map((g) => <details key={g.key}><summary className="r"><span>{t(`acr.flow.${g.key}`)}</span><span className="money">{formatKWD(g.amount, lang)}</span></summary>
          {g.accounts.map((a) => <div className="r small muted" key={a.account_id}><button type="button" className="lnk" onClick={() => onAccount(a.account_id)}><bdi>{a.code}</bdi> {nameOf(a, lang)}</button><span className="money">{formatKWD(a.amount, lang)}</span></div>)}</details>)}<hr /></div> })}
      <div className="r"><span>{t('acr.net')}</span><span className="money">{formatKWD(d.net, lang)}</span></div>
      <div className="r"><b>{t('acr.closing')}</b><b className="money">{formatKWD(d.closing, lang)}</b></div>
      {!d.balanced && <div className="notice"><Icon name="alert" />{t('acr.flowOff')}</div>}
      <p className="cap muted">{t('acr.flowHelp')}</p></div>}</>
}

function AccountLedger({ q, account, onAccount }: { q: string; account: string; onAccount: (id: string) => void }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const f = useFilter()
  const [at, setAt] = useState({ key: '', page: 1 })
  const key = account + f.params
  const page = at.key === key ? at.page : 1
  const accs = useQuery({ queryKey: ['accounts', q], queryFn: () => api<Acc[]>(`/accounting/accounts${q}`) })
  const r = useQuery({ enabled: f.ready && !!account, placeholderData: keepPreviousData, queryKey: ['account-ledger', q, key, page], queryFn: () => api<Ledger>(`/accounting/account-ledger${q}&account_id=${account}${f.params}&page=${page}`) })
  const d = account ? r.data : undefined
  return <><label className="field" style={{ maxWidth: 420 }}>{t('acc.account')}<select className="input" style={{ marginBottom: 10 }} value={account} onChange={(e) => onAccount(e.target.value)}><option value="">{t('acr.pick')}</option>
    {accs.data?.filter((a) => a.is_postable).map((a) => <option key={a.id} value={a.id}>{a.code} — {nameOf(a, lang)}</option>)}</select></label>{f.bar}<ErrorText error={r.error || accs.error} />
    {d && <><div className="grid stats"><Stat label={t('acr.opening')} value={formatKWD(d.opening, lang)} /><Stat label={t('acr.closing')} value={formatKWD(d.closing, lang)} /><Stat label={t('acr.moves')} value={d.count} /></div>
      <div className="tw" style={{ marginTop: 12 }}><table><thead><tr><th>{t('acc.date')}</th><th>{t('acr.entry')}</th><th>{t('fin.description')}</th><th className="n">{t('acc.debit')}</th><th className="n">{t('acc.credit')}</th><th className="n">{t('acr.balance')}</th></tr></thead>
        <tbody>{d.results.map((x) => <tr key={x.id}><td className="num">{x.date}</td><td className="num">{x.number}</td><td>{x.memo || x.description}<div className="cap muted">{nameOf({ name_ar: x.branch_ar, name_en: x.branch_en }, lang)}</div></td>
          <td className="n money">{x.debit !== '0.000' && formatKWD(x.debit, lang)}</td><td className="n money">{x.credit !== '0.000' && formatKWD(x.credit, lang)}</td><td className="n money">{formatKWD(x.balance, lang)}</td></tr>)}
          {!d.results.length && <tr><td colSpan={6} className="empty">{t('common.empty')}</td></tr>}</tbody></table></div>
      {d.count > d.page_size && <div className="row" style={{ marginTop: 8 }}><button className="btn sm" disabled={page === 1} onClick={() => setAt({ key, page: page - 1 })}>{t('common.back')}</button><button className="btn sm" disabled={page * d.page_size >= d.count} onClick={() => setAt({ key, page: page + 1 })}>{t('promo.more')}</button></div>}</>}</>
}

function CostCheck({ q }: { q: string }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const f = useFilter(false)
  const r = useQuery({ enabled: f.ready, queryKey: ['cost-check', q, f.params], queryFn: () => api<Cost>(`/accounting/cost-check${q}${f.params}`) })
  const d = r.data
  const v = (x: string | null) => (x == null ? '—' : formatKWD(x, lang))
  return <>{f.bar}<ErrorText error={r.error} />{d && <>
    <div className="grid stats"><Stat label={t('acr.stockValue')} value={formatKWD(d.value, lang)} />{d.ledger != null && <Stat label={t('acr.inBooks')} value={formatKWD(d.ledger, lang)} />}
      {d.difference != null && <Stat label={t('acr.difference')} value={<span className={d.difference === '0.000' ? '' : 'bad-text'}>{formatKWD(d.difference, lang)}</span>} />}<Stat label={t('acr.toReview')} value={d.found} /></div>
    <div className="tw" style={{ marginTop: 12 }}><table><thead><tr><th>{t('inv2.product')}</th><th>{t('acr.place')}</th><th className="n">{t('inv2.qty')}</th><th className="n">{t('acr.cost')}</th><th className="n">{t('acr.lastCost')}</th><th className="n">{t('inv2.salePrice')}</th><th>{t('acr.why')}</th></tr></thead>
      <tbody>{d.rows.map((x, i) => <tr key={i}><td>{nameOf(x, lang)}<div className="cap muted"><bdi>{x.sku}</bdi></div></td><td>{nameOf({ name_ar: x.branch_ar, name_en: x.branch_en }, lang)}{x.warehouse && ` · ${x.warehouse}`}</td><td className="n"><bdi>{Number(x.qty)}</bdi></td>
        <td className="n money">{v(x.cost)}</td><td className="n money">{v(x.last_cost)}</td><td className="n money">{v(x.price)}</td><td>{x.reasons.map((w) => <span key={w} className="pill warn">{t(`acr.r.${w}`)}</span>)}</td></tr>)}
        {!d.rows.length && <tr><td colSpan={7} className="empty">{t('acr.costOk')}</td></tr>}</tbody></table></div>
    {d.found > d.rows.length && <p className="cap muted">{t('acr.first', { n: d.rows.length })}</p>}</>}</>
}

function BooksCheck({ q }: { q: string }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const r = useQuery({ queryKey: ['books-check', q], gcTime: 0, queryFn: () => api<{ problems: Problem[] }>(`/accounting/books-check${q}`) })
  const rows = r.data?.problems
  const name = (c: string) => { const doc = /^(.*)_without_entry$/.exec(c); return doc ? t('acr.noEntry', { doc: t(`acr.doc.${doc[1]}`, { defaultValue: doc[1] }) }) : t(`acr.c.${c}`, { defaultValue: c }) }
  return <><div className="row" style={{ marginBottom: 12 }}><span className="grow small muted">{t('acr.checkHelp')}</span><button className="btn" disabled={r.isFetching} onClick={() => r.refetch()}><Icon name="refresh" />{t('acr.again')}</button></div>
    <ErrorText error={r.error} />{r.isFetching && !rows && <p className="muted">{t('common.loading')}</p>}
    {rows?.length === 0 && <div className="notice info"><Icon name="check" />{t('acr.checkOk')}</div>}
    {!!rows?.length && <div className="tw"><table><thead><tr><th>{t('acr.problem')}</th><th className="n">{t('acr.byDocs')}</th><th className="n">{t('acr.inBooks')}</th><th className="n">{t('acr.difference')}</th></tr></thead>
      <tbody>{rows.map((p) => <tr key={p.check}><td><b>{name(p.check)}</b>{p.documents && <div className="cap muted"><bdi>{p.documents.join(', ')}</bdi></div>}</td>
        {[p.expected, p.actual, p.difference].map((v, i) => <td key={i} className="n money">{v ? formatKWD(v, lang) : ''}</td>)}</tr>)}</tbody></table></div>}</>
}

function Settle({ q }: { q: string }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { can } = useAuth()
  const toast = useToast()
  const r = useQuery({ queryKey: ['method-settlements', q], queryFn: () => api<Methods>(`/accounting/method-settlements${q}`) })
  const [form, setForm] = useState<{ method_id: number; settled_on: string; gross: string; fees: string; reference: string } | null>(null)
  const [undo, setUndo] = useState<{ id: number; reason: string } | null>(null)
  const s = useSave<Methods>([['method-settlements'], ['cash-flow'], ['account-ledger']], () => { setForm(null); setUndo(null); toast(t('common.saved')) })
  const d = r.data
  return <><p className="small muted">{t('acr.settleHelp')}</p><ErrorText error={r.error} />
    {d && <>{d.ledger !== d.open && <div className="notice"><Icon name="alert" />{t('acr.settleOff', { a: formatKWD(d.open, lang), b: formatKWD(d.ledger, lang) })}</div>}
      <div className="tw"><table><thead><tr><th>{t('acr.method')}</th><th className="n">{t('acr.taken')}</th><th className="n">{t('acr.settled')}</th><th className="n">{t('fin.fees')}</th><th className="n">{t('acr.open')}</th><th /></tr></thead>
        <tbody>{d.methods.map((m) => <tr key={m.id}><td>{nameOf(m, lang)}</td>{[m.taken, m.settled, m.fees, m.open].map((v, i) => <td key={i} className="n money">{formatKWD(v, lang)}</td>)}
          <td>{can('accounting.journal.post') && Number(m.open) > 0 && <button className="btn sm" onClick={() => { s.reset(); setForm({ method_id: m.id, settled_on: today(), gross: m.open, fees: '', reference: '' }) }}>{t('acr.settle')}</button>}</td></tr>)}
          {!d.methods.length && <tr><td colSpan={6} className="empty">{t('acr.noMethods')}</td></tr>}</tbody></table></div>
      {d.rows.length > 0 && <div className="tw" style={{ marginTop: 14 }}><table><thead><tr><th>{t('acc.date')}</th><th>{t('acr.method')}</th><th>{t('fin.reference')}</th><th className="n">{t('fin.gross')}</th><th className="n">{t('fin.fees')}</th><th className="n">{t('fin.net')}</th><th /></tr></thead>
        <tbody>{d.rows.map((x) => <tr key={x.id}><td className="num">{x.settled_on}</td><td>{nameOf({ name_ar: x.method_ar, name_en: x.method_en }, lang)}</td><td><bdi>{x.reference}</bdi></td>{[x.gross, x.fees, x.net].map((v, i) => <td key={i} className="n money">{formatKWD(v, lang)}</td>)}
          <td>{x.cancelled ? <span className="pill mute">{t('acr.cancelled')}</span> : can('accounting.journal.reverse') && <button className="btn ghost sm" onClick={() => { s.reset(); setUndo({ id: x.id, reason: '' }) }}>{t('acr.undo')}</button>}</td></tr>)}</tbody></table></div>}</>}
    <Dialog open={!!form} title={t('acr.settle')} onClose={() => setForm(null)} busy={s.busy} onSubmit={() => s.save({ path: `/accounting/method-settlements${q}`, body: { ...form, fees: form!.fees || '0' } })}>
      {form && <><div className="two"><label className="field">{t('fin.gross')}<input className="input" dir="ltr" inputMode="decimal" required value={form.gross} onChange={(e) => setForm({ ...form, gross: e.target.value })} /></label>
        <label className="field">{t('fin.fees')}<input className="input" dir="ltr" inputMode="decimal" placeholder="0.000" value={form.fees} onChange={(e) => setForm({ ...form, fees: e.target.value })} /></label></div>
        <div className="two"><label className="field">{t('acc.date')}<input className="input" type="date" required max={today()} value={form.settled_on} onChange={(e) => setForm({ ...form, settled_on: e.target.value })} /></label>
          <label className="field">{t('fin.providerRef')}<input className="input" dir="ltr" required maxLength={80} value={form.reference} onChange={(e) => setForm({ ...form, reference: e.target.value })} /></label></div><ErrorText error={s.error} /></>}</Dialog>
    <Dialog open={!!undo} title={t('acr.undo')} onClose={() => setUndo(null)} busy={s.busy} submitLabel={t('acr.undo')} onSubmit={() => s.save({ path: `/accounting/method-settlements/${undo!.id}/cancel${q}`, body: { reason: undo!.reason } })}>
      {undo && <><p className="small muted">{t('acr.undoHelp')}</p><label className="field">{t('book.reason')}<input className="input" required value={undo.reason} onChange={(e) => setUndo({ ...undo, reason: e.target.value })} /></label><ErrorText error={s.error} /></>}</Dialog></>
}

function Chart({ q }: { q: string }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { can } = useAuth()
  const edit = can('accounting.setup')
  const toast = useToast()
  const r = useQuery({ queryKey: ['acc-setup', q], queryFn: () => api<Setup>(`/accounting/setup${q}`) })
  const [part, setPart] = useState<'accounts' | 'roles'>('accounts')
  const [tpl, setTpl] = useState<string | null>(null)
  const [add, setAdd] = useState<{ code: string; name_ar: string; name_en: string; parent_id: string } | null>(null)
  const [acc, setAcc] = useState<Acc | null>(null)
  const [role, setRole] = useState<{ role: string; label: string; account_id: string } | null>(null)
  const s = useSave<Setup>([['acc-setup'], ['accounts']], () => { setTpl(null); setAdd(null); setAcc(null); setRole(null); toast(t('common.saved')) })
  const d = r.data
  const of = new Map(d?.accounts.map((a) => [a.id, a]))
  const parents = d?.accounts.filter((a) => a.is_active && !a.used && !a.is_control && !d.roles.some((x) => x.account_id === a.id)) ?? []
  const fits = (id: number | null) => { const o = id ? of.get(id) : undefined; return d?.accounts.filter((a) => o && a.type === o.type && a.is_control === o.is_control && a.is_postable && a.is_active) ?? [] }
  const depth = (a: Acc): number => { const p = a.parent ? of.get(a.parent) : undefined; return p ? depth(p) + 1 : 0 }
  const chosen = d?.templates.find((x) => x.code === tpl)
  return <><div className="row" style={{ marginBottom: 12 }}><div className="seg">{(['accounts', 'roles'] as const).map((x) => <button key={x} type="button" className={part === x ? 'on' : ''} onClick={() => setPart(x)}>{t(`acr.part.${x}`)}</button>)}</div><span className="grow" />
    {edit && <><button className="btn" onClick={() => { s.reset(); setTpl(d?.templates[0].code ?? null) }}><Icon name="layers" />{t('acr.template')}</button>
      <button className="btn primary" onClick={() => { s.reset(); setAdd({ code: '', name_ar: '', name_en: '', parent_id: '' }) }}><Icon name="plus" />{t('acr.addAccount')}</button></>}</div>
    <ErrorText error={r.error} />
    {d && part === 'accounts' && <div className="tw"><table><thead><tr><th>{t('acr.code')}</th><th>{t('acr.name')}</th><th>{t('acr.type')}</th><th /></tr></thead><tbody>{d.accounts.map((a) => <tr key={a.id} className={edit ? 'click' : ''} onClick={edit ? () => { s.reset(); setAcc(a) } : undefined}>
      <td className="num">{a.code}</td><td style={{ paddingInlineStart: 12 + depth(a) * 16 }}>{a.is_postable ? nameOf(a, lang) : <b>{nameOf(a, lang)}</b>}</td><td>{t(`acr.ty.${a.type}`)}</td>
      <td>{a.is_control && <span className="pill info">{t('acr.control')}</span>}{!a.is_active && <span className="pill mute">{t('acr.stopped')}</span>}</td></tr>)}</tbody></table></div>}
    {d && part === 'roles' && <><p className="small muted">{t('acr.rolesHelp')}</p><div className="tw"><table><thead><tr><th>{t('acr.event')}</th><th>{t('acc.account')}</th><th /></tr></thead><tbody>{d.roles.map((x) => { const a = x.account_id ? of.get(x.account_id) : undefined
      return <tr key={x.role}><td>{nameOf(x, lang)}</td><td>{a ? <><bdi>{a.code}</bdi> {nameOf(a, lang)}</> : <span className="muted small">{t(`acr.fallback.${x.role}`, { defaultValue: '—' })}</span>}</td>
        <td>{edit && a && fits(a.id).length > 1 && <button className="btn sm" onClick={() => { s.reset(); setRole({ role: x.role, label: nameOf(x, lang), account_id: String(a.id) }) }}>{t('acr.change')}</button>}</td></tr> })}</tbody></table></div></>}
    <Dialog open={!!tpl} title={t('acr.template')} onClose={() => setTpl(null)} busy={s.busy} submitLabel={t('acr.addThese')} onSubmit={() => s.save({ path: `/accounting/setup/template${q}`, body: { template: tpl } })}>
      <p className="small muted">{t('acr.templateHelp')}</p><label className="field">{t('acr.activity')}<select className="input" value={tpl ?? ''} onChange={(e) => setTpl(e.target.value)}>{d?.templates.map((x) => <option key={x.code} value={x.code}>{nameOf(x, lang)}</option>)}</select></label>
      <div className="list">{chosen?.accounts.map((a) => <div className="li" key={a.code}><span className="grow"><bdi>{a.code}</bdi> {nameOf(a, lang)}</span>{a.added && <span className="pill good">{t('acr.added')}</span>}</div>)}</div>
      <div className="notice"><Icon name="alert" />{t('acr.accountantNote')}</div><ErrorText error={s.error} /></Dialog>
    <Dialog open={!!add} title={t('acr.addAccount')} onClose={() => setAdd(null)} busy={s.busy} onSubmit={() => s.save({ path: `/accounting/setup/accounts${q}`, body: { ...add, parent_id: Number(add!.parent_id), type: of.get(Number(add!.parent_id))?.type } })}>
      {add && <><label className="field">{t('acr.under')}<select className="input" required value={add.parent_id} onChange={(e) => setAdd({ ...add, parent_id: e.target.value })}><option value="">{t('acr.pick')}</option>{parents.filter((a) => !a.is_postable).map((a) => <option key={a.id} value={a.id}>{a.code} — {nameOf(a, lang)}</option>)}</select></label>
        <label className="field">{t('acr.code')}<input className="input" dir="ltr" required maxLength={20} pattern="[0-9][0-9.\-]*" value={add.code} onChange={(e) => setAdd({ ...add, code: e.target.value })} /></label>
        <div className="two"><label className="field">{t('acr.nameAr')}<input className="input" required value={add.name_ar} onChange={(e) => setAdd({ ...add, name_ar: e.target.value })} /></label><label className="field">{t('acr.nameEn')}<input className="input" dir="ltr" value={add.name_en} onChange={(e) => setAdd({ ...add, name_en: e.target.value })} /></label></div><ErrorText error={s.error} /></>}</Dialog>
    <Dialog open={!!acc} title={acc?.code ?? ''} onClose={() => setAcc(null)} busy={s.busy} onSubmit={() => s.save({ path: `/accounting/setup/accounts/${acc!.id}${q}`, method: 'PATCH', body: { name_ar: acc!.name_ar, name_en: acc!.name_en, is_active: acc!.is_active } })}>
      {acc && <><div className="two"><label className="field">{t('acr.nameAr')}<input className="input" required value={acc.name_ar} onChange={(e) => setAcc({ ...acc, name_ar: e.target.value })} /></label><label className="field">{t('acr.nameEn')}<input className="input" dir="ltr" value={acc.name_en} onChange={(e) => setAcc({ ...acc, name_en: e.target.value })} /></label></div>
        <label className="chk"><span>{t('common.active')}<small>{t('acr.activeHelp')}</small></span><input type="checkbox" className="sw" checked={acc.is_active} onChange={(e) => setAcc({ ...acc, is_active: e.target.checked })} /></label><ErrorText error={s.error} /></>}</Dialog>
    <Dialog open={!!role} title={role?.label ?? ''} onClose={() => setRole(null)} busy={s.busy} onSubmit={() => s.save({ path: `/accounting/setup/roles${q}`, body: { role: role!.role, account_id: Number(role!.account_id) } })}>
      {role && <><label className="field">{t('acr.postTo')}<select className="input" value={role.account_id} onChange={(e) => setRole({ ...role, account_id: e.target.value })}>{fits(d?.roles.find((x) => x.role === role.role)?.account_id ?? null).map((a) => <option key={a.id} value={a.id}>{a.code} — {nameOf(a, lang)}</option>)}</select></label>
        <p className="small muted">{t('acr.newOnly')}</p><div className="notice"><Icon name="alert" />{t('acr.accountantNote')}</div><ErrorText error={s.error} /></>}</Dialog></>
}
