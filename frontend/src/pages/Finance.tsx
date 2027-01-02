import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import { useAuth } from '../auth'
import { PolicyLine, PolicyNotice, type OnSheet } from '../accounting/Policies'
import { useBranch } from '../branch'
import { BankPick } from '../components/BankPick'
import { ErrorText } from '../components/ErrorText'
import { useSave } from '../components/hooks'
import { PrintSheet } from '../components/PrintSheet'
import { Dialog, Head, Icon, nameOf, Stat, useToast } from '../components/ui'
import { formatKWD } from '../money'
import { useOrg } from './Org'

type Acc = { id: number; code: string; name_ar: string; name_en: string; type: string; is_postable: boolean; is_control: boolean }
type Expense = { id: number; branch: number | null; expense_date: string; account_code: string; account_name_ar: string; account_name_en: string
  description: string; amount: string; paid_from: 'bank' | 'cash' | 'petty' | 'accrued'; reference: string; paid_on: string | null; paid_reference: string; cancelled: boolean }
type Asset = { id: number; name: string; acquired_on: string; cost: string; residual_value: string; life_months: number; monthly: string; accumulated: string; book_value: string; cancelled: boolean }
type Row = { account_id: number; code: string; name_ar: string; name_en: string; amount: string }
type Income = OnSheet & { from: string; to: string; revenue: Row[]; total_revenue: string; expenses: Row[]; total_expenses: string; gross_profit: string; net_profit: string }
type Balance = OnSheet & { as_of: string; assets: Row[]; total_assets: string; liabilities: Row[]; total_liabilities: string; equity: Row[]; unclosed_profit: string; total_equity: string; balanced: boolean }
type Check = { code: string; level: 'block' | 'reason' | 'info'; count: number | null; items?: string[]; role?: string; amount?: string; oldest?: string; expected?: string; actual?: string; difference?: string }
type Moves = Record<'opening' | 'received' | 'refunded' | 'other' | 'closing' | 'documents' | 'difference', string> & { earned?: string; used?: string; kept?: string; expired?: string }
type Deferred = { packages: Moves; deposits: Moves
  open_packages: { id: number; customer: string; name_ar: string; name_en: string; invoice: string; sold: string; sessions: number; left: number; owed: string; expires_on: string; expired: boolean }[]
  open_deposits: { id: number; customer: string; reference: string; paid: string; owed: string; visit: string }[] }
type Closing = { ended: boolean; checks: Check[]; year: string; date: string; result: string; outcome: 'profit' | 'loss' | 'nil'; closed: boolean; open_periods: number
  lines: { code: string; name_ar: string; name_en: string; debit: string; credit: string }[] }
type Year = { id: number; name: string; start_date: string; end_date: string; closing_entry: string | null; periods: { id: number; number: number; start_date: string; end_date: string; status: 'open' | 'closed' }[] }
type Version = { id: number; kind: string; params: Record<string, string>; note: string; sha256: string; created_at: string; created_by: string }

const today = () => new Date().toLocaleDateString('en-CA', { timeZone: 'Asia/Kuwait' })
const thisYear = () => today().slice(0, 4)
const span = (p: Record<string, string>) => p.from ? `${p.from} → ${p.to}` : Object.values(p).join(' → ')   // the server returns the keys in any order

function useEntity() {
  const org = useOrg()
  const e = org.data?.legal_entities[0]
  return { e, q: e ? `?legal_entity_id=${e.id}` : '' }
}

/** What was found before closing a month or a year: what blocks it, what needs a written reason, and what is only shown. */
function Checks({ rows }: { rows: Check[] }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  if (!rows.length) return <div className="notice good"><Icon name="check" />{t('fin.checksClear')}</div>
  const name = (c: Check) => i18n.exists(`fin.chk.${c.code}`) ? t(`fin.chk.${c.code}`, { n: c.count }) : t('fin.chk.missing_entry', { n: c.count, d: c.code.replace('_without_entry', '').replace(/_/g, ' ') })
  return <div className="list">{rows.map((c, i) => <div className="li" key={i}>
    <div className="grow small"><div>{name(c)}{c.role && <> — {t(`fin.role.${c.role}`)}</>}</div>
      {c.items && <div className="cap muted num" dir="ltr">{c.items.join(' · ')}</div>}
      {c.difference && <div className="cap muted">{t('fin.chkDiff', { a: formatKWD(c.actual!, lang), e: formatKWD(c.expected!, lang), d: formatKWD(c.difference, lang) })}</div>}
      {c.amount && <div className="cap muted">{formatKWD(c.amount, lang)}{c.oldest && <> · {t('fin.chkOldest')} <bdi>{c.oldest}</bdi></>}</div>}</div>
    <span className={`pill ${{ block: 'bad', reason: 'warn', info: 'mute' }[c.level]}`}>{t(`fin.lvl.${c.level}`)}</span></div>)}
    {rows.some((c) => c.code.startsWith('estimate_') && c.level === 'info') && <div className="small muted">{t('fin.estimatesReopen')}</div>}</div>
}

/** Take back a document entered by mistake: its entries are reversed, the document stays and is marked cancelled. */
function CancelDoc({ kind, doc, onClose }: { kind: 'expenses' | 'assets' | 'settlements'; doc: { id: number; label: string } | null; onClose: () => void }) {
  const { t } = useTranslation()
  const toast = useToast()
  const [reason, setReason] = useState('')
  const [key, setKey] = useState(() => crypto.randomUUID())
  const s = useSave<unknown>([[kind]], () => { close(); toast(t('fin.cancelDone')) })
  const close = () => { setReason(''); setKey(crypto.randomUUID()); s.reset(); onClose() }
  return <Dialog open={!!doc} title={t('fin.cancelQ')} onClose={close} busy={s.busy} submitLabel={t('fin.cancelConfirm')}
    onSubmit={() => s.save({ path: `/accounting/${kind}/${doc!.id}/cancel`, idempotencyKey: key, body: { reason } })}>
    <div className="small"><b>{doc?.label}</b></div>
    <div className="small muted">{t('fin.cancelHelp')}</div>
    <label className="field">{t('book.reason')}<input className="input" value={reason} onChange={(ev) => setReason(ev.target.value)} minLength={3} required /></label>
    <ErrorText error={s.error} />
  </Dialog>
}

