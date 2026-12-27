/** Each supplier: how they did, their account, and the terms agreed with them. */
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import { useAuth } from '../auth'
import { ErrorText } from '../components/ErrorText'
import { useSave } from '../components/hooks'
import { Dialog, useToast } from '../components/ui'
import { formatKWD } from '../money'
import { useSuppliers, type Supplier } from './common'

type Perf = { supplier_id: number; received: string; receipts: number; returned: string; return_rate: string | null; orders: number; fill_rate: string | null; on_time: string | null; lead_days: number | null }
type Full = Supplier & { owed: string; over_limit: boolean; open_debit_notes: { id: number; number: string; open: string }[] }
type Statement = { from: string; to: string; opening: string; closing: string; rows: { date: string; kind: string; reference: string; amount: string; balance: string }[] }
const iso = (d: Date) => new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Kuwait' }).format(d)

export function Suppliers() {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const rows = useSuppliers()
  const [span, setSpan] = useState({ from: iso(new Date(Date.now() - 90 * 864e5)), to: iso(new Date()) })
  const [id, setId] = useState<number | null>(null)
  const { can } = useAuth()
  const account = (['inventory.order', 'inventory.order.approve', 'report.view.cost_profit'] as const).some((p) => can(p))
  const perf = useQuery({ queryKey: ['supplier-perf', span], queryFn: () => api<Perf[]>(`/purchasing/performance?from=${span.from}&to=${span.to}`) })
  const of = (s: Supplier) => perf.data?.find((p) => p.supplier_id === s.id)
  const pct = (v: string | null | undefined) => (v ? <bdi>{v}%</bdi> : '—')
  return <>
    <div className="row" style={{ marginBottom: 12 }}>{(['from', 'to'] as const).map((k) => <label className="row small" key={k}>{t(`stk.${k}`)}<input className="input" type="date" value={span[k]} onChange={(e) => e.target.value && setSpan({ ...span, [k]: e.target.value })} /></label>)}</div>
    <ErrorText error={perf.error} />
    <div className="tw"><table><thead><tr><th>{t('inv2.supplier')}</th><th className="n">{t('pur.bought')}</th><th className="n">{t('pur.orders')}</th><th className="n">{t('pur.onTime')}</th><th className="n">{t('pur.fillRate')}</th><th className="n">{t('pur.returnRate')}</th><th className="n">{t('pur.leadDays')}</th></tr></thead>
      <tbody>{rows.map((s) => { const p = of(s); return <tr key={s.id} className={account ? 'click' : undefined} onClick={account ? () => setId(s.id) : undefined}><td><bdi className="num muted">{s.code}</bdi> <b>{s.name}</b> <bdi className="cap muted">{s.phone}</bdi></td><td className="n money">{p ? formatKWD(p.received, lang) : '—'}</td><td className="n num">{p?.orders ?? '—'}</td>
        <td className="n">{pct(p?.on_time)}</td><td className="n">{pct(p?.fill_rate)}</td><td className="n">{pct(p?.return_rate)}</td><td className="n num">{p?.lead_days ?? '—'}</td></tr> })}
        {!rows.length && <tr><td colSpan={7} className="empty">{t('common.empty')}</td></tr>}</tbody></table></div>
    {id && <SupplierView key={id} id={id} span={span} onClose={() => setId(null)} />}
  </>
}

