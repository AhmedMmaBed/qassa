/** The rest of a customer's file: what they owe, what they bought, where they live, what they agreed to. */
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, type Customer } from '../api/client'
import { useAuth } from '../auth'
import { useBranch } from '../branch'
import { ErrorText } from '../components/ErrorText'
import { useSave } from '../components/hooks'
import { Dialog, Icon, nameOf, Stat, useToast } from '../components/ui'
import { useFeatures } from '../features'
import { formatKWD, fromFils, safeFils } from '../money'
import { Rounding } from '../till/Rounding'
import { cashExtra } from '../till/rounding'
import { useSalonSettings } from '../pages/Settings'
import { usePayMethods } from '../payMethods'
import { CustomerBox } from '../till/dialogs'

type Lang = 'ar' | 'en'
type Due = { id: number; number: string; date: string; total: string; due: string; due_on: string }
type Account = { owed: string; limit: string | null; left: string | null; days: number; aging: Record<string, string>; invoices: Due[]; own_limit: string | null; own_days: number | null; written_off?: string }
type Address = { id: number; label: string; details: string; phone: string; is_default: boolean }
const today = () => new Date().toLocaleDateString('en-CA', { timeZone: 'Asia/Kuwait' })
const BUCKETS = ['current', 'd30', 'd60', 'd90', 'older']

export function CustomerFile({ customer: c }: { customer: Customer }) {
  const { t } = useTranslation()
  const { has } = useFeatures()
  const { can } = useAuth()
  const tabs = [...(has('credit_limits') ? ['account'] : []), ...(has('customer_groups') ? ['history', 'addresses', 'consents'] : [])]
  const [tab, setTab] = useState(tabs[0] ?? '')
  const [merge, setMerge] = useState(false)
  if (!tabs.length) return null
  return <>
    <div className="tabs">{tabs.map((x) => <button type="button" key={x} className={tab === x ? 'on' : ''} onClick={() => setTab(x)}>{t(`crm.tab.${x}`)}</button>)}</div>
    {tab === 'account' && <AccountTab c={c} />}{tab === 'history' && <History c={c} />}{tab === 'addresses' && <Addresses c={c} />}{tab === 'consents' && <Consents c={c} />}
    {has('customer_groups') && can('customers.merge') && <button type="button" className="btn sm ghost" onClick={() => setMerge(true)}>{t('crm.merge')}</button>}
    {merge && <MergeDialog keep={c} onClose={() => setMerge(false)} />}
  </>
}