export function Expenses() {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { can } = useAuth()
  const { branch } = useBranch()
  const toast = useToast()
  const { e, q } = useEntity()
  const list = useQuery({ enabled: !!e, queryKey: ['expenses', e?.id], queryFn: () => api<Expense[]>(`/accounting/expenses${q}`) })
  const accs = useQuery({ enabled: !!e, queryKey: ['accounts', e?.id], queryFn: () => api<Acc[]>(`/accounting/accounts${q}`) })
  const [form, setForm] = useState<{ expense_date: string; account_id: string; description: string; amount: string; paid_from: string; reference: string; branch: boolean; bank_id?: number | null } | null>(null)
  const [pay, setPay] = useState<{ x: Expense; paid_on: string; reference: string; bank_id?: number | null } | null>(null)
  const [key, setKey] = useState(() => crypto.randomUUID())
  const done = () => { setForm(null); setPay(null); setKey(crypto.randomUUID()); toast(t('common.saved')) }
  const s = useSave<Expense>([['expenses']], done)
  const expenseAccs = (accs.data ?? []).filter((a) => a.type === 'expense' && a.is_postable && !a.is_control)
  const open = (list.data ?? []).filter((x) => x.paid_from === 'accrued' && !x.paid_on && !x.cancelled)
  const [month, setMonth] = useState(() => today().slice(0, 7))
  const rows = (list.data ?? []).filter((x) => x.expense_date.startsWith(month))
  const live = rows.filter((x) => !x.cancelled)
  const [cancel, setCancel] = useState<{ id: number; label: string } | null>(null)
  const total = live.reduce((a, x) => a + Number(x.amount), 0)
  const byAcc = Object.values(live.reduce<Record<string, { name: string; v: number }>>((m, x) => {
    const k = x.account_code; m[k] = m[k] ?? { name: lang === 'en' ? x.account_name_en : x.account_name_ar, v: 0 }; m[k].v += Number(x.amount); return m
  }, {})).sort((a, b) => b.v - a.v)
  return (
    <>
      <Head title={t('nav.expenses')} sub={t('fin.monthTotal', { v: formatKWD(total.toFixed(3), lang) })}>
        <input type="month" className="input" style={{ width: 'auto' }} value={month} onChange={(ev) => setMonth(ev.target.value || today().slice(0, 7))} />
        {can('accounting.journal.post') && <button className="btn primary" onClick={() => { s.reset(); setForm({ expense_date: today(), account_id: String(expenseAccs[0]?.id ?? ''), description: '', amount: '', paid_from: 'bank', reference: '', branch: true }) }}><Icon name="plus" />{t('fin.addExpense')}</button>}
      </Head>
      <ErrorText error={list.error} />
      {open.length > 0 && <div className="notice"><Icon name="clock" />{t('fin.accruedOpen', { n: open.length, v: formatKWD(open.reduce((a, x) => a + Number(x.amount), 0).toFixed(3), lang) })}</div>}
      <div className="grid" style={{ gridTemplateColumns: 'minmax(0,3fr) minmax(220px,1fr)', gap: 14, alignItems: 'start' }}>
      <div className="tw"><table><thead><tr><th>{t('acc.date')}</th><th>{t('acc.account')}</th><th>{t('fin.description')}</th><th>{t('fin.paidFrom')}</th><th className="n">{t('inv.amount')}</th><th /></tr></thead>
        <tbody>{rows.map((x) => <tr key={x.id}>
          <td className="num">{x.expense_date}</td><td><span className="num">{x.account_code}</span> {lang === 'en' ? x.account_name_en : x.account_name_ar}</td>
          <td>{x.description}{x.reference && <div className="cap muted">{x.reference}</div>}</td>
          <td><span className={`pill ${x.paid_from === 'accrued' && !x.paid_on ? 'warn' : 'mute'}`}>{t(`fin.pf.${x.paid_from}`)}</span>{x.paid_from === 'accrued' && x.paid_on && <div className="cap muted">{t('fin.paidOn', { d: x.paid_on })}</div>}</td>
          <td className="n money">{formatKWD(x.amount, lang)}</td>
          <td>{x.cancelled ? <span className="pill bad">{t('fin.cancelled')}</span> : <span className="row">
            {x.paid_from === 'accrued' && !x.paid_on && can('accounting.journal.post') && <button className="btn sm" onClick={() => { s.reset(); setPay({ x, paid_on: today(), reference: '' }) }}>{t('inv2.pay')}</button>}
            {can('accounting.journal.reverse') && <button className="btn sm ghost" onClick={() => setCancel({ id: x.id, label: `${x.description} · ${formatKWD(x.amount, lang)}` })}>{t('fin.cancelDoc')}</button>}</span>}</td></tr>)}
          {rows.length === 0 && <tr><td colSpan={6} className="empty">{t('common.empty')}</td></tr>}</tbody></table></div>
      <div className="card"><h2 style={{ marginBottom: 10 }}>{t('fin.byAccount')}</h2>
        <div className="list">{byAcc.map((a) => <div key={a.name}><div className="row sb small"><span>{a.name}</span><b className="money">{formatKWD(a.v.toFixed(3), lang)}</b></div>
          <div style={{ height: 8, borderRadius: 9, background: 'var(--surface-2)', marginTop: 4 }}><div style={{ height: 8, borderRadius: 9, background: 'var(--brand)', width: `${(a.v / (byAcc[0]?.v || 1)) * 100}%` }} /></div></div>)}
          {byAcc.length === 0 && <div className="small muted">{t('common.empty')}</div>}</div></div>
      </div>
      <CancelDoc kind="expenses" doc={cancel} onClose={() => setCancel(null)} />
      <Dialog open={!!form} title={t('fin.addExpense')} onClose={() => setForm(null)} busy={s.busy}
        onSubmit={() => s.save({ path: `/accounting/expenses${q}`, idempotencyKey: key, body: { ...form, account_id: Number(form!.account_id), branch_id: form!.branch || ['cash', 'petty'].includes(form!.paid_from) ? branch?.id : null } })}>
        {form && <>
          <div className="two">
            <label className="field">{t('acc.date')}<input className="input" type="date" value={form.expense_date} onChange={(ev) => setForm({ ...form, expense_date: ev.target.value })} required /></label>
            <label className="field">{t('inv.amount')} (KWD)<input className="input" dir="ltr" inputMode="decimal" value={form.amount} onChange={(ev) => setForm({ ...form, amount: ev.target.value })} required /></label>
          </div>
          <label className="field">{t('acc.account')}<select className="input" value={form.account_id} onChange={(ev) => setForm({ ...form, account_id: ev.target.value })}>
            {expenseAccs.map((a) => <option key={a.id} value={a.id}>{a.code} — {nameOf(a, lang)}</option>)}</select></label>
          <label className="field">{t('fin.description')}<input className="input" value={form.description} onChange={(ev) => setForm({ ...form, description: ev.target.value })} required /></label>
          <div className="two">
            <label className="field">{t('fin.paidFrom')}<select className="input" value={form.paid_from} onChange={(ev) => setForm({ ...form, paid_from: ev.target.value })}>
              {['bank', 'cash', 'petty', 'accrued'].map((x) => <option key={x} value={x}>{t(`fin.pf.${x}`)}</option>)}</select></label>
            <label className="field">{t('fin.reference')}<input className="input" dir="ltr" value={form.reference} onChange={(ev) => setForm({ ...form, reference: ev.target.value })} /></label>
          </div>
          {form.paid_from === 'bank' && <BankPick entity={e?.id} value={form.bank_id} onChange={(bank_id) => setForm({ ...form, bank_id })} />}
          {['cash', 'petty'].includes(form.paid_from) ? <div className="cap muted">{t('fin.cashBranch', { b: branch ? nameOf(branch, lang) : '' })}</div> :
            <label className="chk">{t('fin.forBranch', { b: branch ? nameOf(branch, lang) : '' })}<input type="checkbox" className="sw" checked={form.branch} onChange={(ev) => setForm({ ...form, branch: ev.target.checked })} /></label>}
          <ErrorText error={s.error} />
        </>}
      </Dialog>
      <Dialog open={!!pay} title={t('inv2.pay')} onClose={() => setPay(null)} busy={s.busy}
        onSubmit={() => s.save({ path: `/accounting/expenses/${pay!.x.id}/pay`, idempotencyKey: key, body: { paid_on: pay!.paid_on, reference: pay!.reference, bank_id: pay!.bank_id } })}>
        {pay && <>
          <div className="small muted">{pay.x.description} · {formatKWD(pay.x.amount, lang)}</div>
          <div className="two">
            <label className="field">{t('acc.date')}<input className="input" type="date" value={pay.paid_on} onChange={(ev) => setPay({ ...pay, paid_on: ev.target.value })} required /></label>
            <label className="field">{t('pos.transferRef')}<input className="input" dir="ltr" value={pay.reference} onChange={(ev) => setPay({ ...pay, reference: ev.target.value })} required /></label>
          </div>
          <BankPick entity={e?.id} value={pay.bank_id} onChange={(bank_id) => setPay({ ...pay, bank_id })} />
          <ErrorText error={s.error} />
        </>}
      </Dialog>
    </>
  )
}

