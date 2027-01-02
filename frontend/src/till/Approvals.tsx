/** What managers allowed at the tills in the last 30 days: who, for which cashier, and what. */
import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import { ErrorText } from '../components/ErrorText'
import { dt } from '../pages/Invoices'
import { formatKWD } from '../money'

type Row = { id: number; at: string; action: 'return' | 'exchange' | 'void' | 'close' | 'discount'; by: string; cashier: string; branch_id: number | null; invoice: string; amount: string; items: string[] }

export function Approvals({ branchId, branchName }: { branchId?: number; branchName: (id: number | null) => string }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const q = useQuery({ queryKey: ['manager-approvals', branchId], queryFn: () => api<Row[]>(`/manager-approvals${branchId ? `?branch_id=${branchId}` : ''}`) })
  return <div className="card" style={{ maxWidth: 620, marginTop: 14 }}>
    <h3>{t('mappr.title')}</h3><p className="small muted">{t('mappr.help')}</p>
    <ErrorText error={q.error} />
    <div className="list">{q.data?.map((r) => <div className="li" key={r.id}><div className="grow"><b>{t(`mappr.${r.action}`)}</b>{r.invoice && <> · <bdi className="code">{r.invoice}</bdi></>}{r.items.length > 0 && <> · {r.items.join('، ')}</>}
      <div className="cap muted">{t('mcard.by')}: {r.by} · {t('mappr.cashier')}: {r.cashier}</div>
      <div className="cap muted">{dt(r.at, lang)}{!branchId && branchName(r.branch_id) && ` · ${branchName(r.branch_id)}`}</div></div>
      {Number(r.amount) > 0 && <b className="money">{formatKWD(r.amount, lang)}</b>}</div>)}</div>
    {q.data?.length === 0 && <div className="empty">{t('mappr.none')}</div>}
  </div>
}