function AccountTab({ c }: { c: Customer }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as Lang
  const { can } = useAuth()
  const { branch } = useBranch()
  const toast = useToast()
  const q = useQuery({ queryKey: ['account', c.id], queryFn: () => api<Account>(`/customers/${c.id}/account`) })
  const set = useSalonSettings().data
  const own = (usePayMethods().data ?? []).filter((m) => m.is_active)
  const knetRef = set?.knet_reference !== false
  const [pay, setPay] = useState<{ method: string; amount: string; reference: string; key: string } | null>(null)
  const [terms, setTerms] = useState<{ credit_limit: string; payment_days: string } | null>(null)
  const [statement, setStatement] = useState(false)
  const paySave = useSave<{ paid: { number: string }[] }>([['account'], ['invoices'], ['session'], ['debtors'], ['statement']], (r) => { setPay(null); toast(t('crm.paidOn', { n: r.paid.length })) })
  const termSave = useSave<Account>([['account'], ['debtors']], () => { setTerms(null); toast(t('common.saved')) })
  const a = q.data
  if (!a) return <><ErrorText error={q.error} />{q.isPending && <p className="muted">{t('common.loading')}</p>}</>
  const needsRef = pay && (pay.method === 'transfer' || (pay.method === 'knet' && knetRef) || own.some((m) => pay.method === `custom:${m.id}` && m.needs_reference))
  const extra = pay ? cashExtra([pay], safeFils(a.owed), set?.cash_rounding) : 0n
  return <>
    <div className="grid stats"><Stat label={t('crm.owes')} value={formatKWD(a.owed, lang)} sub={t('crm.openInvoices', { n: a.invoices.length })} />
      <Stat label={t('crm.limit')} value={a.limit === null ? t('crm.noLimit') : formatKWD(a.limit, lang)} sub={a.left === null ? t('crm.dueIn', { n: a.days }) : `${t('crm.left')} ${formatKWD(a.left, lang)} · ${t('crm.dueIn', { n: a.days })}`} /></div>
    <div className="row"><button type="button" className="btn sm" onClick={() => setStatement(true)}><Icon name="file" />{t('crm.statement')}</button>
      {can('pos.sell') && branch && Number(a.owed) > 0 && <button type="button" className="btn sm primary" onClick={() => { paySave.reset(); setPay({ method: 'cash', amount: a.owed, reference: '', key: crypto.randomUUID() }) }}>{t('crm.pay')}</button>}
      {can('customers.credit') && <button type="button" className="btn sm" onClick={() => { termSave.reset(); setTerms({ credit_limit: a.own_limit ?? '', payment_days: a.own_days === null ? '' : String(a.own_days) }) }}>{t('crm.terms')}</button>}</div>
    {Number(a.written_off ?? 0) > 0 && <div className="notice warn"><Icon name="alert" /><span>{t('crm.writtenOff')} <b className="money">{formatKWD(a.written_off!, lang)}</b></span></div>}
    {Number(a.owed) > 0 && <><Aging aging={a.aging} />
      <div className="tw"><table><thead><tr><th>{t('inv.number')}</th><th>{t('crm.date')}</th><th>{t('crm.dueOn')}</th><th className="n">{t('pos.total')}</th><th className="n">{t('crm.rest')}</th></tr></thead><tbody>
        {a.invoices.map((i) => <tr key={i.id}><td><bdi>{i.number}</bdi></td><td className="num">{i.date}</td><td className="num">{i.due_on} {i.due_on < today() && <span className="pill bad">{t('crm.late')}</span>}</td><td className="n money">{formatKWD(i.total, lang)}</td><td className="n money"><b>{formatKWD(i.due, lang)}</b></td></tr>)}</tbody></table></div></>}
    {pay && <Dialog open title={t('crm.pay')} onClose={() => setPay(null)} busy={paySave.busy} onSubmit={() => paySave.save({ path: `/customers/${c.id}/payments`, idempotencyKey: pay.key, body: { branch_id: branch!.id, amount: fromFils(safeFils(pay.amount) + extra), reference: pay.reference, ...(extra ? { rounding: fromFils(extra) } : {}),
      ...(pay.method.startsWith('custom:') ? { method: 'custom', method_id: Number(pay.method.slice(7)) } : { method: pay.method }) } })}>
      <div className="two"><label className="field">{t('inv.method')}<select className="input" value={pay.method} onChange={(e) => setPay({ ...pay, method: e.target.value, key: crypto.randomUUID() })}>{['cash', 'knet', 'transfer'].map((m) => <option key={m} value={m}>{t(`pos.m.${m}`)}</option>)}{own.map((m) => <option key={m.id} value={`custom:${m.id}`}>{nameOf(m, lang)}</option>)}</select></label>
        <label className="field">{t('inv.amount')}<input className="input" dir="ltr" inputMode="decimal" required autoFocus value={pay.amount} onChange={(e) => setPay({ ...pay, amount: e.target.value, key: crypto.randomUUID() })} /></label></div>
      {needsRef && <label className="field">{t('pos.txRef')}<input className="input" dir="ltr" required value={pay.reference} onChange={(e) => setPay({ ...pay, reference: e.target.value, key: crypto.randomUUID() })} /></label>}
      <Rounding extra={extra} cash={safeFils(pay.amount) + extra} />
      <div className="small muted">{t('crm.payHelp')}</div><ErrorText error={paySave.error} /></Dialog>}
    {terms && <Dialog open title={t('crm.terms')} onClose={() => setTerms(null)} busy={termSave.busy} onSubmit={() => termSave.save({ path: `/customers/${c.id}/account`, method: 'PATCH', body: { credit_limit: terms.credit_limit || null, payment_days: terms.payment_days === '' ? null : Number(terms.payment_days) } })}>
      <div className="two"><label className="field">{t('crm.limit')}<input className="input" dir="ltr" inputMode="decimal" autoFocus value={terms.credit_limit} onChange={(e) => setTerms({ ...terms, credit_limit: e.target.value })} /></label>
        <label className="field">{t('crm.days')}<input className="input" type="number" min={0} max={365} value={terms.payment_days} onChange={(e) => setTerms({ ...terms, payment_days: e.target.value })} /></label></div>
      <div className="small muted">{t('crm.termsHelp')}</div><ErrorText error={termSave.error} /></Dialog>}
    {statement && <Statement c={c} onClose={() => setStatement(false)} />}
  </>
}