export function Assets() {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { can, membership } = useAuth()
  const wholeCompany = !!membership?.all_branches   // the server refuses new assets and depreciation to a member of some branches
  const toast = useToast()
  const { e, q } = useEntity()
  const list = useQuery({ enabled: !!e, queryKey: ['assets', e?.id], queryFn: () => api<Asset[]>(`/accounting/assets${q}`) })
  const [form, setForm] = useState<{ name: string; acquired_on: string; in_service_on: string; cost: string; residual_value: string; life_months: number; paid_from: string; reference: string; bank_id?: number | null } | null>(null)
  const [month, setMonth] = useState(today().slice(0, 7))
  const [key, setKey] = useState(() => crypto.randomUUID())
  const s = useSave<Asset>([['assets']], () => { setForm(null); setKey(crypto.randomUUID()); toast(t('common.saved')) })
  const dep = useSave<{ posted: number; already_posted: number; total: string }>([['assets']], (r) => toast(t('fin.depDone', { n: r.posted, a: r.already_posted, v: formatKWD(r.total, lang) })))
  const rows = list.data ?? []
  const live = rows.filter((x) => !x.cancelled)
  const [cancel, setCancel] = useState<{ id: number; label: string } | null>(null)
  const post = can('accounting.journal.post')
  return (
    <>
      <Head title={t('nav.assets')} sub={t('fin.assetSub')}>
        {post && wholeCompany && <button className="btn primary" onClick={() => { s.reset(); setForm({ name: '', acquired_on: today(), in_service_on: '', cost: '', residual_value: '0', life_months: 60, paid_from: 'bank', reference: '' }) }}><Icon name="plus" />{t('fin.addAsset')}</button>}
      </Head>
      <div className="grid stats" style={{ marginBottom: 14 }}>
        <Stat label={t('fin.totalCost')} value={formatKWD(live.reduce((a, x) => a + Number(x.cost), 0).toFixed(3), lang)} />
        <Stat label={t('fin.accDep')} value={formatKWD(live.reduce((a, x) => a + Number(x.accumulated), 0).toFixed(3), lang)} />
        <Stat label={t('fin.bookValue')} value={formatKWD(live.reduce((a, x) => a + Number(x.book_value), 0).toFixed(3), lang)} />
      </div>
      {post && wholeCompany && <div className="card row" style={{ marginBottom: 14 }}>
        <span className="grow small">{t('fin.depHelp')}</span>
        <input className="input" type="month" style={{ width: 'auto' }} value={month} onChange={(ev) => setMonth(ev.target.value)} />
        <button className="btn" disabled={dep.busy} onClick={() => dep.save({ path: `/accounting/depreciation${q}`, body: { month } })}>{t('fin.runDep')}</button>
      </div>}
      <ErrorText error={list.error || dep.error} />
      <div className="tw"><table><thead><tr><th>{t('fin.asset')}</th><th>{t('fin.acquired')}</th><th className="n">{t('fin.cost')}</th><th>{t('fin.life')}</th><th className="n">{t('fin.monthly')}</th><th className="n">{t('fin.accDep')}</th><th className="n">{t('fin.bookValue')}</th><th /></tr></thead>
        <tbody>{rows.map((a) => <tr key={a.id}><td><b>{a.name}</b></td><td className="num">{a.acquired_on}</td><td className="n money">{formatKWD(a.cost, lang)}</td>
          <td>{t('fin.months', { n: a.life_months })}</td><td className="n money">{formatKWD(a.monthly, lang)}</td><td className="n money">{formatKWD(a.accumulated, lang)}</td><td className="n money">{a.cancelled ? '' : formatKWD(a.book_value, lang)}</td>
          <td>{a.cancelled ? <span className="pill bad">{t('fin.cancelled')}</span> : can('accounting.journal.reverse') &&
            <button className="btn sm ghost" onClick={() => setCancel({ id: a.id, label: `${a.name} · ${formatKWD(a.cost, lang)}` })}>{t('fin.cancelDoc')}</button>}</td></tr>)}
          {rows.length === 0 && <tr><td colSpan={8} className="empty">{t('common.empty')}</td></tr>}</tbody></table></div>
      <CancelDoc kind="assets" doc={cancel} onClose={() => setCancel(null)} />
      <Dialog open={!!form} title={t('fin.addAsset')} onClose={() => setForm(null)} busy={s.busy} onSubmit={() => s.save({ path: `/accounting/assets${q}`, idempotencyKey: key, body: { ...form, in_service_on: form!.in_service_on || null } })}>
        {form && <>
          <label className="field">{t('fin.asset')}<input className="input" value={form.name} onChange={(ev) => setForm({ ...form, name: ev.target.value })} required /></label>
          <div className="two">
            <label className="field">{t('fin.acquired')}<input className="input" type="date" value={form.acquired_on} onChange={(ev) => setForm({ ...form, acquired_on: ev.target.value })} required /></label>
            <label className="field">{t('fin.cost')} (KWD)<input className="input" dir="ltr" inputMode="decimal" value={form.cost} onChange={(ev) => setForm({ ...form, cost: ev.target.value })} required /></label>
          </div>
          <div className="two">
            <label className="field">{t('fin.inService')}<input className="input" type="date" min={form.acquired_on} value={form.in_service_on} onChange={(ev) => setForm({ ...form, in_service_on: ev.target.value })} /></label>
            <div className="cap muted" style={{ alignSelf: 'end' }}>{t('fin.inServiceHelp')}</div>
          </div>
          <div className="two">
            <label className="field">{t('fin.lifeMonths')}<input className="input" type="number" min={1} value={form.life_months} onChange={(ev) => setForm({ ...form, life_months: Number(ev.target.value) })} /></label>
            <label className="field">{t('fin.residual')}<input className="input" dir="ltr" inputMode="decimal" value={form.residual_value} onChange={(ev) => setForm({ ...form, residual_value: ev.target.value })} /></label>
          </div>
          <div className="two">
            <label className="field">{t('fin.paidFrom')}<select className="input" value={form.paid_from} onChange={(ev) => setForm({ ...form, paid_from: ev.target.value })}>
              <option value="bank">{t('fin.pf.bank')}</option><option value="payable">{t('fin.pf.payable')}</option></select></label>
            <label className="field">{t('fin.reference')}<input className="input" dir="ltr" value={form.reference} onChange={(ev) => setForm({ ...form, reference: ev.target.value })} /></label>
          </div>
          {form.paid_from === 'bank' && <BankPick entity={e?.id} value={form.bank_id} onChange={(bank_id) => setForm({ ...form, bank_id })} />}
          {form.cost && form.life_months > 0 && <div className="small muted">{t('fin.preview', { v: formatKWD(((Number(form.cost) - Number(form.residual_value || 0)) / form.life_months).toFixed(3), lang) })}</div>}
          <div className="cap muted">{t('fin.capPolicy')}</div>
          <ErrorText error={s.error} />
        </>}
      </Dialog>
    </>
  )
}

