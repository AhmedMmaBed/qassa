/** Stock control: what is where, moving it, counting it, and following batches and single pieces. */
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, Navigate, useSearchParams } from 'react-router-dom'
import { api } from '../api/client'
import { useAuth } from '../auth'
import { useBranch } from '../branch'
import { Head, Icon, nameOf } from '../components/ui'
import { useFeatures } from '../features'
import { Counts } from '../stock/Counts'
import { Levels } from '../stock/Places'
import { Tasks } from '../stock/Tasks'
import { Batches, Serials, Warranty } from '../stock/Tracking'
import { Transfers } from '../stock/Transfers'

type Alerts = { expired?: number; near?: number; near_days?: number; held?: number; low: number; transfers?: number; counts?: number }
type Tab = 'levels' | 'transfers' | 'counts' | 'batches' | 'serials' | 'warranty' | 'tasks'
export const STOCK_FEATURES = ['warehouses', 'stock_transfers', 'stocktaking', 'batches', 'serials', 'warranty', 'pda']

export default function Stock() {
  const { t, i18n } = useTranslation()
  const { can } = useAuth()
  const { branch } = useBranch()
  const { has, ready } = useFeatures(branch?.id)
  const [params, setParams] = useSearchParams()
  const [show, setShow] = useState('stock')
  const alerts = useQuery({ queryKey: ['stock-alerts'], queryFn: () => api<Alerts>('/stock/alerts') }).data
  if (!branch || !ready) return <p className="muted">{t('common.loading')}</p>
  const tabs: Tab[] = ['levels', ...(has('stock_transfers') ? ['transfers' as Tab] : []), ...(has('stocktaking') && can('inventory.count') ? ['counts' as Tab] : []), ...(has('batches') ? ['batches' as Tab] : []),
    ...(has('serials') ? ['serials' as Tab] : []), ...(has('warranty') ? ['warranty' as Tab] : []), ...(has('pda') ? ['tasks' as Tab] : [])]
  if (params.get('tab') === 'places') return <Navigate to="/buying-settings?tab=stock" replace />      // where the warehouses were
  const asked = params.get('tab') as Tab | null
  const tab = asked && tabs.includes(asked) ? asked : tabs[0]
  const go = (x: Tab) => setParams({ tab: x }, { replace: true })
  const badge: Partial<Record<Tab, number>> = { transfers: alerts?.transfers, counts: alerts?.counts }
  const warn = (n: number | undefined, key: string, tone: string, to: string) => !!n && <button type="button" className={`notice ${tone}`} onClick={() => { setShow(to); go('batches') }}><Icon name="alert" />{t(`stk.alert.${key}`, { n, days: alerts?.near_days ?? 30 })}</button>
  return <>
    <Head title={t('stk.title')} sub={`${nameOf(branch, i18n.language)} · ${t('stk.sub')}`}>{has('product_catalogue') && <Link className="btn" to="/buying-settings?tab=stock"><Icon name="settings" />{t('bset.open')}</Link>}</Head>
    {has('batches') && <div className="row alerts">{warn(alerts?.expired, 'expired', 'bad', 'expired')}{warn(alerts?.near, 'near', '', 'near')}{warn(alerts?.held, 'held', '', 'held')}</div>}
    <div className="tabs">{tabs.map((x) => <button key={x} className={tab === x ? 'on' : ''} onClick={() => go(x)}>{t(`stk.tab.${x}`)}{!!badge[x] && <> <span className="pill warn">{badge[x]}</span></>}</button>)}</div>
    {tab === 'levels' && <Levels branch={branch} low={alerts?.low ?? 0} />}
    {tab === 'transfers' && <Transfers branch={branch} />}
    {tab === 'counts' && <Counts branch={branch} />}
    {tab === 'batches' && <Batches branch={branch} show={show} onShow={setShow} />}
    {tab === 'serials' && <Serials branch={branch} />}
    {tab === 'warranty' && <Warranty branch={branch} />}
    {tab === 'tasks' && <Tasks branch={branch} />}
  </>
}