function Aging({ aging }: { aging: Record<string, string> }) {
  const { t, i18n } = useTranslation()
  return <div className="tw"><table><thead><tr>{BUCKETS.map((b) => <th key={b} className="n">{t(`crm.age.${b}`)}</th>)}</tr></thead><tbody><tr>{BUCKETS.map((b) => <td key={b} className="n money">{formatKWD(aging[b] ?? '0.000', i18n.language as Lang)}</td>)}</tr></tbody></table></div>
}

type SRow = { date: string; kind: string; number: string; debit: string; credit: string; balance: string }
function Statement({ c, onClose }: { c: Customer; onClose: () => void }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as Lang
  const { membership } = useAuth()
  const [span, setSpan] = useState({ from: `${today().slice(0, 4)}-01-01`, to: today() })
  const [printing, setPrinting] = useState(false)
  const q = useQuery({ queryKey: ['statement', c.id, span], placeholderData: (d) => d, queryFn: () => api<{ opening: string; closing: string; rows: SRow[] }>(`/customers/${c.id}/statement?from=${span.from}&to=${span.to}`) })
  const print = () => { setPrinting(true); window.addEventListener('afterprint', () => setPrinting(false), { once: true }); setTimeout(() => window.print(), 50) }
  const body = q.data && <div className="tw"><table><thead><tr><th>{t('crm.date')}</th><th>{t('crm.move')}</th><th className="n">{t('crm.debit')}</th><th className="n">{t('crm.credit')}</th><th className="n">{t('crm.balance')}</th></tr></thead><tbody>
    <tr><td className="num">{span.from}</td><td>{t('crm.opening')}</td><td /><td /><td className="n money">{formatKWD(q.data.opening, lang)}</td></tr>
    {q.data.rows.map((r, i) => <tr key={i}><td className="num">{r.date}</td><td>{t(`crm.k.${r.kind}`)} <bdi className="code">{r.number}</bdi></td><td className="n money">{Number(r.debit) ? formatKWD(r.debit, lang) : ''}</td><td className="n money">{Number(r.credit) ? formatKWD(r.credit, lang) : ''}</td><td className="n money">{formatKWD(r.balance, lang)}</td></tr>)}</tbody>
    <tfoot><tr><th colSpan={4}>{t('crm.closing')}</th><th className="n money">{formatKWD(q.data.closing, lang)}</th></tr></tfoot></table></div>
  return <Dialog open wide title={`${t('crm.statement')} · ${c.full_name}`} onClose={onClose}>
    <div className="row"><input type="date" className="input" style={{ width: 'auto' }} aria-label={t('ret.from')} value={span.from} onChange={(e) => e.target.value && setSpan({ ...span, from: e.target.value })} /><input type="date" className="input" style={{ width: 'auto' }} aria-label={t('ret.to')} value={span.to} onChange={(e) => e.target.value && setSpan({ ...span, to: e.target.value })} />
      <span className="grow" /><button type="button" className="btn sm" onClick={print}><Icon name="printer" />{t('inv.print')}</button></div>
    <ErrorText error={q.error} />{body}
    <div id="printArea" className="a4" hidden={!printing}>{printing && <><h2>{membership?.tenant_name}</h2><p><b>{t('crm.statement')}</b> · {c.company_name || c.full_name} · <bdi>{span.from} → {span.to}</bdi></p>{body}</>}</div></Dialog>
}

