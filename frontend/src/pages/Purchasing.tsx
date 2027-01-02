/** Buying: requests, quotations, orders, what goes back, extra costs, and suppliers' accounts. */
import { useCallback, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useSearchParams } from 'react-router-dom'
import { useBranch } from '../branch'
import { Head, nameOf } from '../components/ui'
import { useFeatures } from '../features'
import { fromOrder, Invoices, type InvoiceForm } from '../purchasing/Invoices'
import { useBuyingSettings } from '../stock/settings'
import { LandedCosts, Returns } from '../purchasing/After'
import { emptyOrder, Orders, type OrderForm } from '../purchasing/Orders'
import { Quotes, Requests, type Ask } from '../purchasing/Requests'
import { Suppliers } from '../purchasing/Suppliers'

type Tab = 'orders' | 'invoices' | 'requests' | 'quotes' | 'returns' | 'landed' | 'suppliers'

export default function Purchasing() {
  const { t, i18n } = useTranslation()
  const { branch } = useBranch()
  const { has, ready } = useFeatures(branch?.id)
  const [params, setParams] = useSearchParams()
  const [order, setOrder] = useState<OrderForm | null>(null)
  const [ask, setAsk] = useState<Ask | null>(null)
  const started = useCallback(() => setOrder(null), [])
  const [paper, setPaper] = useState<InvoiceForm | null>(null)
  const written = useCallback(() => setPaper(null), [])
  const { settings } = useBuyingSettings()
  if (!branch || !ready) return <p className="muted">{t('common.loading')}</p>
  const tabs: Tab[] = [...(has('purchase_orders') ? ['orders', ...(settings.invoice_approval ? ['invoices'] : []), 'requests', 'quotes', 'returns'] as Tab[] : []), ...(has('landed_cost') ? ['landed' as Tab] : []), ...(has('purchase_orders') ? ['suppliers' as Tab] : [])]
  const asked = params.get('tab') as Tab | null
  const tab = asked && tabs.includes(asked) ? asked : tabs[0]
  const go = (x: Tab) => { setAsk(null); setParams({ tab: x }, { replace: true }) }
  return <>
    <Head title={t('pur.title')} sub={`${nameOf(branch, i18n.language)} · ${t('pur.sub')}`} />
    <div className="tabs">{tabs.map((x) => <button key={x} className={tab === x ? 'on' : ''} onClick={() => go(x)}>{t(`pur.tab.${x}`)}</button>)}</div>
    {tab === 'orders' && <Orders branch={branch} start={order} onStarted={started} onInvoice={settings.invoice_approval ? (o) => { setPaper(fromOrder(o)); go('invoices') } : undefined} />}
    {tab === 'invoices' && <Invoices branch={branch} start={paper} onStarted={written} />}
    {tab === 'requests' && <Requests branch={branch} onOrder={(id, w) => { setOrder(emptyOrder(id, w)); go('orders') }} onAsk={(a) => { go('quotes'); setAsk(a) }} />}
    {tab === 'quotes' && <Quotes key={ask?.request_id ?? 0} branch={branch} start={ask} />}
    {tab === 'returns' && <Returns branch={branch} />}
    {tab === 'landed' && <LandedCosts branch={branch} />}
    {tab === 'suppliers' && <Suppliers />}
  </>
}