export function Settlements() {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { can } = useAuth()
  const toast = useToast()
  const { e, q } = useEntity()
  const data = useQuery({ enabled: !!e, queryKey: ['settlements', e?.id], queryFn: () => api<{ status: { channel: string; account: string; open_balance: string; last_settlement: string | null }[]
    settlements: { id: number; channel: string; settled_on: string; gross: string; fees: string; net: string; reference: string; cancelled: boolean }[] }>(`/accounting/settlements${q}`) })
  const [cancel, setCancel] = useState<{ id: number; label: string } | null>(null)
  const [form, setForm] = useState<{ channel: string; settled_on: string; gross: string; fees: string; refunds: string; reference: string; bank_id?: number | null } | null>(null)
  const [key, setKey] = useState(() => crypto.randomUUID())
  const s = useSave<unknown>([['settlements']], () => { setForm(null); setKey(crypto.randomUUID()); toast(t('common.saved')) })
  return (
    <>
      <Head title={t('nav.settlements')} sub={t('fin.setSub')}>
        {can('accounting.journal.post') && <button className="btn primary" onClick={() => { s.reset(); setForm({ channel: 'knet', settled_on: today(), gross: '', fees: '', refunds: '', reference: '' }) }}><Icon name="plus" />{t('fin.addSettlement')}</button>}
      </Head>
      <ErrorText error={data.error} />
      <div className="grid stats" style={{ marginBottom: 14 }}>{data.data?.status.map((x) => <Stat key={x.channel} label={t('fin.openIn', { c: t(`fin.ch.${x.channel}`) })}
        value={<>{formatKWD(x.open_balance, lang)}<div className="cap muted">{x.last_settlement ? t('fin.lastSettled', { d: x.last_settlement }) : t('fin.neverSettled')}</div></>} />)}</div>
      <div className="notice info"><Icon name="info" />{t('fin.setRule')}</div>
      <div className="tw"><table><thead><tr><th>{t('acc.date')}</th><th>{t('fin.channel')}</th><th>{t('fin.reference')}</th><th className="n">{t('fin.gross')}</th><th className="n">{t('fin.fees')}</th><th className="n">{t('fin.net')}</th><th /></tr></thead>
        <tbody>{data.data?.settlements.map((x) => <tr key={x.id}><td className="num">{x.settled_on}</td><td>{t(`fin.ch.${x.channel}`)}</td><td className="code">{x.reference}</td>
          <td className="n money">{formatKWD(x.gross, lang)}</td><td className="n money">{formatKWD(x.fees, lang)}</td><td className="n money">{formatKWD(x.net, lang)}</td>
          <td>{x.cancelled ? <span className="pill bad">{t('fin.cancelled')}</span> : can('accounting.journal.reverse') &&
            <button className="btn sm ghost" onClick={() => setCancel({ id: x.id, label: `${x.reference} · ${formatKWD(x.gross, lang)}` })}>{t('fin.cancelDoc')}</button>}</td></tr>)}
          {data.data?.settlements.length === 0 && <tr><td colSpan={7} className="empty">{t('common.empty')}</td></tr>}</tbody></table></div>
      <CancelDoc kind="settlements" doc={cancel} onClose={() => setCancel(null)} />
      <Dialog open={!!form} title={t('fin.addSettlement')} onClose={() => setForm(null)} busy={s.busy} onSubmit={() => s.save({ path: `/accounting/settlements${q}`, idempotencyKey: key, body: { ...form, refunds: form!.refunds || '0' } })}>
        {form && <>
          <div className="two">
            <label className="field">{t('fin.channel')}<select className="input" value={form.channel} onChange={(ev) => setForm({ ...form, channel: ev.target.value })}>
              <option value="knet">{t('fin.ch.knet')}</option><option value="gateway">{t('fin.ch.gateway')}</option></select></label>
            <label className="field">{t('acc.date')}<input className="input" type="date" value={form.settled_on} onChange={(ev) => setForm({ ...form, settled_on: ev.target.value })} required /></label>
          </div>
          <div className="two">
            <label className="field">{t('fin.gross')}<input className="input" dir="ltr" inputMode="decimal" value={form.gross} onChange={(ev) => setForm({ ...form, gross: ev.target.value })} required /></label>
            <label className="field">{t('fin.fees')}<input className="input" dir="ltr" inputMode="decimal" value={form.fees} onChange={(ev) => setForm({ ...form, fees: ev.target.value })} /></label>
          </div>
          <label className="field">{t('fin.refundsDeducted')}<input className="input" dir="ltr" inputMode="decimal" value={form.refunds} onChange={(ev) => setForm({ ...form, refunds: ev.target.value })} /></label>
          <div className="cap muted">{t('fin.refundsHelp')}</div>
          <label className="field">{t('fin.providerRef')}<input className="input" dir="ltr" value={form.reference} onChange={(ev) => setForm({ ...form, reference: ev.target.value })} required /></label>
          <BankPick entity={e?.id} value={form.bank_id} onChange={(bank_id) => setForm({ ...form, bank_id })} />
          {form.gross && <div className="small muted">{t('fin.bankGets', { v: formatKWD((Number(form.gross) - Number(form.fees || 0) - Number(form.refunds || 0)).toFixed(3), lang) })}</div>}
          <ErrorText error={s.error} />
        </>}
      </Dialog>
    </>
  )
}