type Hist = { visits: number; spent: string; returned: string; last: string | null; count: number; top: { product_id: number; name_ar: string; name_en: string; times: number; total: string }[]; results: { id: number; number: string; date: string; branch: string; total: string; is_credit: boolean }[] }
function History({ c }: { c: Customer }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as Lang
  const [page, setPage] = useState(1)
  const q = useQuery({ queryKey: ['history', c.id, page], placeholderData: (d) => d, queryFn: () => api<Hist>(`/customers/${c.id}/history?page=${page}&page_size=10`) })
  const h = q.data
  if (!h) return <ErrorText error={q.error} />
  return <>
    <div className="grid stats"><Stat label={t('crm.visits')} value={<bdi>{h.visits}</bdi>} sub={h.last ? t('crm.last', { d: h.last }) : undefined} /><Stat label={t('crm.spent')} value={formatKWD(h.spent, lang)} sub={Number(h.returned) ? `${t('inv.returned')} ${formatKWD(h.returned, lang)}` : undefined} /></div>
    {h.top.length > 0 && <div><h3>{t('crm.top')}</h3><div className="row">{h.top.map((p) => <span className="pill info" key={p.product_id}>{nameOf(p, lang)} × <bdi>{p.times}</bdi></span>)}</div></div>}
    {h.results.length > 0 && <div className="tw"><table><tbody>{h.results.map((i) => <tr key={i.id}><td><bdi>{i.number}</bdi></td><td className="num">{i.date}</td><td>{i.branch}</td><td className="n money">{formatKWD(i.total, lang)}</td></tr>)}</tbody></table></div>}
    {h.count > 10 && <div className="row"><button type="button" className="btn sm" disabled={page === 1} onClick={() => setPage(page - 1)}>{t('common.back')}</button><button type="button" className="btn sm" disabled={page * 10 >= h.count} onClick={() => setPage(page + 1)}>{t('promo.more')}</button></div>}
  </>
}

function Addresses({ c }: { c: Customer }) {
  const { t } = useTranslation()
  const { can } = useAuth()
  const edit = can('customers.manage')
  const q = useQuery({ queryKey: ['addresses', c.id], queryFn: () => api<Address[]>(`/customers/${c.id}/addresses`) })
  const [f, setF] = useState<(Omit<Address, 'id'> & { id?: number }) | null>(null)
  const { save, busy, error } = useSave<unknown>([['addresses', c.id]], () => setF(null))
  return <>
    <div className="list">{q.data?.map((a) => <div className="li" key={a.id}><div className="grow"><b>{a.label || t('crm.address')}</b>{a.is_default && <> <span className="pill info">{t('crm.main')}</span></>}<div className="small">{a.details}</div>{a.phone && <bdi className="cap muted">{a.phone}</bdi>}</div>
      {edit && <><button type="button" className="btn sm" onClick={() => setF(a)}>{t('common.edit')}</button><button type="button" className="btn sm ghost danger" aria-label={t('common.delete')} disabled={busy} onClick={() => save({ path: `/customers/addresses/${a.id}`, method: 'DELETE' })}><Icon name="close" /></button></>}</div>)}
      {q.data?.length === 0 && <div className="small muted">{t('common.empty')}</div>}</div>
    {edit && !f && <button type="button" className="btn sm" onClick={() => setF({ label: '', details: '', phone: '', is_default: q.data?.length === 0 })}><Icon name="plus" />{t('crm.addAddress')}</button>}
    <ErrorText error={q.error || (f ? null : error)} />
    <Dialog open={!!f} title={t('crm.address')} onClose={() => setF(null)} busy={busy} onSubmit={() => { const { id, ...body } = f!; save({ path: id ? `/customers/addresses/${id}` : `/customers/${c.id}/addresses`, method: id ? 'PATCH' : 'POST', body }) }}>
      {f && <><div className="two"><label className="field">{t('crm.addressLabel')}<input className="input" maxLength={60} value={f.label} onChange={(e) => setF({ ...f, label: e.target.value })} /></label><label className="field">{t('org.phone')}<input className="input" dir="ltr" maxLength={20} value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} /></label></div>
        <label className="field">{t('crm.addressDetails')}<textarea className="input" required maxLength={300} value={f.details} onChange={(e) => setF({ ...f, details: e.target.value })} /></label>
        <label className="chk">{t('crm.main')}<input type="checkbox" className="sw" checked={f.is_default} onChange={(e) => setF({ ...f, is_default: e.target.checked })} /></label><ErrorText error={error} /></>}</Dialog>
  </>
}

