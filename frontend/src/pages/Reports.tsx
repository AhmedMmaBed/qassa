import { useQueries, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router-dom'
import { api, type Appointment, type Invoice } from '../api/client'
import { useAuth } from '../auth'
import { useBranch } from '../branch'
import { useFeatures } from '../features'
import { ErrorText } from '../components/ErrorText'
import { Head, Icon, nameOf, Stat } from '../components/ui'
import { formatKWD } from '../money'
import { methodLabel } from '../payMethods'
import { chartBars, kwToday, rangeError, rangeOf, type Dates, type Range } from '../reportRange'

type Sales = {
  from: string; to: string
  stats: { sales: string; invoices: number; average: string; discounts: string; returns: string; tips: string; customers: number }
  days: { date: string; total: string }[]; items: { name_ar: string; name_en: string; qty: number; total: string }[]
  staff: { staff_id: number; name_ar: string; name_en: string; count: number; total: string }[]
  methods: { method: string; total: string }[]; hours: { hour: number; invoices: number }[]
  profit?: { revenue: string; cogs: string; gross: string; commissions: string; expenses: string; costs: string; net: string }   // from the ledger
  money?: { received: string; refunded: string; net: string }
  deferred?: { packages_sold: string; packages_refunded: string; packages_earned: string; packages_balance: string; deposits_balance: string }
}
type BranchRow = { branch_id: number; name_ar: string; name_en: string; address: string; today: string; invoices_today: number; invoices_month: number; waiting: number; in_service: number; month: string; drawer_open: boolean }

function Bars({ rows, fmt }: { rows: [string, number, string][]; fmt?: (v: string) => string }) {
  const max = Math.max(1, ...rows.map((r) => r[1]))
  if (!rows.length) return <div className="empty small">—</div>
  return <div className="bars">{rows.map(([l, v, shown]) => <div className="bar" key={l}><span>{l}</span><span className="t"><i style={{ width: `${(v / max) * 100}%` }} /></span>
    <span className="small">{fmt ? fmt(shown) : shown}</span></div>)}</div>
}

function Days({ days, lang }: { days: Sales['days']; lang: 'ar' | 'en' }) {
  const bars = chartBars(days)
  const max = Math.max(1, ...bars.map((b) => b.total))
  return <div className="days">{bars.map((b) => <div key={b.key} title={`${b.key} · ${formatKWD(b.total.toFixed(3), lang)}`}>
    <span style={{ height: `${(Math.max(0, b.total) / max) * 85}%` }} /><bdi>{b.label}</bdi></div>)}</div>
}

const salesQuery = ({ from, to }: Dates, branchId?: number) => ({
  queryKey: ['rep', from, to, branchId ?? 'all'], queryFn: () => api<Sales>(`/reports/sales?from=${from}&to=${to}${branchId ? `&branch_id=${branchId}` : ''}`) })

export function useSales(range: Exclude<Range, 'custom'> | Dates, branchId?: number, enabled = true) {
  return useQuery({ ...salesQuery(typeof range === 'string' ? rangeOf(range) : range, branchId), enabled })
}

/** Branch reports (reference v-rep); with all branches it also compares them (v-c-rep). */
export default function Reports() {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { membership } = useAuth()
  const { branch, branches: allBranches, company: coView } = useBranch()
  const [range, setRange] = useState<Range>('month')
  const [scope, setScope] = useState<'branch' | 'all'>(coView ? 'all' : 'branch')
  const [custom, setCustom] = useState<Dates>({ from: '', to: '' })
  const company = !!membership?.all_branches
  const dates = range === 'custom' ? custom : rangeOf(range)
  const bad = range === 'custom' ? rangeError(custom) : null
  const pick = (x: Range) => { if (x === 'custom' && range !== 'custom') setCustom(dates); setRange(x) }   // starts from the period on screen
  const q = useSales(dates, scope === 'all' && company ? undefined : branch?.id, !bad)
  // per-branch numbers for the comparison (reference v-c-rep)
  const per = useQueries({ queries: (company && scope === 'all' ? allBranches : []).map((b) => ({ ...salesQuery(dates, b.id), enabled: !bad })) })
  const d = bad ? undefined : q.data
  const csv = () => {
    if (!d) return
    const rows = [['section', 'name', 'qty', 'total'], ...d.days.map((x) => ['day', x.date, '', x.total]), ...d.items.map((x) => ['item', x.name_ar, String(x.qty), x.total]),
      ...d.staff.map((x) => ['staff', x.name_ar, String(x.count), x.total]), ...d.methods.map((x) => ['method', x.method, '', x.total])]
    const blob = new Blob(['﻿' + rows.map((r) => r.map((v) => `"${String(v).replace(/"/g, '""')}"`).join(',')).join('\r\n')], { type: 'text/csv;charset=utf-8' })
    const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = `qassa-report-${d.from}-${d.to}.csv`; a.click()
  }
  return (
    <>
      <Head title={t('nav.reports')} sub={d ? `\u2068${d.from}\u2069 – \u2068${d.to}\u2069` : ''}>
        {company && <div className="seg">{(['branch', 'all'] as const).map((x) => <button key={x} className={scope === x ? 'on' : ''} onClick={() => setScope(x)}>{x === 'branch' && branch ? nameOf(branch, lang) : t('rep.allBranches')}</button>)}</div>}
        <div className="seg">{(['today', 'yesterday', 'week', 'month', 'lastMonth', 'custom'] as Range[]).map((x) => <button key={x} className={range === x ? 'on' : ''} onClick={() => pick(x)}>{t(`rep.r.${x}`)}</button>)}</div>
        <button className="btn sm" onClick={csv} disabled={!d}><Icon name="download" />CSV</button>
      </Head>
      {range === 'custom' && <div className="card row" style={{ marginBottom: 14, alignItems: 'flex-end' }}>
        <label className="field">{t('svc.from')}<input className="input" type="date" max={custom.to || kwToday()} value={custom.from} onChange={(e) => setCustom({ ...custom, from: e.target.value })} /></label>
        <label className="field">{t('svc.to')}<input className="input" type="date" min={custom.from} max={kwToday()} value={custom.to} onChange={(e) => setCustom({ ...custom, to: e.target.value })} /></label>
        {bad && <div className="small" role="alert">{t(`rep.bad.${bad}`)}</div>}
      </div>}
      {!bad && <ErrorText error={q.error} />}
      {!bad && q.isPending && <p className="muted">{t('common.loading')}</p>}
      {d && <>
        <div className="grid stats">
          <Stat label={t('rep.sales')} value={formatKWD(d.stats.sales, lang)} sub={<>{t('home.invoicesN', { n: d.stats.invoices })}{d.stats.returns !== '0.000' && ` · ${t('rep.afterReturns', { v: formatKWD(d.stats.returns, lang) })}`}</>} />
          <Stat label={t('rep.average')} value={formatKWD(d.stats.average, lang)} sub={t('rep.discounts', { v: formatKWD(d.stats.discounts, lang) })} />
          {d.profit ? <>
            <Stat label={t('rep.costs')} value={formatKWD(d.profit.costs, lang)} sub={t('rep.costsSub')} />
            <Stat label={t('rep.netProfit')} value={formatKWD(d.profit.net, lang)} sub={t('rep.fromLedger')} />
          </> : <>
            <Stat label={t('rep.invoices')} value={<bdi>{d.stats.invoices}</bdi>} />
            <Stat label={t('rep.customers')} value={<bdi>{d.stats.customers}</bdi>} />
          </>}
        </div>
        {scope === 'all' && allBranches.length > 1 && <>
          <h2 style={{ margin: '18px 0 10px' }}>{t('rep.compare')}</h2>
          <div className="tw"><table><thead><tr><th>{t('acc.branch')}</th><th className="n">{t('rep.sales')}</th><th className="n">{t('rep.invoices')}</th><th className="n">{t('rep.average')}</th><th className="n">{t('rep.disc')}</th>
            {d.profit && <><th className="n">{t('rep.com')}</th><th className="n">{t('rep.exp')}</th><th className="n">{t('rep.net')}</th></>}</tr></thead>
            <tbody>{allBranches.map((b, i) => { const x = per[i]?.data; return <tr key={b.id}><td><b>{t('nav.branchSub', { name: nameOf(b, lang) })}</b></td>
              {x ? <><td className="n money">{formatKWD(x.stats.sales, lang)}</td><td className="n"><bdi>{x.stats.invoices}</bdi></td><td className="n money">{formatKWD(x.stats.average, lang)}</td><td className="n money">{formatKWD(x.stats.discounts, lang)}</td>
                {d.profit && x.profit && <><td className="n money">{formatKWD(x.profit.commissions, lang)}</td><td className="n money">{formatKWD(x.profit.expenses, lang)}</td><td className="n money"><b>{formatKWD(x.profit.net, lang)}</b></td></>}</>
                : <td colSpan={d.profit ? 7 : 4} className="muted">…</td>}</tr> })}
              <tr><td><b>{t('rep.total')}</b></td><td className="n money"><b>{formatKWD(d.stats.sales, lang)}</b></td><td className="n"><b><bdi>{d.stats.invoices}</bdi></b></td><td className="n money">{formatKWD(d.stats.average, lang)}</td><td className="n money">{formatKWD(d.stats.discounts, lang)}</td>
                {d.profit && <><td className="n money">{formatKWD(d.profit.commissions, lang)}</td><td className="n money">{formatKWD(d.profit.expenses, lang)}</td><td className="n money"><b>{formatKWD(d.profit.net, lang)}</b></td></>}</tr>
            </tbody></table></div>
        </>}
        <div className="grid g2" style={{ marginTop: 14 }}>
          <div className="card"><h2>{t(d.days.length > 31 ? 'rep.monthly' : 'rep.daily')}</h2><Days days={d.days} lang={lang} /></div>
          <div className="card"><h2 style={{ marginBottom: 12 }}>{t('rep.top')}</h2><Bars rows={d.items.map((x) => [nameOf(x, lang), Number(x.total), x.total])} fmt={(v) => formatKWD(v, lang)} /></div>
          <div className="card"><h2 style={{ marginBottom: 12 }}>{t('rep.byStaff')}</h2><Bars rows={d.staff.map((x) => [lang === 'en' && x.name_en ? x.name_en : x.name_ar, Number(x.total), x.total])} fmt={(v) => formatKWD(v, lang)} /></div>
          <div className="card"><h2 style={{ marginBottom: 12 }}>{t('rep.methods')}</h2><Bars rows={d.methods.map((x) => [methodLabel(x, t, lang), Number(x.total), x.total])} fmt={(v) => formatKWD(v, lang)} /></div>
          <div className="card"><h2 style={{ marginBottom: 12 }}>{t('rep.peak')}</h2><Bars rows={d.hours.map((x) => [`${String(x.hour).padStart(2, '0')}:00`, x.invoices, String(x.invoices)])} /></div>
          {d.profit && <div className="card stmt"><h2>{t('rep.profit')}</h2>
            <div className="r"><span>{t('rep.revenue')}</span><span className="money">{formatKWD(d.profit.revenue, lang)}</span></div>
            <div className="r"><span>{t('rep.cogs')}</span><span className="money">-{formatKWD(d.profit.cogs, lang)}</span></div>
            <div className="r"><b>{t('fin.grossProfit')}</b><b className="money">{formatKWD(d.profit.gross, lang)}</b></div>
            <div className="r"><span>{t('nav.commissions')}</span><span className="money">-{formatKWD(d.profit.commissions, lang)}</span></div>
            <div className="r"><span>{t('nav.expenses')}</span><span className="money">-{formatKWD(d.profit.expenses, lang)}</span></div>
            <hr /><div className="r"><b>{t('rep.net')}</b><b className="money">{formatKWD(d.profit.net, lang)}</b></div>
            <div className="cap muted">{t('rep.profitNote')}</div></div>}
          {d.money && d.deferred && <div className="card stmt"><h2>{t('rep.notProfit')}</h2>
            <div className="r"><span>{t('rep.received')}</span><span className="money">{formatKWD(d.money.received, lang)}</span></div>
            <div className="r"><span>{t('rep.refunded')}</span><span className="money">-{formatKWD(d.money.refunded, lang)}</span></div>
            <hr />
            <div className="r"><span>{t('rep.pkgSold')}</span><span className="money">{formatKWD(d.deferred.packages_sold, lang)}</span></div>
            <div className="r"><span>{t('rep.pkgEarned')}</span><span className="money">{formatKWD(d.deferred.packages_earned, lang)}</span></div>
            <div className="r"><b>{t('rep.pkgOwed')}</b><b className="money">{formatKWD(d.deferred.packages_balance, lang)}</b></div>
            <div className="r"><b>{t('rep.depositsOwed')}</b><b className="money">{formatKWD(d.deferred.deposits_balance, lang)}</b></div>
            <div className="cap muted">{t('rep.notProfitNote')}</div></div>}
        </div>
      </>}
    </>
  )
}

/** Branch home (reference v-home): today's numbers, the live queue and the latest invoices. */
export function Home() {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { me, can } = useAuth()
  const { branch } = useBranch()
  const { has } = useFeatures(branch?.id)
  const booking = has('appointments')
  const nav = useNavigate()
  const today = kwToday()
  const sales = useSales('today', branch?.id)
  const yday = new Date(new Date(today + 'T12:00:00Z').getTime() - 864e5).toISOString().slice(0, 10)
  const prev = useQuery({ enabled: !!branch, queryKey: ['rep', 'yday', branch?.id, yday],
    queryFn: () => api<Sales>(`/reports/sales?from=${yday}&to=${yday}&branch_id=${branch!.id}`) })
  const vs = (() => {
    const a = Number(sales.data?.stats.sales ?? 0), b = Number(prev.data?.stats.sales ?? 0)
    if (!prev.data || b === 0) return undefined
    const pct = Math.round(((a - b) / b) * 100)
    return <span style={{ color: pct >= 0 ? 'var(--brand-700)' : 'var(--danger, #c0392b)' }}>{t('home.vsYesterday', { n: `${pct >= 0 ? '▲' : '▼'} ${Math.abs(pct)}%` })}</span>
  })()
  const appts = useQuery({ enabled: !!branch && can('booking.view') && booking, queryKey: ['appointments', branch?.id, today], refetchInterval: 30000,
    queryFn: () => api<Appointment[]>(`/booking/appointments?branch_id=${branch!.id}&date=${today}`) })
  const invs = useQuery({ enabled: !!branch && can('pos.invoices.view'), queryKey: ['invoices', branch?.id, today],
    queryFn: () => api<Invoice[]>(`/pos/invoices?branch_id=${branch!.id}&date=${today}`) })
  const queue = (appts.data ?? []).filter((a) => ['booked', 'arrived', 'in_service'].includes(a.status))
  const hhmm = (iso: string) => new Date(iso).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Kuwait' })
  const hour = Number(new Date().toLocaleTimeString('en-GB', { hour: '2-digit', timeZone: 'Asia/Kuwait' }))
  if (!branch) return <p className="muted">{t('common.loading')}</p>
  return (
    <>
      <Head title={t(hour < 12 ? 'home.morning' : 'home.evening', { name: (me?.full_name || '').split(' ')[0] })}
        sub={`${nameOf(branch, lang)} · ${new Date().toLocaleDateString(lang === 'ar' ? 'ar-KW' : 'en-GB', { weekday: 'long', day: 'numeric', month: 'long', timeZone: 'Asia/Kuwait' })}`}>
        {booking && can('booking.manage') && <button className="btn" onClick={() => nav('/bookings')}><Icon name="plus" />{t('home.booking')}</button>}
        {can('pos.sell') && <button className="btn brand" onClick={() => nav('/pos')}><Icon name="cart" />{t('home.sale')}</button>}
      </Head>
      {sales.data && <div className="grid stats">
        <Stat label={t('home.salesToday')} value={formatKWD(sales.data.stats.sales, lang)} sub={vs} />
        <Stat label={t('home.paidToday')} value={<bdi>{sales.data.stats.invoices}</bdi>} sub={t('home.customersN', { n: sales.data.stats.customers })} />
        {booking && <Stat label={t('home.waiting')} value={<bdi>{queue.filter((a) => a.status !== 'in_service').length}</bdi>} sub={t('home.onChairN', { n: queue.filter((a) => a.status === 'in_service').length })} />}
        <Stat label={t('home.avgInvoice')} value={formatKWD(sales.data.stats.average, lang)} />
      </div>}
      <div className="grid g2" style={{ marginTop: 14 }}>
        {booking && <div className="card"><div className="row sb" style={{ marginBottom: 6 }}><h2>{t('home.queue')}</h2><button className="btn sm ghost" onClick={() => nav('/bookings')}>{t('home.allBookings')}</button></div>
          <div className="list">{queue.slice(0, 8).map((a) => <div className="li" key={a.id}><span className="av">{(a.beneficiary_name || a.customer_name || '?')[0]}</span>
            <div className="grow"><b className="small">{a.beneficiary_name || a.customer_name}</b><div className="cap muted">{a.items.map((i) => nameOf({ name_ar: i.service_name_ar, name_en: i.service_name_en }, lang)).join('، ')}</div></div>
            <span className={`pill ${a.status === 'in_service' ? 'good' : a.status === 'arrived' ? 'warn' : 'mute'}`}>{a.status === 'booked' ? hhmm(a.starts_at) : t(`book.st.${a.status}`)}</span></div>)}
            {queue.length === 0 && <div className="small muted">{t('home.noQueue')}</div>}</div></div>}
        <div className="card"><div className="row sb" style={{ marginBottom: 6 }}><h2>{t('home.latest')}</h2><button className="btn sm ghost" onClick={() => nav('/invoices')}>{t('home.all')}</button></div>
          <div className="list">{(invs.data ?? []).slice(0, 8).map((i) => <div className="li" key={i.id} style={{ cursor: 'pointer' }} onClick={() => nav(`/invoices?open=${i.id}`)}>
            <Icon name="receipt" /><div className="grow"><b className="small num">{i.number}</b><div className="cap muted">{i.beneficiary_name || i.customer_name || t('home.walkIn')} · {hhmm(i.issued_at)}</div></div>
            <b className="money small">{formatKWD(i.total, lang)}</b></div>)}
            {invs.data?.length === 0 && <div className="small muted">{t('home.noInvoices')}</div>}</div></div>
      </div>
    </>
  )
}

/** Company home for owners and operations (reference v-c-home): every branch today and this month. */
export function CompanyHome() {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { me, can } = useAuth()
  const { setBranchId, setCompany } = useBranch()
  const nav = useNavigate()
  const rows = useQuery({ queryKey: ['rep-branches'], refetchInterval: 60000, queryFn: () => api<BranchRow[]>('/reports/branches') })
  const month = useSales('month')
  const data = rows.data ?? []
  const sum = (k: 'today' | 'month') => data.reduce((a, r) => a + Number(r[k]), 0).toFixed(3)
  const top = [...data].sort((x, y) => Number(y.month) - Number(x.month))[0]
  const hour = Number(new Date().toLocaleTimeString('en-GB', { hour: '2-digit', timeZone: 'Asia/Kuwait' }))
  const enter = (id: number) => { setBranchId(id); setCompany(false); nav('/home') }
  return (
    <>
      <Head title={t(hour < 12 ? 'home.morning' : 'home.evening', { name: (me?.full_name || '').split(' ')[0] })} sub={t('home.companySub')}>
        {can('org.manage') && <button className="btn" onClick={() => nav('/whatsapp')}><Icon name="whatsapp" />{t('home.waReport')}</button>}
        <button className="btn" onClick={() => nav('/reports')}><Icon name="chart" />{t('nav.branchReports')}</button>
        <button className="btn primary" onClick={() => nav('/org')}><Icon name="store" />{t('home.manageBranches')}</button>
      </Head>
      <ErrorText error={rows.error} />
      <div className="grid stats">
        <Stat label={t('home.salesTodayAll')} value={formatKWD(sum('today'), lang)} sub={t('home.invoicesN', { n: data.reduce((a, r) => a + r.invoices_today, 0) })} />
        <Stat label={t('home.salesMonth')} value={formatKWD(sum('month'), lang)} sub={t('home.invoicesN', { n: data.reduce((a, r) => a + r.invoices_month, 0) })} />
        {month.data?.profit ? <Stat label={t('home.netMonth')} value={formatKWD(month.data.profit.net, lang)} sub={t('home.afterCosts')} />
          : <Stat label={t('home.waiting')} value={<bdi>{data.reduce((a, r) => a + r.waiting, 0)}</bdi>} />}
        <Stat label={t('home.topBranch')} value={top ? nameOf(top, lang) : '—'} sub={top ? formatKWD(top.month, lang) : undefined} />
      </div>
      <h2 style={{ margin: '18px 0 10px' }}>{t('home.branchesToday')}</h2>
      <div className="tw"><table><thead><tr><th>{t('acc.branch')}</th><th className="n">{t('rep.today')}</th><th className="n">{t('rep.invoices')}</th><th className="n">{t('home.waiting')}</th><th className="n">{t('rep.month')}</th><th>{t('nav.cash')}</th><th></th></tr></thead>
        <tbody>{data.map((r) => <tr key={r.branch_id}><td><b>{t('nav.branchSub', { name: nameOf(r, lang) })}</b>{r.address && <div className="cap muted">{r.address}</div>}</td>
          <td className="n money"><b>{formatKWD(r.today, lang)}</b></td><td className="n"><bdi>{r.invoices_today}</bdi></td>
          <td className="n">{r.waiting > 0 ? <span className="pill warn"><bdi>{r.waiting}</bdi></span> : '—'}{r.in_service > 0 && <span className="cap muted"> + {r.in_service}</span>}</td><td className="n money">{formatKWD(r.month, lang)}</td>
          <td>{r.drawer_open ? <span className="pill good">{t('home.drawerOpen')}</span> : <span className="pill mute">{t('home.drawerClosed')}</span>}</td>
          <td><button className="btn sm" onClick={() => enter(r.branch_id)}>{t('home.enterBranch')}</button></td></tr>)}</tbody></table></div>
      <div className="grid g2" style={{ marginTop: 14 }}>
        <div className="card"><h2 style={{ marginBottom: 12 }}>{t('home.monthByBranch')}</h2><Bars rows={data.map((r) => [nameOf(r, lang), Number(r.month), r.month])} fmt={(v) => formatKWD(v, lang)} /></div>
        <div className="card"><h2 style={{ marginBottom: 12 }}>{t('home.bestStaff')}</h2>{month.data && <Bars rows={month.data.staff.slice(0, 6).map((x) => [lang === 'en' && x.name_en ? x.name_en : x.name_ar, Number(x.total), x.total])} fmt={(v) => formatKWD(v, lang)} />}</div>
      </div>
    </>
  )
}
