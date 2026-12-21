// Who owes instalments and when: late first, then the next due. One tap opens the invoice to collect, or reminds on WhatsApp.
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import { useBranch } from '../branch'
import { ErrorText } from '../components/ErrorText'
import { useSave } from '../components/hooks'
import { Head, Icon, useToast } from '../components/ui'
import { dateLabel, type Plan } from '../installments'
import { formatKWD, fromFils } from '../money'
import { safeFils } from './POS'

export default function Installments() {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const toast = useToast()
  const { branch } = useBranch()
  const [show, setShow] = useState<'late' | 'open' | 'all'>('open')
  const q = useQuery({ queryKey: ['installments', branch?.id, show], enabled: !!branch,
    queryFn: () => api<Plan[]>(`/pos/installments?show=${show}&branch_id=${branch!.id}`) })
  const remind = useSave<{ to: string }>([], (r) => toast(t('inst.reminded', { to: r.to })))
  const rows = q.data ?? []
  const left = rows.reduce((a, r) => a + safeFils(r.left), 0n)
  const late = rows.reduce((a, r) => a + safeFils(r.late), 0n)
  return (
    <>
      <Head title={t('nav.installments')} sub={t('inst.sub')}>
        <div className="row">{(['late', 'open', 'all'] as const).map((k) =>
          <button key={k} type="button" className={`btn sm ${show === k ? 'primary' : ''}`} onClick={() => setShow(k)}>{t(`inst.show.${k}`)}</button>)}</div>
      </Head>
      <div className="row" style={{ marginBottom: 12 }}>
        <div className="card" style={{ padding: 12 }}><div className="cap muted">{t('inst.left')}</div><b className="money">{formatKWD(fromFils(left), lang)}</b></div>
        <div className="card" style={{ padding: 12 }}><div className="cap muted">{t('inst.late')}</div><b className="money" style={{ color: late > 0n ? 'var(--bad)' : undefined }}>{formatKWD(fromFils(late), lang)}</b></div>
      </div>
      <ErrorText error={q.error || remind.error} />
      <div className="tw"><table><thead><tr><th>{t('cust.name')}</th><th>{t('inv.number')}</th><th>{t('inst.next')}</th><th className="n">{t('inst.nextAmount')}</th>
        <th className="n">{t('inst.left')}</th><th className="n">{t('inst.late')}</th><th /></tr></thead>
        <tbody>{rows.map((r) => <tr key={r.id}>
          <td>{r.customer_name}<div className="cap muted" dir="ltr">{r.customer_phone}</div></td>
          <td className="num"><Link to={`/invoices?open=${r.invoice_id}`}>{r.invoice_number}</Link></td>
          <td>{r.next ? <>{dateLabel(r.next.due_date, lang)} <span className="cap muted">({r.next.seq}/{r.count})</span></> : <span className="pill good">{t('inst.st.paid')}</span>}</td>
          <td className="n money">{r.next ? formatKWD(r.next.left, lang) : '—'}</td>
          <td className="n money">{formatKWD(r.left, lang)}</td>
          <td className="n">{r.late !== '0.000' ? <span className="pill bad">{formatKWD(r.late, lang)}</span> : '—'}</td>
          <td className="row" style={{ justifyContent: 'flex-end' }}>
            <Link className="btn sm primary" to={`/invoices?open=${r.invoice_id}`}>{t('inv.collect')}</Link>
            {r.next && <button type="button" className="btn sm" disabled={remind.busy} onClick={() => remind.save({ path: `/pos/installments/${r.id}/remind` })}><Icon name="whatsapp" />{t('inst.remind')}</button>}
          </td></tr>)}
          {rows.length === 0 && <tr><td colSpan={7} className="empty">{q.isPending ? t('common.loading') : t('inst.empty')}</td></tr>}</tbody></table></div>
    </>
  )
}