function Consents({ c }: { c: Customer }) {
  const { t, i18n } = useTranslation()
  const q = useQuery({ queryKey: ['consents', c.id], queryFn: () => api<{ channel: string; given: boolean; source: string; at: string; by: string }[]>(`/customers/${c.id}/consents`) })
  return <div className="list"><ErrorText error={q.error} />{q.data?.map((e, i) => <div className="li" key={i}><span className={`pill ${e.given ? 'good' : 'mute'}`}>{t(e.given ? 'crm.agreed' : 'crm.refused')}</span><div className="grow">{t(`crm.channel.${e.channel}`)}<div className="cap muted">{new Date(e.at).toLocaleString(i18n.language === 'ar' ? 'ar-KW' : 'en-GB', { timeZone: 'Asia/Kuwait', dateStyle: 'medium', timeStyle: 'short' })}{e.by && ` · ${e.by}`}</div></div></div>)}
    {q.data?.length === 0 && <div className="small muted">{t('crm.noConsents')}</div>}</div>
}

/** `keep` stays; the other becomes part of it. There is no undo, so the names are shown side by side first. */
export function MergeDialog({ keep, other, onClose }: { keep: Pick<Customer, 'id' | 'full_name' | 'phone'>; other?: Pick<Customer, 'id' | 'full_name' | 'phone'>; onClose: () => void }) {
  const { t } = useTranslation()
  const toast = useToast()
  const [drop, setDrop] = useState<Customer | null>((other as Customer | undefined) ?? null)
  const [reason, setReason] = useState('')
  const [key] = useState(() => crypto.randomUUID())
  const { save, busy, error } = useSave<Customer>([['customers'], ['customer'], ['duplicates'], ['account'], ['history'], ['wallet']], () => { toast(t('crm.merged')); onClose() })
  return <Dialog open title={t('crm.merge')} onClose={onClose} busy={busy} submitLabel={t('crm.mergeGo')} onSubmit={drop ? () => save({ path: `/customers/${keep.id}/merge`, idempotencyKey: key, body: { other_id: drop.id, reason } }) : undefined}>
    <div className="li"><span className="pill good">{t('crm.stays')}</span><b>{keep.full_name}</b> <bdi className="muted">+{keep.phone}</bdi></div>
    <div className="field"><span className="pill bad">{t('crm.goes')}</span><CustomerBox customer={drop} inputId="merge-customer" onChange={(c) => { if (!c || c.id !== keep.id) setDrop(c) }} /></div>
    <label className="field">{t('book.reason')}<input className="input" required maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} /></label>
    <div className="notice bad"><Icon name="alert" />{t('crm.mergeHelp')}</div><ErrorText error={error} />
  </Dialog>
}