function Lines({ rows, lang }: { rows: Row[]; lang: 'ar' | 'en' }) {
  return <>{rows.map((r) => <div className="r" key={r.account_id}><span><span className="num muted">{r.code}</span> {lang === 'en' ? r.name_en : r.name_ar}</span><span className="money">{formatKWD(r.amount, lang)}</span></div>)}</>
}

function DeferredView({ d, lang }: { d: Deferred; lang: 'ar' | 'en' }) {
  const { t } = useTranslation()
  const part = (kind: 'packages' | 'deposits', keys: (keyof Moves)[]) => {
    const m = d[kind]
    const agrees = Number(m.difference) === 0
    return <div className="card stmt"><h2>{t(`fin.def.${kind}`)}</h2>
      {keys.filter((k) => k !== 'other' || Number(m.other)).map((k) => <div className="r" key={k}><span>{t(`fin.def.${k}`)}</span><span className="money">{formatKWD(m[k]!, lang)}</span></div>)}<hr />
      <div className="r"><b>{t('fin.def.closing')}</b><b className="money">{formatKWD(m.closing, lang)}</b></div>
      {!!Number(m.expired) && <div className="r"><span>{t('fin.def.expired')}</span><span className="money">{formatKWD(m.expired!, lang)}</span></div>}
      <div className="r"><span>{t('fin.def.documents')}</span><span className="money">{formatKWD(m.documents, lang)}</span></div>
      <div className="r"><span className={`pill ${agrees ? 'good' : 'bad'}`}>{agrees ? t('fin.def.agrees') : t('fin.def.differs', { v: formatKWD(m.difference, lang) })}</span></div></div>
  }
  return <>
    <div className="notice info"><Icon name="info" />{t('fin.def.help')}</div>
    <div className="cards" style={{ marginBottom: 14 }}>{part('packages', ['opening', 'received', 'earned', 'refunded', 'other'])}{part('deposits', ['opening', 'received', 'used', 'refunded', 'kept', 'other'])}</div>
    <div className="tw"><table><thead><tr><th>{t('fin.def.customer')}</th><th>{t('fin.def.what')}</th><th className="n">{t('fin.def.left')}</th><th className="n">{t('fin.def.sold')}</th><th className="n">{t('fin.def.owed')}</th><th>{t('fin.def.until')}</th></tr></thead>
      <tbody>{d.open_packages.map((p) => <tr key={`p${p.id}`}><td>{p.customer}</td><td>{nameOf(p, lang)}<div className="cap muted num">{p.invoice}</div></td><td className="n num"><bdi>{p.left} / {p.sessions}</bdi></td>
        <td className="n money">{formatKWD(p.sold, lang)}</td><td className="n money">{formatKWD(p.owed, lang)}</td><td className="num">{p.expires_on}{p.expired && <> <span className="pill warn">{t('fin.def.isExpired')}</span></>}</td></tr>)}
        {d.open_deposits.map((p) => <tr key={`d${p.id}`}><td>{p.customer}</td><td>{t('fin.def.deposit')}<div className="cap muted num">{p.reference}</div></td><td /><td className="n money">{formatKWD(p.paid, lang)}</td><td className="n money">{formatKWD(p.owed, lang)}</td><td className="num">{p.visit}</td></tr>)}
        {!d.open_packages.length && !d.open_deposits.length && <tr><td colSpan={6} className="empty">{t('common.empty')}</td></tr>}</tbody></table></div>
  </>
}

