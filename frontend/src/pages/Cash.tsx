import { useQuery } from '@tanstack/react-query'
import { Fragment, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, type CashSession } from '../api/client'
import { useAuth } from '../auth'
import { getDevice, refreshBundle } from '../offline/engine'
import { useBranch } from '../branch'
import { ErrorText } from '../components/ErrorText'
import { useSave } from '../components/hooks'
import { Dialog, Head, Icon, Stat, useToast } from '../components/ui'
import { formatKWD, fromFils, toFils } from '../money'
import { printReceipt } from '../print'
import { useTraining } from './Settings'
import { methodLabel, usePayMethods } from '../payMethods'
import { useFeatures } from '../features'
import { RegisterPicker, useRegister, type Register } from '../register'
import { MoveCash } from './Treasury'
import { useManagerCard } from '../till/ManagerCard'
import { ShiftDueNotice } from '../till/ShiftDueNotice'

// Kuwaiti notes and coins (same list as the server)
const NOTES = ['20.000', '10.000', '5.000', '1.000', '0.500', '0.250']
const COINS = ['0.100', '0.050', '0.020', '0.010', '0.005']

const dt = (iso: string | null, lang: string) => iso ? new Date(iso).toLocaleString(lang === 'ar' ? 'ar-KW' : 'en-GB', { dateStyle: 'short', timeStyle: 'short', timeZone: 'Asia/Kuwait' }) : '—'

function denomLabel(d: string, t: (k: string, o?: Record<string, unknown>) => string) {
  const f = Number(toFils(d))
  return f >= 1000 ? t('cash.kd', { n: f / 1000 }) : f === 500 ? t('cash.halfKd') : f === 250 ? t('cash.quarterKd') : t('cash.fils', { n: f })
}

type Report = { cash_rounding?: string; late_cash: string; late_cash_waiting: boolean; difference_left: string | null; kind?: 'X' | 'Z'; z_number?: number | null; register?: string; drawer: Record<string, string>; opening_held: string; opening_variance: string; float_source: string; cash_movements?: { kind: 'drop' | 'add'; amount: string; note: string; by: string; at: string }[]; approved_by?: string; branch: string; branch_en: string; status: string; opened_at: string; closed_at: string | null; opened_by: string; closed_by: string
  invoices: number; credit_invoices: number; sales_total: string; discounts: string; tips: string; returns_count: number; returns_total: string; transactions: number
  payments: { method: string; in: string; out: string; net: string; count: number }[]; opening_float: string; expected_cash: string | null; counted_cash: string | null
  variance: string | null; variance_status: string
  staff_detail: { staff_id: number; name_ar: string; name_en: string; count: number; total: string; totals: { method: string; amount: string }[]
    sales: { invoice: string; at: string; items: string[]; amount: string; method: string; payments: { method: string; amount: string }[] }[] }[]
  staff: { staff_id: number; name_ar: string; name_en: string; invoices: number; services: number; sales: string }[] }

