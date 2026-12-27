/** Quotations: what was promised, to whom and until when. Printed for the customer; sold from the till at the same prices. */
import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useLocation, useNavigate } from 'react-router-dom'
import { api } from '../api/client'
import { useAuth } from '../auth'
import { useBranch } from '../branch'
import { ErrorText } from '../components/ErrorText'
import { useSave } from '../components/hooks'
import { Dialog, Head, Icon, nameOf, useToast } from '../components/ui'
import { formatKWD } from '../money'

export type Quotation = { id: number; number: string; branch: number; customer: number | null; customer_name: string; customer_phone: string; note: string; valid_until: string; expired: boolean
  lines: { product_id: number; unit_id: number | null; name_ar: string; name_en: string; unit_name: string; qty: string; unit_price: string; discount: string; total: string }[]
  subtotal: string; discount_total: string; total: string; status: 'open' | 'sold' | 'cancelled'; invoice: number | null; invoice_number: string; created_by_name: string; created_at: string }

export default function Quotations() {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { branch } = useBranch()
  const { membership } = useAuth()
  const nav = useNavigate()
  const loc = useLocation()
  const toast = useToast()
  const [q, setQ] = useState('')
  const [status, setStatus] = useState('open')
  const [id, setId] = useState<number | null>((loc.state as { open?: number } | null)?.open ?? null)
  const [printing, setPrinting] = useState(false)
  const list = useQuery({ queryKey: ['quotations', branch?.id, status, q], enabled: !!branch, queryFn: () => api<Quotation[]>(`/pos/quotations?branch_id=${branch!.id}&status=${status}&q=${encodeURIComponent(q)}`) })
  const one = useQuery({ queryKey: ['quotations', 'one', id], enabled: !!id, queryFn: () => api<Quotation>(`/pos/quotations/${id}`) })
  const cancel = useSave<Quotation>([['quotations']], () => { toast(t('common.saved')); setId(null) })
  useEffect(() => {
    if (!printing) return
    const done = () => setPrinting(false)
    window.addEventListener('afterprint', done, { once: true }); window.print()
    return () => window.removeEventListener('afterprint', done)
  }, [printing])
  const pill = (d: Quotation) => d.status === 'sold' ? <span className="pill good">{t('till.q.sold')}</span> : d.status === 'cancelled' ? <span className="pill mute">{t('till.q.cancelled')}</span>
    : d.expired ? <span className="pill bad">{t('till.q.expired')}</span> : <span className="pill info">{t('till.q.open')}</span>
  const d = one.data
  const paper = d && <div id="receipt"><div className="rc"><b>{membership?.tenant_name}</b><div>{branch ? nameOf(branch, lang) : ''}</div><b>{t('till.quotation')}</b><div className="cap"><bdi>{d.number}</bdi></div><div className="cap">{t('till.validUntil')} <bdi>{d.valid_until}</bdi></div></div><hr />
    {d.lines.map((l, i) => <div className="r" key={i}><span><bdi>{l.qty}</bdi> {l.unit_name} × {nameOf(l, lang)}</span><span className="money">{formatKWD(l.total, lang)}</span></div>)}<hr />
    {d.discount_total !== '0.000' && <div className="r"><span>{t('pos.discount')}</span><span className="money">-{formatKWD(d.discount_total, lang)}</span></div>}
    <div className="r"><b>{t('pos.total')}</b><b className="money">{formatKWD(d.total, lang)}</b></div>{(d.customer_name || d.note) && <hr />}<div className="rc cap">{d.customer_name}</div><div className="rc cap">{d.note}</div></div>
  return <>
    <Head title={t('till.quotations')} sub={t('till.quotationsSub')}><input className="input" type="search" placeholder={t('inv.search')} aria-label={t('inv.search')} style={{ width: 220 }} value={q} onChange={(e) => setQ(e.target.value)} />
      <div className="seg">{(['open', 'sold', 'cancelled'] as const).map((s) => <button key={s} className={status === s ? 'on' : ''} onClick={() => setStatus(s)}>{t(`till.q.${s}`)}</button>)}</div></Head>
    <ErrorText error={list.error} />
    <div className="tw"><table><thead><tr><th>{t('inv.number')}</th><th>{t('cust.name')}</th><th>{t('till.validUntil')}</th><th className="n">{t('pos.total')}</th><th>{t('org.status')}</th></tr></thead>
      <tbody>{list.data?.map((r) => <tr key={r.id} className="click" onClick={() => setId(r.id)}><td className="num">{r.number}</td><td>{r.customer_name || '—'}</td><td className="num">{r.valid_until}</td><td className="n money">{formatKWD(r.total, lang)}</td><td>{pill(r)}</td></tr>)}
        {!list.data?.length && <tr><td colSpan={5} className="empty">{list.isPending ? t('common.loading') : t('common.empty')}</td></tr>}</tbody></table></div>
    <Dialog open={!!id} title={d?.number ?? t('common.loading')} onClose={() => setId(null)}><ErrorText error={one.error || cancel.error} />{d && <>{paper}
      <div className="row"><button type="button" className="btn" onClick={() => setPrinting(true)}><Icon name="printer" />{t('inv.print')}</button>
        {d.status === 'open' && !d.expired && <button type="button" className="btn primary" onClick={() => nav('/pos', { state: { quotation: d } })}><Icon name="cart" />{t('till.sellQuote')}</button>}
        {d.status === 'open' && <button type="button" className="btn danger" disabled={cancel.busy} onClick={() => cancel.save({ path: `/pos/quotations/${d.id}`, method: 'DELETE' })}>{t('till.cancelQuote')}</button>}
        {d.invoice && <button type="button" className="btn" onClick={() => nav(`/invoices?open=${d.invoice}`)}><Icon name="receipt" />{d.invoice_number}</button>}</div></>}</Dialog>
    <div id="printArea" hidden={!printing}>{paper}</div>
  </>
}