export function Statements() {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { can } = useAuth()
  const toast = useToast()
  const { e, q } = useEntity()
  const [tab, setTab] = useState<'pl' | 'bs' | 'deferred' | 'versions'>('pl')
  const [range, setRange] = useState({ from: `${thisYear()}-01-01`, to: today(), as_of: today() })
  const pl = useQuery({ enabled: !!e && tab === 'pl', queryKey: ['is', e?.id, range.from, range.to], queryFn: () => api<Income>(`/accounting/income-statement${q}&from=${range.from}&to=${range.to}`) })
  const bs = useQuery({ enabled: !!e && tab === 'bs', queryKey: ['bs', e?.id, range.as_of], queryFn: () => api<Balance>(`/accounting/balance-sheet${q}&as_of=${range.as_of}`) })
  const df = useQuery({ enabled: !!e && tab === 'deferred', queryKey: ['deferred', e?.id, range.from, range.to], queryFn: () => api<Deferred>(`/accounting/deferred-revenue${q}&from=${range.from}&to=${range.to}`) })
  const vers = useQuery({ enabled: !!e && tab === 'versions', queryKey: ['versions', e?.id], queryFn: () => api<Version[]>(`/accounting/report-versions${q}`) })
  const [note, setNote] = useState('')
  const [view, setView] = useState<number | null>(null)
  const one = useQuery({ enabled: !!view, queryKey: ['version', view], queryFn: () => api<{ data: Income & Balance & { checks: Check[]; reason: string }; kind: string; intact: boolean; sha256: string; params: Record<string, string> }>(`/accounting/report-versions/${view}`) })
  const fz = useSave<{ id: number; sha256: string }>([['versions']], () => { setNote(''); toast(t('fin.frozen')) })
  const freeze = () => fz.save({ path: `/accounting/report-versions${q}`, body: tab === 'pl'
    ? { kind: 'income_statement', params: { from: range.from, to: range.to }, note } : { kind: 'balance_sheet', params: { as_of: range.as_of }, note } })
  const statement = (d: Income | Balance | undefined, kind: string) => !d ? null : kind === 'income_statement' || 'revenue' in d ? (() => {
    const x = d as Income
    return <div className="card stmt">
      <b>{t('fin.revenue')}</b><Lines rows={x.revenue} lang={lang} /><div className="r"><b>{t('fin.totalRevenue')}</b><b className="money">{formatKWD(x.total_revenue, lang)}</b></div><hr />
      <b>{t('fin.expenses')}</b><Lines rows={x.expenses} lang={lang} /><div className="r"><b>{t('fin.totalExpenses')}</b><b className="money">{formatKWD(x.total_expenses, lang)}</b></div><hr />
      <div className="r"><span>{t('fin.grossProfit')}</span><span className="money">{formatKWD(x.gross_profit, lang)}</span></div>
      <div className="r"><b>{t('fin.netProfit')}</b><b className="money" style={{ color: Number(x.net_profit) < 0 ? 'var(--danger)' : undefined }}>{formatKWD(x.net_profit, lang)}</b></div><PolicyLine x={x} />
    </div>
  })() : (() => {
    const x = d as Balance
    return <div className="card stmt">
      <b>{t('fin.assets')}</b><Lines rows={x.assets} lang={lang} /><div className="r"><b>{t('fin.totalAssets')}</b><b className="money">{formatKWD(x.total_assets, lang)}</b></div><hr />
      <b>{t('fin.liabilities')}</b><Lines rows={x.liabilities} lang={lang} /><div className="r"><b>{t('fin.totalLiabilities')}</b><b className="money">{formatKWD(x.total_liabilities, lang)}</b></div><hr />
      <b>{t('fin.equity')}</b><Lines rows={x.equity} lang={lang} />
      {x.unclosed_profit !== '0.000' && <div className="r"><span>{t('fin.unclosedProfit')}</span><span className="money">{formatKWD(x.unclosed_profit, lang)}</span></div>}
      <div className="r"><b>{t('fin.totalEquity')}</b><b className="money">{formatKWD(x.total_equity, lang)}</b></div>
      <div className="r"><span className={`pill ${x.balanced ? 'good' : 'bad'}`}>{t(x.balanced ? 'acc.balanced' : 'acc.unbalanced')}</span></div><PolicyLine x={x} />
    </div>
  })()
  const between = (p: Record<string, string>) => p.as_of ? t('sheet.asOf', { d: p.as_of }) : t('sheet.between', { a: p.from, b: p.to })
  const shown = tab === 'pl' ? pl.data && statement(pl.data, 'income_statement') : tab === 'bs' ? bs.data && statement(bs.data, 'balance_sheet')
    : tab === 'deferred' ? df.data && <DeferredView d={df.data} lang={lang} /> : null
  return (
    <>
      <Head title={t('nav.statements')} sub={t('fin.stSub')}>
        {shown && <PrintSheet title={t(`fin.tab.${tab}`)} period={between(tab === 'bs' ? { as_of: range.as_of } : { from: range.from, to: range.to })} note={t('sheet.draft')}>{shown}</PrintSheet>}
      </Head>
      <div className="notice"><Icon name="alert" />{t('fin.draftNote')}</div>
      <PolicyNotice />
      <div className="tabs">{(['pl', 'bs', 'deferred', 'versions'] as const).map((x) => <button key={x} className={tab === x ? 'on' : ''} onClick={() => setTab(x)}>{t(`fin.tab.${x}`)}</button>)}</div>
      {tab !== 'versions' && <div className="row" style={{ marginBottom: 14 }}>
        {tab !== 'bs' ? <>
          <label className="field">{t('acc.from')}<input className="input" type="date" value={range.from} onChange={(ev) => setRange({ ...range, from: ev.target.value })} /></label>
          <label className="field">{t('acc.to')}<input className="input" type="date" value={range.to} onChange={(ev) => setRange({ ...range, to: ev.target.value })} /></label>
        </> : <label className="field">{t('fin.asOf')}<input className="input" type="date" value={range.as_of} onChange={(ev) => setRange({ ...range, as_of: ev.target.value })} /></label>}
        {tab !== 'deferred' && can('accounting.journal.post') && <>
          <input className="input" style={{ width: 220 }} placeholder={t('fin.versionNote')} value={note} onChange={(ev) => setNote(ev.target.value)} />
          <button className="btn" disabled={fz.busy} onClick={freeze}><Icon name="shield" />{t('fin.freeze')}</button></>}
      </div>}
      <ErrorText error={pl.error || bs.error || df.error || fz.error || vers.error} />
      {shown}
      {tab === 'versions' && <div className="tw"><table><thead><tr><th>#</th><th>{t('fin.kind')}</th><th>{t('fin.params')}</th><th>{t('cust.notes')}</th><th>{t('fin.by')}</th><th>SHA-256</th></tr></thead>
        <tbody>{vers.data?.map((v) => <tr key={v.id} className="click" onClick={() => setView(v.id)}><td className="num">{v.id}</td><td>{t(`fin.k.${v.kind}`)}</td>
          <td className="small num">{span(v.params)}</td><td className="small">{v.note}</td><td className="small">{v.created_by}<div className="cap muted">{new Date(v.created_at).toLocaleString(lang === 'ar' ? 'ar-KW' : 'en-GB', { timeZone: 'Asia/Kuwait' })}</div></td>
          <td className="code small" dir="ltr">{v.sha256.slice(0, 12)}…</td></tr>)}
          {vers.data?.length === 0 && <tr><td colSpan={6} className="empty">{t('common.empty')}</td></tr>}</tbody></table></div>}
      <Dialog open={!!view} wide title={one.data ? `${t(`fin.k.${one.data.kind}`)} · ${span(one.data.params)}` : ''} onClose={() => setView(null)}>
        {one.data && <>
          <div className="row sb"><span className={`pill ${one.data.intact ? 'good' : 'bad'}`}>{t(one.data.intact ? 'fin.intact' : 'fin.tampered')}</span>
            {['income_statement', 'balance_sheet'].includes(one.data.kind) && <PrintSheet title={t(`fin.k.${one.data.kind}`)} period={between(one.data.params)}
              note={`${t('sheet.version', { n: view })} · ${t(one.data.intact ? 'fin.intact' : 'fin.tampered')} · SHA-256 \u2066${one.data.sha256}\u2069`}>{statement(one.data.data, one.data.kind)}</PrintSheet>}</div>
          {one.data.kind === 'xbrl' ? <div className="small muted">{t('fin.xbrlFrozen')}</div> : one.data.kind === 'period_close'
            ? <>{one.data.data.reason && <div className="small">{t('book.reason')}: {one.data.data.reason}</div>}<Checks rows={one.data.data.checks} /></> : statement(one.data.data, one.data.kind)}
        </>}
      </Dialog>
    </>
  )
}