type Debtor = { id: number; name: string; phone: string; owed: string; limit: string | null; invoices: number; oldest: string; late: string; aging: Record<string, string> }
export function Debtors({ onOpen }: { onOpen: (id: number) => void }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as Lang
  const q = useQuery({ queryKey: ['debtors'], queryFn: () => api<Debtor[]>('/customers/debtors') })
  return <><ErrorText error={q.error} /><div className="tw"><table><thead><tr><th>{t('cust.name')}</th><th className="n">{t('crm.owes')}</th><th className="n">{t('crm.late')}</th><th className="n">{t('crm.limit')}</th>{BUCKETS.map((b) => <th key={b} className="n">{t(`crm.age.${b}`)}</th>)}</tr></thead><tbody>
    {q.data?.map((d) => <tr key={d.id} className="click" onClick={() => onOpen(d.id)}><td><b>{d.name}</b><div className="cap muted"><bdi>+{d.phone}</bdi></div></td><td className="n money"><b>{formatKWD(d.owed, lang)}</b></td><td className="n money">{Number(d.late) ? <span className="pill bad">{formatKWD(d.late, lang)}</span> : '—'}</td><td className="n money">{d.limit === null ? '—' : formatKWD(d.limit, lang)}</td>{BUCKETS.map((b) => <td key={b} className="n money">{Number(d.aging[b]) ? formatKWD(d.aging[b], lang) : ''}</td>)}</tr>)}
    {q.data?.length === 0 && <tr><td colSpan={9} className="empty">{t('crm.nobodyOwes')}</td></tr>}</tbody></table></div></>
}

type Dup = { why: string; customers: Pick<Customer, 'id' | 'full_name' | 'phone' | 'email' | 'created_at'>[] }
export function Duplicates() {
  const { t } = useTranslation()
  const q = useQuery({ queryKey: ['duplicates'], queryFn: () => api<Dup[]>('/customers/duplicates') })
  const [pick, setPick] = useState<{ keep: Dup['customers'][number]; other: Dup['customers'][number] } | null>(null)
  return <><ErrorText error={q.error} /><div className="notice info"><Icon name="info" />{t('crm.dupHelp')}</div>
    <div className="cards">{q.data?.map((g, i) => <div className="card" key={i}><span className="pill warn">{t(`crm.why.${g.why}`)}</span><div className="list">{g.customers.map((c) => <div className="li" key={c.id}><div className="grow"><b>{c.full_name}</b><div className="cap muted"><bdi>+{c.phone}</bdi> {c.email}</div></div>
      <button className="btn sm" onClick={() => setPick({ keep: c, other: g.customers.find((x) => x.id !== c.id)! })}>{t('crm.keepThis')}</button></div>)}</div></div>)}</div>
    {q.data?.length === 0 && <div className="empty">{t('crm.noDup')}</div>}
    {pick && <MergeDialog keep={pick.keep} other={pick.other} onClose={() => setPick(null)} />}</>
}