/** End-of-shift report: printed on the 72 mm receipt printer when the drawer is closed, and reprintable from the history. */
function ShiftReport({ id, onClose }: { id: number; onClose: () => void }) {
  const { t, i18n } = useTranslation()
  const training = useTraining()
  const lang = i18n.language as 'ar' | 'en'
  const { membership } = useAuth()
  const q = useQuery({ queryKey: ['shift-report', id], queryFn: () => api<Report>(`/pos/sessions/${id}/report`) })
  const [printing, setPrinting] = useState(false)
  const [view, setView] = useState<'summary' | 'staff'>('summary')
  useEffect(() => {
    if (!printing) return
    const done = () => setPrinting(false)
    window.addEventListener('afterprint', done, { once: true })
    window.print()
    return () => window.removeEventListener('afterprint', done)
  }, [printing])
  const r = q.data
  const row = (label: string, v: React.ReactNode, bold = false) => <div className="r">{bold ? <b>{label}</b> : <span>{label}</span>}{bold ? <b className="money">{v}</b> : <span className="money">{v}</span>}</div>
  const own = usePayMethods().data ?? []
  const mName = (m: string) => { const c = m.startsWith('custom:') ? own.find((x) => `custom:${x.id}` === m) : undefined
    return c ? (lang === 'en' && c.name_en) || c.name_ar : m === 'split' ? t('shift.split') : m === 'credit' ? t('shift.creditShort') : t(`pos.m.${m}`) }
  const hm = (iso: string) => new Date(iso).toLocaleTimeString(lang === 'ar' ? 'ar-KW' : 'en-GB', { hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Kuwait' })
  const staffBody = r && <div id="receipt">
    <div className="rc"><b>{membership?.tenant_name}</b>{training && <b>{t('train.receipt')}</b>}<div>{lang === 'en' ? r.branch_en : r.branch}</div><b>{t('shift.staffTitle')}</b>
      <div className="cap">{dt(r.opened_at, lang)} → {dt(r.closed_at, lang)}</div></div>
    {r.staff_detail.map((s) => <div key={s.staff_id}>
      <hr /><div className="r"><b>{lang === 'en' ? s.name_en : s.name_ar}</b><b><bdi>{s.count}</bdi> {t('shift.salesN')}</b></div>
      {s.sales.map((x, i) => <div className="r cap" key={i}><span><bdi>{hm(x.at)}</bdi> · <bdi>{x.invoice.replace(/^INV-\d{4}-0*/, '#')}</bdi> · {mName(x.method)}</span><span className="money">{formatKWD(x.amount, lang)}</span></div>)}
      {s.totals.map((x) => <div className="r" key={x.method}><span>{mName(x.method)}</span><span className="money">{formatKWD(x.amount, lang)}</span></div>)}
      <div className="r"><b>{t('shift.total')}</b><b className="money">{formatKWD(s.total, lang)}</b></div>
    </div>)}
    {r.staff_detail.length === 0 && <div className="cap muted">—</div>}
    <hr /><div className="rc cap">{t('shift.splitNote')}</div>
    <div className="rc cap">{t('shift.printedAt')} {dt(new Date().toISOString(), lang)}</div>
  </div>
  const body = r && <div id="receipt">
    <div className="rc"><b>{membership?.tenant_name}</b>{training && <b>{t('train.receipt')}</b>}<div>{lang === 'en' ? r.branch_en : r.branch}</div><b>{r.kind === 'X' ? t('till.xReport') : r.z_number ? t('till.zReport', { n: r.z_number }) : t('shift.title')}</b>{r.register && <div className="cap">{r.register}</div>}
      <div className="cap">{dt(r.opened_at, lang)} → {dt(r.closed_at, lang)}</div>
      <div className="cap">{t('shift.openedBy')}: {r.opened_by}{r.closed_by && <> · {t('shift.closedBy')}: {r.closed_by}</>}{r.approved_by && <> · {t('mcard.by')}: {r.approved_by}</>}</div></div>
    <hr />
    {row(t('shift.sales'), formatKWD(r.sales_total, lang), true)}
    {row(t('shift.invoices'), <bdi>{r.invoices}</bdi>)}
    {row(t('shift.transactions'), <bdi>{r.transactions}</bdi>)}
    {r.credit_invoices > 0 && row(t('shift.credit'), <bdi>{r.credit_invoices}</bdi>)}
    {r.discounts !== '0.000' && row(t('pos.discount'), formatKWD(r.discounts, lang))}
    {r.tips !== '0.000' && row(t('pos.tip'), formatKWD(r.tips, lang))}
    {r.returns_count > 0 && row(t('shift.returns', { n: r.returns_count }), '-' + formatKWD(r.returns_total, lang))}
    <hr /><b className="small">{t('shift.byMethod')}</b>
    {r.payments.map((p) => <Fragment key={p.method}>{row(`${methodLabel(p, t, lang)} (${p.count})`, formatKWD(p.net, lang))}</Fragment>)}
    {r.payments.length === 0 && <div className="cap muted">—</div>}
    {(r.cash_rounding ?? '0.000') !== '0.000' && row(t('till.rounding'), formatKWD(r.cash_rounding!, lang))}
    <hr /><b className="small">{t('shift.drawer')}</b>
    {row(t('cash.float'), formatKWD(r.opening_float, lang))}
    {r.opening_variance !== '0.000' && row(`${t('cash.ofFloat')} (${t(`cash.src.${r.float_source}`)})`, formatKWD(r.opening_variance, lang))}
    {Object.entries(r.drawer).filter(([, v]) => v !== '0.000').map(([k, v]) => <div key={k}>{row(t(`cash.moves.${k}`), formatKWD(v, lang))}</div>)}
    {r.cash_movements?.map((m, i) => <div className="r cap" key={i}><span>{t(`till.move.${m.kind}`)}{m.note && ` · ${m.note}`}</span><span className="money">{m.kind === 'drop' ? '-' : ''}{formatKWD(m.amount, lang)}</span></div>)}
    {r.expected_cash && row(t('cash.expected'), formatKWD(r.expected_cash, lang))}
    {r.counted_cash && row(t('cash.counted'), formatKWD(r.counted_cash, lang))}
    {r.variance && r.variance !== '0.000' && row(t('cash.variance'), formatKWD(r.variance, lang), true)}
    {r.late_cash !== '0.000' && row(`${t('cash.lateSales')}${r.late_cash_waiting ? ` (${t('cash.lateWaiting')})` : ''}`, formatKWD(r.late_cash, lang))}
    {r.late_cash !== '0.000' && r.difference_left && row(t('cash.diffLeft'), formatKWD(r.difference_left, lang), true)}
    <hr /><b className="small">{t('shift.staff')}</b>
    {r.staff.map((s) => <div className="r" key={s.staff_id}><span>{lang === 'en' ? s.name_en : s.name_ar} · <bdi>{s.invoices}</bdi> {t('shift.inv')}</span><span className="money">{formatKWD(s.sales, lang)}</span></div>)}
    {r.staff.length === 0 && <div className="cap muted">—</div>}
    <hr /><div className="rc cap">{t('shift.printedAt')} {dt(new Date().toISOString(), lang)}</div>
  </div>
  return <>
    <Dialog open title={t('shift.title')} onClose={onClose}>
      <ErrorText error={q.error} />
      <div className="seg" style={{ marginBottom: 10 }}><button className={view === 'summary' ? 'on' : ''} onClick={() => setView('summary')}>{t('shift.tabSummary')}</button><button className={view === 'staff' ? 'on' : ''} onClick={() => setView('staff')}>{t('shift.tabStaff')}</button></div>
      {q.isPending ? <p className="muted">{t('common.loading')}</p> : view === 'staff' ? staffBody : body}
      <div className="row"><button type="button" className="btn primary" disabled={!r} onClick={() => printReceipt(() => setPrinting(true)).catch(() => undefined)}><Icon name="printer" />{t('inv.print')}</button></div>
    </Dialog>
    <div id="printArea" hidden={!printing}>{view === 'staff' ? staffBody : body}</div>
  </>
}

/** The counters of a branch: each has its own drawer and its own shifts. */
function Counters({ branch, rows, onClose }: { branch: number; rows: Register[]; onClose: () => void }) {
  const { t } = useTranslation()
  const [name, setName] = useState('')
  const s = useSave<Register>([['registers']], () => setName(''))
  return <Dialog open title={t('till.registers')} onClose={onClose} onSubmit={() => s.save({ path: '/pos/registers', body: { branch_id: branch, name } })} submitLabel={t('till.addRegister')} busy={s.busy || !name.trim()}>
    <p className="small muted">{t('till.registersHelp')}</p>
    <div className="list">{rows.map((r) => <div className="li" key={r.id}><b className="grow">{r.name}</b>{r.open && <span className="pill good">{t('cash.open')}</span>}
      <button type="button" className="btn sm" disabled={s.busy} onClick={() => s.save({ path: `/pos/registers/${r.id}`, method: 'PATCH', body: { is_active: !r.is_active } })}>{r.is_active ? t('till.stop') : t('till.start')}</button></div>)}</div>
    <label className="field">{t('till.registerName')}<input className="input" maxLength={60} value={name} onChange={(e) => setName(e.target.value)} /></label><ErrorText error={s.error} /></Dialog>
}

type Counts = Record<string, string>
const counted = (c: Counts) => fromFils(Object.entries(c).reduce((a, [d, n]) => a + toFils(d) * BigInt(Number(n) || 0), 0n))
const counts = (c: Counts) => Object.fromEntries(Object.entries(c).filter(([, n]) => Number(n) > 0).map(([k, n]) => [k, Number(n)]))

/** A drawer count, note by note and coin by coin, with its total. */
function CountTable({ value, onChange }: { value: Counts; onChange: (c: Counts) => void }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  return <>
    {[[t('cash.notes'), NOTES], [t('cash.coins'), COINS]].map(([title, list]) => <div key={title as string}>
      <h3 style={{ marginBottom: 6 }}>{title as string}</h3>
      <div className="tw"><table><thead><tr><th>{t('cash.denomination')}</th><th>{t('cash.pieces')}</th><th className="n">{t('cash.subtotal')}</th></tr></thead>
        <tbody>{(list as string[]).map((d) => { const n = Number(value[d] || 0); return <tr key={d}>
          <td><b>{denomLabel(d, t)}</b></td>
          <td><input className="input" dir="ltr" inputMode="numeric" pattern="\d*" style={{ width: 90, padding: '4px 8px' }} value={value[d] ?? ''}
            onChange={(e) => onChange({ ...value, [d]: e.target.value.replace(/\D/g, '') })} /></td>
          <td className="n money">{n ? formatKWD(fromFils(toFils(d) * BigInt(n)), lang) : '—'}</td></tr> })}</tbody></table></div>
    </div>)}
    <div className="tot big"><span>{t('cash.counted')}</span><span className="money">{formatKWD(counted(value), lang)}</span></div>
  </>
}

const SOURCES = ['safe', 'main_safe', 'petty', 'bank', 'owner', 'unexplained']
const safeFils = (v: string) => { try { return toFils(v || '0') } catch { return null } }

/** Opening a shift: its cash is what the drawer held at the last count; a difference says where it came from or went to. */
function OpenShift({ branchId, onClose, onDone }: { branchId: number; onClose: () => void; onDone: () => void }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const q = useQuery({ queryKey: ['session', branchId, 'held'], queryFn: () => api<{ held: string }>(`/pos/drawer?branch_id=${branchId}`), staleTime: 0, gcTime: 0 })
  const [typed, setTyped] = useState<string | null>(null)
  const [count, setCount] = useState<Counts | null>(null)
  const [source, setSource] = useState('')
  const s = useSave<CashSession>([['session'], ['treasury']], onDone)
  const held = q.data?.held ?? '0'
  const value = count ? counted(count) : typed ?? (q.data ? held : '')
  const fils = safeFils(value)
  const diff = fils === null || !q.data ? 0n : fils - toFils(held)
  return <Dialog open title={t('cash.openBtn')} onClose={onClose} busy={s.busy || q.isPending}
    onSubmit={() => s.save({ path: '/pos/sessions', body: { branch_id: branchId, opening_float: value || '0', denominations: count ? counts(count) : {}, float_source: diff ? source : '' } })}>
    <ErrorText error={q.error} />
    <div className="tot"><span className="muted">{t('cash.heldNow')}</span><span className="money">{formatKWD(held, lang)}</span></div>
    {count ? <CountTable value={count} onChange={setCount} />
      : <label className="field">{t('cash.floatHelp')}<input className="input" dir="ltr" inputMode="decimal" value={value} onChange={(e) => setTyped(e.target.value)} required /></label>}
    <label className="chk">{t('cash.countIt')}<input type="checkbox" className="sw" checked={!!count} onChange={(e) => setCount(e.target.checked ? {} : null)} /></label>
    {diff !== 0n && <>
      <label className="field">{t(diff > 0n ? 'cash.moreThanHeld' : 'cash.lessThanHeld', { v: formatKWD(fromFils(diff < 0n ? -diff : diff), lang) })}
        <select className="input" value={source} onChange={(e) => setSource(e.target.value)} required><option value="" />
          {SOURCES.map((x) => <option key={x} value={x}>{t(`cash.src.${x}`)}</option>)}</select></label>
      <div className="cap muted">{t('cash.waitsManager')}</div>
    </>}
    <ErrorText error={s.error} />
  </Dialog>
}

export default function Cash() {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { can } = useAuth()
  const { branch } = useBranch()
  const toast = useToast()
  const list = useQuery({ queryKey: ['session', branch?.id, 'all'], enabled: !!branch, queryFn: () => api<CashSession[]>(`/pos/sessions?branch_id=${branch!.id}`) })
  const [opening, setOpening] = useState(false)
  const [closing, setClosing] = useState<{ counts: Record<string, string>; notes: string; empty?: boolean } | null>(null)
  const [report, setReport] = useState<number | null>(null)
  const { membership } = useAuth()
  // the offline till sells only while the shift is open: refresh its snapshot when the shift opens or closes
  const syncOffline = () => { if (membership && branch) getDevice(membership.tenant_id).then((d) => d && refreshBundle(membership.tenant_id, branch.id)).catch(() => undefined) }
  const ok = () => { toast(t('common.saved')); setOpening(false); setClosing(null); syncOffline() }
  const approveOpen = useSave<CashSession>([['session'], ['treasury']], () => { setSettle(null); ok() })
  const [settle, setSettle] = useState<{ s: CashSession; source: string } | null>(null)
  const [moving, setMoving] = useState(false)
  const closeS = useSave<CashSession>([['session']], (s) => { ok(); setReport(s.id) })   // print the shift report right after closing
  const approve = useSave<CashSession>([['session']], ok)
  const card = useManagerCard(branch?.id)
  const reg = useRegister()
  const { has } = useFeatures(branch?.id)
  const retail = has('retail_pos')
  const open = list.data?.find((s) => s.status === 'open' && (!reg.id || s.register === reg.id))
  const [counters, setCounters] = useState(false)
  const noCash = !!open && Number(open.expected_now ?? '1') === 0   // no float and no cash taken: nothing to count
  const blind = !!open && open.expected_now === null      // counts without being told what it should hold (D-026)
  const nothing = !!closing && !Object.keys(counts(closing.counts)).length
  const vPill = (s: CashSession) => s.variance_status === 'pending' ? <span className="pill warn">{t('cash.pending')}</span>
    : s.variance_status === 'approved' ? <span className="pill info">{t(s.variance_approved_by ? 'cash.approved' : 'cash.withinLimit')}</span> : s.status === 'closed' ? <span className="pill good">{t('cash.balanced')}</span> : <span className="pill good">{t('cash.open')}</span>
  return (
    <>
      <Head title={t('nav.cash')} sub={t('cash.sub')}>
        <RegisterPicker />
        {has('registers') && can('org.manage') && <button className="btn" onClick={() => setCounters(true)}><Icon name="settings" />{t('till.registers')}</button>}
        {retail && open && !blind && can('cash.session.open') && <button className="btn" onClick={() => setReport(open.id)}><Icon name="printer" />{t('till.xReport')}</button>}
        {branch && <button className="btn" onClick={() => setMoving(true)}><Icon name="bank" />{t('trs.move')}</button>}
        {!open && can('cash.session.open') && <button className="btn primary" onClick={() => setOpening(true)}><Icon name="key" />{t('cash.openBtn')}</button>}
        {open && can('cash.session.open') && <button className="btn primary" onClick={() => { closeS.reset(); setClosing({ counts: {}, notes: '' }) }}><Icon name="shield" />{t('cash.closeBtn')}</button>}
      </Head>
      <ErrorText error={list.error || approve.error} />
      <ShiftDueNotice shift={open} link={false} />
      {open && <div className="grid stats" style={{ marginBottom: 14 }}>
        <Stat label={t('cash.openedAt')} value={<bdi className="num" style={{ fontSize: 16 }}>{dt(open.opened_at, lang)}</bdi>} />
        <Stat label={t('cash.float')} value={formatKWD(open.opening_float, lang)} />
        <Stat label={t('cash.expected')} value={blind ? t('cash.hidden') : formatKWD(open.expected_now ?? '0', lang)} />
        <Stat label={t('cash.status')} value={<span className="pill good">{t('cash.open')}</span>} />
      </div>}
      {!open && !list.isPending && can('cash.session.open') && <div className="notice"><Icon name="info" />{t('cash.closedNotice')}</div>}
      <h2 style={{ margin: '18px 0 10px' }}>{t('cash.history')}</h2>
      <div className="tw"><table><thead><tr><th>{t('cash.openedAt')}</th><th>{t('cash.closedAt')}</th><th className="n">{t('cash.float')}</th><th className="n">{t('cash.expected')}</th><th className="n">{t('cash.counted')}</th><th className="n">{t('cash.variance')}</th><th>{t('org.status')}</th><th /></tr></thead>
        <tbody>{list.data?.map((s) => <tr key={s.id}>
          <td className="num">{dt(s.opened_at, lang)}{s.register_name && <div className="cap muted">{s.register_name}</div>}</td><td className="num">{dt(s.closed_at, lang)}</td>
          <td className="n money">{formatKWD(s.opening_float, lang)}</td><td className="n money">{s.expected_cash ? formatKWD(s.expected_cash, lang) : '—'}</td>
          <td className="n money">{s.counted_cash ? formatKWD(s.counted_cash, lang) : '—'}</td>
          <td className="n money" style={{ color: s.variance && s.variance !== '0.000' ? 'var(--danger)' : undefined }}>{s.variance ? formatKWD(s.variance, lang) : '—'}</td>
          <td>{vPill(s)}{s.opening_status === 'pending' && <div style={{ marginTop: 4 }}><span className="pill warn">{t('cash.openPending')} · {formatKWD(s.opening_variance, lang)}</span></div>}</td>
          <td>{s.status === 'closed' && <button className="btn sm ghost" onClick={() => setReport(s.id)}><Icon name="printer" />{t('shift.report')}</button>}
            {s.variance_status === 'pending' && can('cash.variance.approve') && <button className="btn sm" disabled={approve.busy} onClick={() => approve.save({ path: `/pos/sessions/${s.id}/approve` })}>{t('cash.approve')}</button>}
            {s.opening_status === 'pending' && can('cash.variance.approve') && <button className="btn sm" onClick={() => { approveOpen.reset(); setSettle({ s, source: s.float_source }) }}>{t('cash.approveOpen')}</button>}</td></tr>)}
          {list.data?.length === 0 && <tr><td colSpan={8} className="empty">{t('common.empty')}</td></tr>}</tbody></table></div>

      {opening && branch && <OpenShift branchId={branch.id} onClose={() => setOpening(false)} onDone={ok} />}
      {moving && branch && <MoveCash branch={branch} from="drawer" onClose={() => setMoving(false)} />}
      <Dialog open={!!settle} title={t('cash.approveOpen')} onClose={() => setSettle(null)} busy={approveOpen.busy} submitLabel={t('trs.approve')}
        onSubmit={() => approveOpen.save({ path: `/pos/sessions/${settle!.s.id}/approve-opening`, body: { source: settle!.source } })}>
        {settle && <>
          <div className="tot"><span>{t('cash.openDiff')}</span><b className="money">{formatKWD(settle.s.opening_variance, lang)}</b></div>
          <label className="field">{t(settle.s.opening_variance.startsWith('-') ? 'trs.to' : 'trs.from')}<select className="input" value={settle.source} onChange={(e) => setSettle({ ...settle, source: e.target.value })}>
            {SOURCES.map((x) => <option key={x} value={x}>{t(`cash.src.${x}`)}</option>)}</select></label>
          <div className="cap muted">{t('cash.approveOpenHelp')}</div>
          <ErrorText error={approveOpen.error} />
        </>}
      </Dialog>
      <Dialog open={!!closing} title={t('cash.closeBtn')} onClose={() => setClosing(null)} busy={closeS.busy || (nothing && !noCash && !closing?.empty && (blind || card.rule('close') === 'card'))}
        onSubmit={() => card.ask('close', (headers) => closeS.saveAsync({ path: `/pos/sessions/${open!.id}/close`, headers, body: { denominations: counts(closing!.counts), notes: closing!.notes, ...(nothing && closing!.empty ? { counted_cash: '0' } : {}) } }).catch((e) => { if (Object.keys(headers).length) throw e }))}>
        {closing && noCash && <>
          <div className="notice info"><Icon name="info" />{t('cash.noCashToCount')}</div>
          <label className="field">{t('cust.notes')}<textarea className="input" value={closing.notes} onChange={(e) => setClosing({ ...closing, notes: e.target.value })} /></label>
          <ErrorText error={closeS.error} />
        </>}
        {closing && !noCash && <>
          <div className="notice info"><Icon name="info" />{t(blind ? 'cash.blindHelp' : 'cash.countHelp')}</div>
          <CountTable value={closing.counts} onChange={(c) => setClosing({ ...closing, counts: c })} />
          {blind && nothing && <label className="chk">{t('cash.emptyDrawer')}<input type="checkbox" className="sw" checked={!!closing.empty} onChange={(e) => setClosing({ ...closing, empty: e.target.checked })} /></label>}
          {open?.expected_now && <div className="tot"><span className="muted">{t('cash.expected')}</span><span className="money">{formatKWD(open.expected_now, lang)}</span></div>}
          <label className="field">{t('cust.notes')}<textarea className="input" value={closing.notes} onChange={(e) => setClosing({ ...closing, notes: e.target.value })} /></label>
          <ErrorText error={closeS.error} />
        </>}
      </Dialog>
      {card.dialog}
      {counters && branch && <Counters branch={branch.id} rows={reg.all} onClose={() => setCounters(false)} />}
      {report && <ShiftReport id={report} onClose={() => setReport(null)} />}
    </>
  )
}