export function Periods() {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { can } = useAuth()
  const toast = useToast()
  const { e, q } = useEntity()
  const years = useQuery({ enabled: !!e, queryKey: ['periods', e?.id], queryFn: () => api<Year[]>(`/accounting/periods${q}`) })
  const [reopen, setReopen] = useState<{ id: number; reason: string } | null>(null)
  const [closeYear, setCloseYear] = useState<Year | null>(null)
  const [closing, setClosing] = useState<{ id: number; name: string } | null>(null)
  const [why, setWhy] = useState('')
  const checks = useQuery({ enabled: !!closing, queryKey: ['checklist', closing?.id], staleTime: 0, gcTime: 0, queryFn: () => api<Check[]>(`/accounting/periods/${closing!.id}/checklist`) })
  const blocked = (rows?: Check[]) => !!rows?.some((c) => c.level === 'block')
  const needsWhy = (rows?: Check[]) => !!rows?.some((c) => c.level === 'reason')
  const whyField = <label className="field">{t('fin.closeWhy')}<input className="input" value={why} onChange={(ev) => setWhy(ev.target.value)} minLength={3} maxLength={300} required /></label>
  const [reopenYear, setReopenYear] = useState<{ y: Year; reason: string } | null>(null)
  const preview = useQuery({ enabled: !!closeYear, queryKey: ['closing', closeYear?.id], queryFn: () => api<Closing>(`/accounting/years/${closeYear!.id}/close${q}`) })
  const s = useSave<unknown>([['periods'], ['closing'], ['checklist'], ['versions']], () => { setClosing(null); setWhy(''); setReopen(null); setCloseYear(null); setReopenYear(null); toast(t('common.saved')) })
  const allowed = can('accounting.period.close')
  const month = (d: string) => new Date(d + 'T00:00:00').toLocaleDateString(lang === 'ar' ? 'ar-KW' : 'en-GB', { month: 'long', year: 'numeric' })
  return (
    <>
      <Head title={t('nav.periods')} sub={t('fin.perSub')} />
      <PolicyNotice />
      <ErrorText error={years.error || s.error} />
      {years.data?.map((y) => <div className="card" key={y.id} style={{ marginBottom: 14 }}>
        <div className="row sb"><h2>{t('fin.fy', { n: y.name })} <span className="small muted"><bdi>{y.start_date}</bdi> → <bdi>{y.end_date}</bdi></span></h2>
          {y.closing_entry ? <span className="row"><span className="pill good">{t('fin.yearClosed', { n: y.closing_entry })}</span>
            {allowed && <button className="btn sm ghost" onClick={() => { s.reset(); setReopenYear({ y, reason: '' }) }}>{t('fin.reopenYear')}</button>}</span>
            : allowed && <button className="btn sm" onClick={() => { s.reset(); setWhy(''); setCloseYear(y) }}>{t('fin.closeYear')}</button>}</div>
        <div className="cards" style={{ gridTemplateColumns: 'repeat(auto-fill,minmax(170px,1fr))' }}>{y.periods.map((p) => <div className="li" key={p.id} style={{ border: '1px solid var(--line)', borderRadius: 12 }}>
          <div className="grow"><b className="small">{month(p.start_date)}</b><div><span className={`pill ${p.status === 'closed' ? 'mute' : 'good'}`}>{t(`fin.ps.${p.status}`)}</span></div></div>
          {allowed && (p.status === 'open'
            ? <button className="btn sm" onClick={() => { s.reset(); setWhy(''); setClosing({ id: p.id, name: month(p.start_date) }) }}>{t('fin.close')}</button>
            : <button className="btn sm ghost" onClick={() => { s.reset(); setReopen({ id: p.id, reason: '' }) }}>{t('fin.reopen')}</button>)}
        </div>)}</div>
      </div>)}
      <Dialog open={!!closing} title={t('fin.closeMonthQ', { n: closing?.name })} onClose={() => setClosing(null)} busy={s.busy} submitLabel={t('fin.close')}
        onSubmit={checks.data && !blocked(checks.data) ? () => s.save({ path: `/accounting/periods/${closing!.id}/close`, body: { reason: why } }) : undefined}>
        <ErrorText error={checks.error} />
        {checks.data && <><Checks rows={checks.data} />
          {blocked(checks.data) ? <div className="notice bad">{t('fin.closeBlocked')}</div> : needsWhy(checks.data) && whyField}</>}
        <ErrorText error={s.error} />
      </Dialog>
      <Dialog open={!!reopen} title={t('fin.reopen')} onClose={() => setReopen(null)} busy={s.busy} onSubmit={() => s.save({ path: `/accounting/periods/${reopen!.id}/reopen`, body: { reason: reopen!.reason } })}>
        {reopen && <><div className="small muted">{t('fin.reopenHelp')}</div>
          <label className="field">{t('book.reason')}<input className="input" value={reopen.reason} onChange={(ev) => setReopen({ ...reopen, reason: ev.target.value })} required /></label>
          <ErrorText error={s.error} /></>}
      </Dialog>
      <Dialog open={!!closeYear} title={closeYear ? t('fin.closeYearQ', { n: closeYear.name }) : ''} onClose={() => setCloseYear(null)} busy={s.busy}
        submitLabel={t('fin.closeYear')} onSubmit={preview.data?.ended && !blocked(preview.data.checks) ? () => s.save({ path: `/accounting/years/${closeYear!.id}/close`, body: { reason: why } }) : undefined}>
        <div className="small">{t('fin.closeYearHelp')}</div>
        <ErrorText error={preview.error} />
        {preview.data && <>
          {!preview.data.ended && <div className="notice bad">{t('errors.year_not_ended')}</div>}
          <Checks rows={preview.data.checks} />
          {blocked(preview.data.checks) ? <div className="notice bad">{t('fin.closeBlocked')}</div> : preview.data.ended && needsWhy(preview.data.checks) && whyField}
          {preview.data.open_periods > 0 && <div className="notice">{t('fin.openPeriodsWillClose', { n: preview.data.open_periods })}</div>}
          <div className="tw"><table><thead><tr><th>{t('acc.account')}</th><th className="n">{t('acc.debit')}</th><th className="n">{t('acc.credit')}</th></tr></thead>
            <tbody>{preview.data.lines.map((l) => <tr key={l.code}><td><span className="num muted">{l.code}</span> {lang === 'en' ? l.name_en : l.name_ar}</td>
              <td className="n money">{Number(l.debit) ? formatKWD(l.debit, lang) : ''}</td><td className="n money">{Number(l.credit) ? formatKWD(l.credit, lang) : ''}</td></tr>)}
              {preview.data.lines.length === 0 && <tr><td colSpan={3} className="empty">{t('common.empty')}</td></tr>}</tbody></table></div>
          <div className="row sb"><b>{t(`fin.outcome.${preview.data.outcome}`)}</b><b className="money">{formatKWD(preview.data.result, lang)}</b></div>
        </>}
        <ErrorText error={s.error} />
      </Dialog>
      <Dialog open={!!reopenYear} title={reopenYear ? t('fin.reopenYearQ', { n: reopenYear.y.name }) : ''} onClose={() => setReopenYear(null)} busy={s.busy}
        submitLabel={t('fin.reopenYear')} onSubmit={() => s.save({ path: `/accounting/years/${reopenYear!.y.id}/reopen${q}`, body: { reason: reopenYear!.reason } })}>
        {reopenYear && <><div className="small muted">{t('fin.reopenYearHelp')}</div>
          <label className="field">{t('book.reason')}<input className="input" value={reopenYear.reason} onChange={(ev) => setReopenYear({ ...reopenYear, reason: ev.target.value })} required /></label>
          <ErrorText error={s.error} /></>}
      </Dialog>
    </>
  )
}