type Rules = { groups?: number[]; kind?: string; tags?: string[]; min_spent?: string; min_visits?: number; within_days?: number; away_days?: number; marketing?: boolean }
type Segment = { id: number; name: string; rules: Rules; count: number }
export function Segments({ onOpen }: { onOpen: (id: number) => void }) {
  const { t, i18n } = useTranslation()
  const { can } = useAuth()
  const edit = can('marketing.manage')
  const q = useQuery({ queryKey: ['segments'], queryFn: () => api<Segment[]>('/customers/segments') })
  const groups = useQuery({ queryKey: ['r-groups'], queryFn: () => api<{ id: number; name_ar: string; name_en: string }[]>('/retail/customer-groups') })
  const [f, setF] = useState<{ id?: number; name: string; rules: Rules } | null>(null)
  const [who, setWho] = useState<Segment | null>(null)
  const { save, busy, error, reset } = useSave<unknown>([['segments'], ['segment']], () => setF(null))
  const rule = (r: Rules) => setF((x) => x && { ...x, rules: { ...x.rules, ...r } })
  const n = (k: 'min_visits' | 'within_days' | 'away_days') => <label className="field">{t(`crm.rule.${k}`)}<input className="input" type="number" min={k === 'min_visits' ? 0 : 1} value={f?.rules[k] ?? ''} onChange={(e) => rule({ [k]: e.target.value ? Number(e.target.value) : undefined })} /></label>
  return <><ErrorText error={q.error} />{edit && <button className="btn sm primary" onClick={() => { reset(); setF({ name: '', rules: {} }) }}><Icon name="plus" />{t('crm.addSegment')}</button>}
    <div className="cards" style={{ marginTop: 10 }}>{q.data?.map((s) => <div className="card" key={s.id}><div className="row sb"><b>{s.name}</b><span className="pill info"><bdi>{s.count}</bdi></span></div>
      <div className="row"><button className="btn sm" onClick={() => setWho(s)}>{t('crm.who')}</button>{edit && <button className="btn sm ghost" onClick={() => { reset(); setF(s) }}>{t('common.edit')}</button>}</div></div>)}</div>
    {q.data?.length === 0 && <div className="empty">{t('crm.noSegments')}</div>}
    {f && <Dialog open title={f.id ? f.name : t('crm.addSegment')} onClose={() => setF(null)} busy={busy} onSubmit={() => save({ path: `/customers/segments${f.id ? `/${f.id}` : ''}`, method: f.id ? 'PATCH' : 'POST', body: { name: f.name, rules: JSON.parse(JSON.stringify(f.rules)) } })}>
      <label className="field">{t('common.name')}<input className="input" required maxLength={80} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
      <div className="two"><label className="field">{t('crm.rule.min_spent')}<input className="input" dir="ltr" inputMode="decimal" value={f.rules.min_spent ?? ''} onChange={(e) => rule({ min_spent: e.target.value || undefined })} /></label>{n('min_visits')}</div>
      <div className="two">{n('within_days')}{n('away_days')}</div>
      <div className="two"><label className="field">{t('crm.rule.kind')}<select className="input" value={f.rules.kind ?? ''} onChange={(e) => rule({ kind: e.target.value || undefined })}><option value="">{t('ret.all')}</option><option value="person">{t('crm.person')}</option><option value="company">{t('crm.company')}</option></select></label>
        <label className="field">{t('crm.tags')}<input className="input" value={f.rules.tags?.join('، ') ?? ''} onChange={(e) => rule({ tags: e.target.value ? e.target.value.split(/[,،]\s?/) : undefined })} /></label></div>
      {!!groups.data?.length && <div className="field">{t('ret.groups')}<div className="row">{groups.data.map((g) => { const on = !!f.rules.groups?.includes(g.id); return <button type="button" key={g.id} aria-pressed={on} className={`btn sm ${on ? 'primary' : ''}`} onClick={() => rule({ groups: on ? f.rules.groups!.filter((x) => x !== g.id) : [...(f.rules.groups ?? []), g.id] })}>{nameOf(g, i18n.language)}</button> })}</div></div>}
      <label className="chk">{t('crm.rule.marketing')}<input type="checkbox" className="sw" checked={!!f.rules.marketing} onChange={(e) => rule({ marketing: e.target.checked || undefined })} /></label>
      <ErrorText error={error} />{f.id && <button type="button" className="btn ghost sm danger" onClick={() => save({ path: `/customers/segments/${f.id}`, method: 'DELETE' })}>{t('common.delete')}</button>}</Dialog>}
    {who && <Members segment={who} onOpen={(id) => { setWho(null); onOpen(id) }} onClose={() => setWho(null)} />}</>
}

function Members({ segment, onOpen, onClose }: { segment: Segment; onOpen: (id: number) => void; onClose: () => void }) {
  const { t } = useTranslation()
  const [page, setPage] = useState(1)
  const q = useQuery({ queryKey: ['segment', segment.id, page], placeholderData: (d) => d, queryFn: () => api<{ count: number; results: { id: number; full_name: string; phone: string }[] }>(`/customers/segments/${segment.id}?page=${page}`) })
  return <Dialog open title={segment.name} onClose={onClose}><ErrorText error={q.error} /><div className="list">{q.data?.results.map((c) => <button type="button" key={c.id} className="li btn ghost" style={{ justifyContent: 'flex-start' }} onClick={() => onOpen(c.id)}><b>{c.full_name}</b> <bdi className="cap muted">+{c.phone}</bdi></button>)}{q.data?.count === 0 && <div className="empty">{t('common.empty')}</div>}</div>
    {(q.data?.count ?? 0) > 50 && <div className="row"><button type="button" className="btn sm" disabled={page === 1} onClick={() => setPage(page - 1)}>{t('common.back')}</button><button type="button" className="btn sm" disabled={page * 50 >= q.data!.count} onClick={() => setPage(page + 1)}>{t('promo.more')}</button></div>}</Dialog>
}
