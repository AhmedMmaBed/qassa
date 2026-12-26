import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import { ErrorText } from '../components/ErrorText'
import { Dialog, Head } from '../components/ui'
import { formatKWD } from '../money'

type Bill = { bill_id: number; number: string; supplier_ref: string; bill_date: string; due_date: string | null; amount: string; balance: string; overdue_days: number }
type Row = { supplier_id: number; supplier: string; phone: string; total: string; buckets: Record<string, string>; bills: Bill[] }
type Payables = { as_of: string; suppliers: Row[]; totals: Record<string, string>; grand_total: string }
const BUCKETS = [['not_due', 'notDue'], ['d0_30', 'd0_30'], ['d31_60', 'd31_60'], ['d61_90', 'd61_90'], ['d90_plus', 'd90']] as const

/** What the salon owes its suppliers, by age; a supplier opens to its unpaid bills. Reading only: bills are recorded and paid from the stock screen. */
export default function Payables() {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const q = useQuery({ queryKey: ['payables'], queryFn: () => api<Payables>('/inventory/payables') })
  const [open, setOpen] = useState<Row | null>(null)
  const d = q.data
  return (
    <>
      <Head title={t('nav.payables')} sub={t('inv2.payablesRpt.sub')} />
      <ErrorText error={q.error} />
      {q.isPending && <p className="muted">{t('common.loading')}</p>}
      {d && <div className="tw"><table><thead><tr><th>{t('inv2.supplier')}</th>{BUCKETS.map(([b, k]) => <th key={b} className="n">{t(`inv2.payablesRpt.${k}`)}</th>)}<th className="n">{t('inv2.payablesRpt.total')}</th></tr></thead>
        <tbody>{d.suppliers.map((r) => <tr key={r.supplier_id} className="click" onClick={() => setOpen(r)}>
          <td><b>{r.supplier}</b></td>
          {BUCKETS.map(([b]) => <td key={b} className="n money" style={b !== 'not_due' && Number(r.buckets[b]) > 0 ? { color: 'var(--danger)' } : undefined}>{Number(r.buckets[b]) > 0 ? formatKWD(r.buckets[b], lang) : '—'}</td>)}
          <td className="n money"><b>{formatKWD(r.total, lang)}</b></td></tr>)}
          {d.suppliers.length > 0 ? <tr><td><b>{t('inv2.payablesRpt.grand')}</b></td>{BUCKETS.map(([b]) => <td key={b} className="n money">{formatKWD(d.totals[b], lang)}</td>)}
            <td className="n money"><b>{formatKWD(d.grand_total, lang)}</b></td></tr>
            : <tr><td colSpan={7} className="empty">{t('common.empty')}</td></tr>}</tbody></table></div>}
      <Dialog open={!!open} title={open?.supplier ?? ''} onClose={() => setOpen(null)}>
        {open && <div className="list">{open.bills.map((b) => <div className="li" key={b.bill_id}>
          <div className="grow small"><b><bdi>{b.supplier_ref || b.number}</bdi></b> · <bdi>{b.bill_date}</bdi>
            <div className="cap muted">{b.due_date && <>{t('inv2.due')}: <bdi>{b.due_date}</bdi> · </>}{t('inv2.payablesRpt.of', { v: formatKWD(b.amount, lang) })}</div></div>
          {b.overdue_days > 0 && <span className="pill warn">{t('inv2.payablesRpt.overdue', { n: b.overdue_days })}</span>}
          <b className="money">{formatKWD(b.balance, lang)}</b></div>)}</div>}
      </Dialog>
    </>
  )
}
