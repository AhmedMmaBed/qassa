// Instalments: split what a customer owes on an invoice into dated parts, see them, remind over WhatsApp.
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from './api/client'
import { useAuth } from './auth'
import { ErrorText } from './components/ErrorText'
import { useSave } from './components/hooks'
import { Icon, useToast } from './components/ui'
import { formatKWD, fromFils } from './money'
import { safeFils } from './pages/POS'

export type PlanItem = { id: number; seq: number; due_date: string; amount: string; paid: string; left: string; status: 'paid' | 'partial' | 'due' | 'late' | 'written_off' }
export type Plan = { id: number; invoice_id: number; invoice_number: string; customer_id: number; customer_name: string; customer_phone: string
  note: string; created_at: string; count: number; left: string; late: string
  next: { seq: number; due_date: string; left: string; status: string } | null; items: PlanItem[] }

const iso = (d: Date) => d.toLocaleDateString('en-CA', { timeZone: 'Asia/Kuwait' })
export function addMonths(isoDate: string, n: number) {
  const [y, m, d] = isoDate.split('-').map(Number)
  const last = new Date(Date.UTC(y, m - 1 + n + 1, 0)).getUTCDate()
  return iso(new Date(Date.UTC(y, m - 1 + n, Math.min(d, last), 12)))
}
const addDays = (isoDate: string, n: number) => iso(new Date(new Date(isoDate + 'T12:00:00Z').getTime() + n * 864e5))
export function preview(total: string, parts: number, first: string, every: string) {
  const fils = safeFils(total)
  const each = fils / BigInt(parts)
  return Array.from({ length: parts }, (_, i) => ({
    seq: i + 1,
    due_date: every === 'month' ? addMonths(first, i) : addDays(first, i * (every === 'week' ? 7 : 14)),
    amount: fromFils(i === parts - 1 ? fils - each * BigInt(parts - 1) : each),
  }))
}
export const dateLabel = (d: string, lang: string) => new Date(d + 'T12:00:00Z').toLocaleDateString(lang === 'ar' ? 'ar-KW' : 'en-GB', { day: 'numeric', month: 'short', year: 'numeric' })
const pillOf: Record<PlanItem['status'], string> = { paid: 'good', partial: 'warn', due: '', late: 'bad', written_off: 'warn' }

export function StatusPill({ s }: { s: PlanItem['status'] }) {
  const { t } = useTranslation()
  return <span className={`pill ${pillOf[s]}`}>{t(`inst.st.${s}`)}</span>
}

/** Inside the invoice: the plan if there is one, else the button to make one (what is owed, a customer, permission). */
export function InvoiceInstallments({ invoiceId, balance, hasCustomer }: { invoiceId: number; balance: string; hasCustomer: boolean }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { can } = useAuth()
  const toast = useToast()
  const q = useQuery({ queryKey: ['inst', invoiceId], queryFn: () => api<{ plan: Plan | null }>(`/pos/invoices/${invoiceId}/installments`) })
  const [form, setForm] = useState<{ parts: number; first: string; every: string } | null>(null)
  const [key, setKey] = useState(() => crypto.randomUUID())
  const make = useSave<Plan>([['inst', invoiceId], ['installments']], () => { setForm(null); setKey(crypto.randomUUID()); toast(t('inst.made')) })
  const cancel = useSave<null>([['inst', invoiceId], ['installments']], () => toast(t('inst.cancelled')))
  const remind = useSave<{ to: string }>([], (r) => toast(t('inst.reminded', { to: r.to })))
  const plan = q.data?.plan
  const owes = safeFils(balance) > 0n
  if (plan) return (
    <div className="card" style={{ padding: 12 }}>
      <div className="row sb"><b>{t('inst.title')}</b>
        <span className="small">{t('inst.left')}: <b className="money">{formatKWD(plan.left, lang)}</b>
          {plan.late !== '0.000' && <> · <span className="pill bad">{t('inst.late')} {formatKWD(plan.late, lang)}</span></>}</span></div>
      <div className="tw"><table><thead><tr><th>#</th><th>{t('inst.due')}</th><th className="n">{t('inst.amount')}</th><th className="n">{t('inst.leftCol')}</th><th /></tr></thead>
        <tbody>{plan.items.map((i) => <tr key={i.id}><td>{i.seq}</td><td>{dateLabel(i.due_date, lang)}</td>
          <td className="n money">{formatKWD(i.amount, lang)}</td><td className="n money">{formatKWD(i.left, lang)}</td><td><StatusPill s={i.status} /></td></tr>)}</tbody></table></div>
      <ErrorText error={remind.error || cancel.error} />
      <div className="row">
        {plan.next && <button type="button" className="btn" disabled={remind.busy} onClick={() => remind.save({ path: `/pos/installments/${plan.id}/remind` })}><Icon name="whatsapp" />{t('inst.remind')}</button>}
        {can('pos.credit_sale') && <button type="button" className="btn ghost" disabled={cancel.busy}
          onClick={() => window.confirm(t('inst.cancelConfirm')) && cancel.save({ path: `/pos/invoices/${invoiceId}/installments`, method: 'DELETE' })}>{t('inst.cancel')}</button>}
      </div>
    </div>
  )
  if (!owes || !can('pos.credit_sale')) return null
  if (!form) return (
    <div className="row"><button type="button" className="btn" disabled={!hasCustomer} title={hasCustomer ? '' : t('errors.installments_need_customer')}
      onClick={() => setForm({ parts: 3, first: addMonths(iso(new Date()), 1), every: 'month' })}><Icon name="calendar" />{t('inst.make')}</button>
      {!hasCustomer && <span className="cap muted">{t('errors.installments_need_customer')}</span>}</div>
  )
  const rows = preview(balance, form.parts, form.first, form.every)
  return (
    <div className="card" style={{ padding: 12 }}>
      <b>{t('inst.make')} · {formatKWD(balance, lang)}</b>
      <div className="field">{t('inst.parts')}<div className="row">{[2, 3, 4, 6, 12].map((n) =>
        <button key={n} type="button" className={`btn sm ${form.parts === n ? 'primary' : ''}`} onClick={() => setForm({ ...form, parts: n })}>{n}</button>)}</div></div>
      <div className="two">
        <label className="field">{t('inst.first')}<input type="date" className="input" value={form.first} min={iso(new Date())} onChange={(e) => setForm({ ...form, first: e.target.value })} /></label>
        <label className="field">{t('inst.every')}<select className="input" value={form.every} onChange={(e) => setForm({ ...form, every: e.target.value })}>
          {['month', '2weeks', 'week'].map((k) => <option key={k} value={k}>{t(`inst.ev.${k}`)}</option>)}</select></label>
      </div>
      <div className="list">{rows.map((r) => <div className="li" key={r.seq}><span className="grow small">{t('inst.part', { n: r.seq })} · {dateLabel(r.due_date, lang)}</span><b className="money">{formatKWD(r.amount, lang)}</b></div>)}</div>
      <div className="small muted">{t('inst.help')}</div>
      <ErrorText error={make.error} />
      <div className="row">
        <button type="button" className="btn primary" disabled={make.busy || !form.first}
          onClick={() => make.save({ path: `/pos/invoices/${invoiceId}/installments`, idempotencyKey: key, body: { parts: form.parts, first_due: form.first, every: form.every } })}>{t('inst.save')}</button>
        <button type="button" className="btn ghost" onClick={() => setForm(null)}>{t('common.cancel')}</button>
      </div>
    </div>
  )
}