function SupplierView({ id, span, onClose }: { id: number; span: { from: string; to: string }; onClose: () => void }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { can } = useAuth()
  const toast = useToast()
  const [f, setF] = useState<Record<string, string> | null>(null)
  const s = useQuery({ queryKey: ['suppliers', 'one', id], queryFn: () => api<Full>(`/purchasing/suppliers/${id}`) })
  const st = useQuery({ queryKey: ['suppliers', 'statement', id, span], queryFn: () => api<Statement>(`/purchasing/suppliers/${id}/statement?from=${span.from}&to=${span.to}`) })
  const save = useSave<Full>([['suppliers']], () => { toast(t('common.saved')); setF(null) })
  const d = s.data
  if (!d) return <Dialog open title={t('common.loading')} onClose={onClose}><ErrorText error={s.error} /></Dialog>
  const field = (k: string, label: string, ltr = false, num = false) => <label className="field">{label}<input className="input" dir={ltr ? 'ltr' : undefined} inputMode={num ? 'decimal' : undefined} value={f![k]} onChange={(e) => setF({ ...f!, [k]: e.target.value })} required={k === 'name'} /></label>
  if (f) return <Dialog open title={d.name} onClose={() => setF(null)} busy={save.busy} onSubmit={() => save.save({ path: `/purchasing/suppliers/${id}`, method: 'PATCH', body: { ...f, credit_days: f.credit_days === '' ? null : Number(f.credit_days), credit_limit: f.credit_limit || null } })}>
    <div className="two">{field('name', t('common.name'))}{field('code', t('inv2.supNo'), true, true)}</div>{field('contact', t('pur.contact'))}<div className="two">{field('phone', t('org.phone'), true)}{field('email', t('pur.email'), true)}</div>
    <div className="two">{field('credit_days', t('pur.creditDays'), true, true)}{field('credit_limit', t('pur.creditLimit'), true, true)}</div><div className="two">{field('tax_number', t('pur.taxNumber'), true)}{field('address', t('org.address'))}</div>{field('notes', t('cust.notes'))}<ErrorText error={save.error} /></Dialog>
  return <Dialog open wide title={d.name} onClose={onClose}>
    <div className="row sb"><span>{t('pur.owed')}: <b className="money">{formatKWD(d.owed, lang)}</b>{d.over_limit && <> <span className="pill bad">{t('pur.overLimit')}</span></>}</span>
      {can('inventory.order') && <button type="button" className="btn sm" onClick={() => setF(Object.fromEntries((['name', 'code', 'contact', 'phone', 'email', 'credit_days', 'credit_limit', 'tax_number', 'address', 'notes'] as const).map((k) => [k, String(d[k] ?? '')])))}>{t('common.edit')}</button>}</div>
    <div className="small muted">{[d.contact, d.phone, d.email].filter(Boolean).join(' · ')}{d.credit_days !== null && <> · {t('pur.creditDays')}: {d.credit_days}</>}</div>
    {d.open_debit_notes.length > 0 && <div className="notice">{t('pur.openCredit')}: {d.open_debit_notes.map((n) => <span key={n.id}><bdi>{n.number}</bdi> {formatKWD(n.open, lang)} </span>)}</div>}
    <b>{t('pur.statement')}</b><ErrorText error={st.error} />
    <div className="tw"><table><thead><tr><th>{t('pur.date')}</th><th>{t('inv2.kind')}</th><th>{t('pur.reference')}</th><th className="n">{t('pur.amount')}</th><th className="n">{t('pur.balance')}</th></tr></thead>
      <tbody><tr><td><bdi>{st.data?.from}</bdi></td><td colSpan={3}>{t('pur.opening')}</td><td className="n money">{st.data && formatKWD(st.data.opening, lang)}</td></tr>
        {st.data?.rows.map((r, i) => <tr key={i}><td><bdi>{r.date}</bdi></td><td>{t(`pur.sk.${r.kind}`)}</td><td><bdi>{r.reference}</bdi></td><td className="n money"><bdi>{formatKWD(r.amount, lang)}</bdi></td><td className="n money"><bdi>{formatKWD(r.balance, lang)}</bdi></td></tr>)}
        <tr><td><bdi>{st.data?.to}</bdi></td><td colSpan={3}><b>{t('pur.closing')}</b></td><td className="n money"><b>{st.data && formatKWD(st.data.closing, lang)}</b></td></tr></tbody></table></div>
  </Dialog>
}
