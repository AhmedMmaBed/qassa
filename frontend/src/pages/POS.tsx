import { SvcIcon } from '../components/ServiceArt'
import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { api, ApiError, type Appointment, type CashSession, type Category, type Customer, type Invoice, type PackagePlan, type Product, type Quote, type Wallet } from '../api/client'
import { useAuth } from '../auth'
import { OfflineSetup } from '../offline/OfflineSetup'
import { useBranch } from '../branch'
import { overCashLimit } from '../cashLimit'
import { ErrorText } from '../components/ErrorText'
import { Head, Icon, Logo, nameOf, useToast, Pop, PopStack } from '../components/ui'
import { formatKWD, fromFils, toFils, safeFils } from '../money'
import { Rounding } from '../till/Rounding'
import { cashExtra, roundCash } from '../till/rounding'
import { Receipt } from './Invoices'
import { useServicesStaff } from './Bookings'
import { useSalonSettings } from './Settings'
import { ShiftDueNotice } from '../till/ShiftDueNotice'
import { usePayMethods } from '../payMethods'
import { useRegister } from '../register'
import { useHardware } from '../hardware/hardware'
import { HelpButton } from '../support/Help'
import { useAutoPrint } from '../till/autoPrint'
import { OnePress } from '../till/OnePress'
import { asksNumber, askNumber, knetNumber, type Quick } from '../till/onePress'
import { QuickCash } from '../till/QuickCash'
import { badAmount } from '../till/cart'
import { sentPlace, wasSold } from '../till/sent'
import { useCheckout } from '../till/useCheckout'
import { cartKey, dropCart, loadCart, storeCart, withoutCustomer } from '../till/salonCart'

type Kind = 'service' | 'product' | 'package'
type CartLine = { key: string; kind: Kind; id: number; staff_id: number | null; qty: number; discount: string; redeem_package_id: number | null; unit_price?: string }
type Mode = 'cash' | 'knet' | 'transfer' | 'split' | 'credit' | `custom:${number}`

export function useOpenSession() {
  const { branch } = useBranch()
  const { can } = useAuth()
  const reg = useRegister()
  return useQuery({ queryKey: ['session', branch?.id, 'open', reg.id], enabled: !!branch && can('cash.session.open'),
    queryFn: async () => (await api<CashSession[]>(`/pos/sessions?branch_id=${branch!.id}`)).find((s) => s.status === 'open' && (!reg.id || s.register === reg.id)) ?? null })
}

/** Debounce a value so the server quote is not asked on every keystroke. */
function useDebounced<T>(value: T, ms = 300) {
  const [v, setV] = useState(value)
  useEffect(() => { const h = setTimeout(() => setV(value), ms); return () => clearTimeout(h) }, [value, ms])
  return v
}

export default function POS() {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { can, membership, me } = useAuth()
  // Tablet / iPad mode (reference assets/css/tablet.css): full-screen, touch-sized till; remembered on the device.
  const [tablet, setTabletState] = useState(() => { try { return localStorage.getItem('qassa.tablet') === '1' } catch { return false } })
  const setTablet = (on: boolean) => { setTabletState(on); try { localStorage.setItem('qassa.tablet', on ? '1' : '0') } catch { /* private mode */ } }
  const kwTime = () => new Date().toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Kuwait' })
  const [clock, setClock] = useState(kwTime)
  useEffect(() => {
    document.body.classList.toggle('tablet', tablet)
    const id = tablet ? setInterval(() => setClock(kwTime()), 20000) : undefined
    return () => { document.body.classList.remove('tablet'); clearInterval(id) }
  }, [tablet])
  const { branch } = useBranch()
  const toast = useToast()
  const nav = useNavigate()
  const loc = useLocation()
  const { services, staff, branchServices, staffFor } = useServicesStaff()
  const cats = useQuery({ queryKey: ['categories'], queryFn: () => api<Category[]>('/catalog/categories') })
  const products = useQuery({ queryKey: ['products', branch?.id], enabled: !!branch && can('inventory.view'),
    queryFn: () => api<Product[]>(`/inventory/products?branch_id=${branch!.id}`) })
  const plans = useQuery({ queryKey: ['plans'], queryFn: () => api<PackagePlan[]>('/loyalty/plans') })
  const session = useOpenSession()
  const [tab, setTab] = useState<Kind>('service')
  const [cat, setCat] = useState<number | 'all'>('all')
  const [q, setQ] = useState('')
  const [lines, setLines] = useState<CartLine[]>([])
  const [appointment, setAppointment] = useState<Appointment | null>(null)
  const [cq, setCq] = useState('')
  const [customer, setCustomer] = useState<Customer | null>(null)
  const [beneficiary, setBeneficiary] = useState<number | null>(null)
  const [coupon, setCoupon] = useState('')
  const [points, setPoints] = useState('')
  const [tip, setTip] = useState('')
  const [tipStaff, setTipStaff] = useState<number | null>(null)
  // salon setting: staff picked once for the whole invoice instead of on every service line
  const salonSet = useSalonSettings(branch?.id).data
  const perInvoice = salonSet?.staff_assignment === 'invoice'
  const knetRef = salonSet?.knet_reference !== false
  const ownMethods = (usePayMethods().data ?? []).filter((m) => m.is_active)
  useEffect(() => { document.body.classList.add('till'); return () => document.body.classList.remove('till') }, [])   // fits the window
  const [invStaff, setInvStaff] = useState<number | null>(null)
  const [mode, setMode] = useState<Mode>('cash')
  const [tendered, setTendered] = useState('')
  const [split, setSplit] = useState({ cash: '', card: '' })
  const [ref, setRef] = useState('')
  const [paidNow, setPaidNow] = useState('')
  const [key, setKey] = useState<string>(() => crypto.randomUUID())
  const [receipt, setReceipt] = useState<Invoice | null>(null)
  const kidName = customer?.beneficiaries.find((b) => b.id === beneficiary && b.relation !== 'self')?.full_name ?? ''
  // Reference quick fields: child's name + guardian's mobile. Reuses the guardian if the number exists, adds the child if new.
  const [quick, setQuick] = useState({ child: '', phone: '' })
  const [quickBusy, setQuickBusy] = useState(false)
  const [quickErr, setQuickErr] = useState<unknown>(null)
  const quickAdd = async () => {
    setQuickBusy(true); setQuickErr(null)
    try {
      const digits = quick.phone.replace(/\D/g, '')
      const child = quick.child.trim()
      let c = (await api<Customer[]>(`/customers?q=${digits}`)).find((x) => x.phone.endsWith(digits.slice(-8)))
      if (!c) c = await api<Customer>('/customers', { method: 'POST', body: { full_name: t('pos.guardianOf', { name: child }), phone: digits, add_self: false } })
      let b = c.beneficiaries.find((x) => x.full_name.trim() === child)
      if (!b) { await api(`/customers/${c.id}/beneficiaries`, { method: 'POST', body: { full_name: child, relation: 'child' } }); c = await api<Customer>(`/customers/${c.id}`); b = c.beneficiaries.find((x) => x.full_name.trim() === child) }
      setCustomer(c); setBeneficiary(b?.id ?? null); setQuick({ child: '', phone: '' })
    } catch (x) { setQuickErr(x) } finally { setQuickBusy(false) }
  }
  const found = useQuery({ queryKey: ['customers', cq], enabled: cq.length >= 2 && !customer, queryFn: () => api<Customer[]>(`/customers?q=${encodeURIComponent(cq)}`) })
  const wallet = useQuery({ queryKey: ['wallet', customer?.id], enabled: !!customer, queryFn: () => api<Wallet>(`/customers/${customer!.id}/wallet`) })

  // coming from the bookings board: the visit's services and staff are pre-filled
  useEffect(() => {
    const a = (loc.state as { appointment?: Appointment } | null)?.appointment
    if (!a) return
    setAppointment(a)
    setLines(a.items.map((i) => ({ key: crypto.randomUUID(), kind: 'service', id: i.service_id, staff_id: i.staff_id, qty: 1, discount: '0', redeem_package_id: null })))
    if (a.customer) api<Customer>(`/customers/${a.customer}`).then((c) => { setCustomer(c); setBeneficiary(a.beneficiary) }).catch(() => undefined)
    nav('.', { replace: true, state: null })
  }, [loc.state, nav])

  // ---- the invoice being prepared survives a reload or a closed page (a switch in the till settings)
  const keep = !!salonSet?.till_keep_cart
  const place = cartKey(membership?.tenant_id, branch?.id, me?.id)
  const [kept, setKept] = useState('')                                  // the place this cart belongs to; nothing is written before it was read
  const [fromBooking, setFromBooking] = useState(() => !!(loc.state as { appointment?: Appointment } | null)?.appointment)
  useEffect(() => {
    if (!keep || !branch || kept === place) return
    if (kept) { reset(); setKept(''); return }                          // another branch: its own cart
    if (fromBooking) { setFromBooking(false); setKept(place); return }  // the booking just opened comes first
    const c = loadCart(place)
    if (!c) { setKept(place); return }
    let live = true
    const gone = (e: unknown) => { if (e instanceof ApiError && [403, 404].includes(e.status)) return null; throw e }
    Promise.all([c.appointment ? api<Appointment>(`/booking/appointments/${c.appointment}`).catch(gone) : null, c.customer ? api<Customer>(`/customers/${c.customer}`).catch(gone) : null]).then(([a, cust]) => {
      if (!live) return
      setKept(place)
      if (wasSold(c.key)) { dropCart(place); return }                   // its answer came while this was being read
      // a booking paid or cancelled meanwhile must not be paid again as an ordinary sale
      if (c.appointment && (!a || a.invoice_id || ['invoiced', 'cancelled', 'no_show'].includes(a.status))) { dropCart(place); toast(t('pos.cartBookingDone')); return }
      const x = cust ? c : withoutCustomer(c)
      setLines((now) => [...x.lines, ...now]); setKey(x.key); setAppointment(a); setCustomer(cust); setBeneficiary(cust?.beneficiaries.some((b) => b.id === x.beneficiary) ? x.beneficiary : null)
      setCoupon(x.coupon); setPoints(x.points); setTip(x.tip); setTipStaff(x.tipStaff); setInvStaff(x.invStaff); toast(t('pos.cartBack'))
    }).catch(() => undefined)                                           // no connection: it stays on the device for the next time
    return () => { live = false }
  }, [keep, branch, place, kept])   // eslint-disable-line react-hooks/exhaustive-deps -- read once for each place
  useEffect(() => { if (salonSet && !keep && branch) dropCart(place) }, [salonSet, keep, branch, place])      // switched off: nothing stays on the device
  useEffect(() => {
    if (keep && kept === place) storeCart(place, { key, lines, customer: customer?.id ?? null, beneficiary, appointment: appointment?.id ?? null, coupon, points, tip, tipStaff, invStaff })
  }, [keep, kept, place, key, lines, customer, beneficiary, appointment, coupon, points, tip, tipStaff, invStaff])

  const payload = (l: CartLine) => ({
    [l.kind === 'service' ? 'service_id' : l.kind === 'product' ? 'product_id' : 'package_plan_id']: l.id,
    staff_id: l.staff_id, qty: l.qty, discount: l.discount || '0', redeem_package_id: l.redeem_package_id,
    ...(l.unit_price !== undefined ? { unit_price: l.unit_price || null } : {}) })
  const cartBody = { branch_id: branch?.id, customer_id: customer?.id ?? null, coupon_code: coupon.trim(),
    redeem_points: Number(points) || 0, lines: lines.map(payload), appointment_id: appointment?.id ?? null }
  // the totals always come from the server: branch prices, coupons, points and package sessions are applied there
  const quoteKey = useDebounced(JSON.stringify(cartBody))
  const quote = useQuery({ queryKey: ['quote', quoteKey], enabled: !!branch && lines.length > 0, retry: false,
    queryFn: () => api<Quote>('/pos/quote', { method: 'POST', body: JSON.parse(quoteKey) }) })
  const fresh = quoteKey === JSON.stringify(cartBody) && !quote.isFetching && !!quote.data

  const name = (l: CartLine) => {
    if (l.kind === 'service') { const s = services.find((x) => x.id === l.id); return s ? nameOf(s, lang) : '…' }
    if (l.kind === 'product') { const p = products.data?.find((x) => x.id === l.id); return p ? nameOf(p, lang) : '…' }
    const p = plans.data?.find((x) => x.id === l.id); return p ? nameOf(p, lang) : '…'
  }
  const add = (kind: Kind, id: number) => {
    const prod = kind === 'product' ? products.data?.find((x) => x.id === id) : undefined
    const svc = kind === 'service' ? services.find((x) => x.id === id) : undefined
    if (svc?.open_price) { setLines([...lines, { key: crypto.randomUUID(), kind, id, qty: 1, discount: '0', redeem_package_id: null, unit_price: '',
      staff_id: perInvoice ? invStaff : staffFor(id).length === 1 ? staffFor(id)[0].id : null }]); return }
    if (prod?.open_price) { setLines([...lines, { key: crypto.randomUUID(), kind, id, qty: 1, discount: '0', redeem_package_id: null, staff_id: null, unit_price: '' }]); return }   // price typed at the till
    const ex = lines.find((l) => l.kind === kind && l.id === id && !l.redeem_package_id && kind !== 'package')
    if (ex && !appointment) setLines(lines.map((l) => (l === ex ? { ...l, qty: l.qty + 1 } : l)))
    else setLines([...lines, { key: crypto.randomUUID(), kind, id, qty: 1, discount: '0', redeem_package_id: null,
      staff_id: kind !== 'service' ? null : perInvoice ? invStaff : staffFor(id).length === 1 ? staffFor(id)[0].id : null }])
  }
  const inCart = new Set(lines.filter((l) => l.kind === 'service').map((l) => l.id))
  const upsells = [...new Set(lines.filter((l) => l.kind === 'service').map((l) => services.find((x) => x.id === l.id)?.upsell).filter((x): x is number => !!x))]
    .filter((id) => !inCart.has(id)).map((id) => branchServices.find((x) => x.id === id)).filter((x): x is NonNullable<typeof x> => !!x)
  const setLine = (k: string, p: Partial<CartLine>) => setLines(lines.map((l) => (l.key === k ? { ...l, ...p } : l)))
  const reset = () => {
    setLines([]); setInvStaff(null); setAppointment(null); setCustomer(null); setBeneficiary(null); setCq(''); setCoupon(''); setPoints(''); setTip(''); setTipStaff(null)
    setTendered(''); setSplit({ cash: '', card: '' }); setRef(''); setPaidNow(''); setMode('cash'); setKey(crypto.randomUUID())
  }

  const deposit = toFils(quote.data?.deposit ?? '0')   // paid online at booking; the server applies it first
  const total = toFils(quote.data?.total ?? '0') - deposit + safeFils(tip)
  const totalStr = fromFils(total)
  type PayRow = { method: string; amount: string; reference?: string; method_id?: number }
  const payments = (mode: Mode, ref: string): PayRow[] => {
    if (total === 0n) return []
    if (mode === 'cash') return [{ method: 'cash', amount: totalStr }]
    if (mode === 'knet' || mode === 'transfer') return [{ method: mode, amount: totalStr, reference: ref }]
    if (mode.startsWith('custom:')) return [{ method: 'custom', method_id: Number(mode.slice(7)), amount: totalStr, reference: ref }]
    if (mode === 'split') return [{ method: 'cash', amount: split.cash || '0' }, { method: 'knet', amount: split.card || '0', reference: ref }].filter((p) => safeFils(p.amount) > 0n)
    return paidNow && safeFils(paidNow) > 0n ? [{ method: 'cash', amount: paidNow }] : []
  }
  // the limit is on the sale itself: deposit included, tip left out
  const noCash = overCashLimit(quote.data?.total, salonSet?.cash_limit) && payments(mode, ref).some((p) => p.method === 'cash')
  const splitBad = mode === 'split' && (badAmount(split.cash) || badAmount(split.card))
  const splitOk = mode !== 'split' || !splitBad && safeFils(split.cash) + safeFils(split.card) === total
  const extra = cashExtra(payments(mode, ref), total, salonSet?.cash_rounding)
  const change = mode === 'cash' && tendered ? safeFils(tendered) - total - extra : null
  const needsDrawer = session.data === null   // no sale of any kind while the shift is closed
  const { save, busy, error } = useCheckout(sentPlace(membership?.tenant_id, branch?.id), [['appointments'], ['invoices'], ['session'], ['products'], ['wallet']], (inv) => {
    setReceipt(inv); toast(t('pos.done', { n: inv.number })); reset()
  })
  const printer = useHardware().receipt
  const finished = useAutoPrint(salonSet?.till_auto_print ? printer : null)
  const checkout = (how: Mode = mode, number = ref) => save({ path: '/pos/checkout', idempotencyKey: key, body: {
    ...cartBody, appointment_id: appointment?.id ?? null, beneficiary_id: beneficiary, expected_total: quote.data!.total,
    tip: tip || '0', tip_staff_id: safeFils(tip) > 0n ? tipStaff : null, payments: roundCash(payments(how, number), total, salonSet?.cash_rounding) } }, totalStr)
  const ready = lines.length > 0 && !busy && fresh && !lines.some((l) => l.unit_price !== undefined && !(Number(l.unit_price) > 0)) && !needsDrawer && !(safeFils(tip) > 0n && !tipStaff)
  const onePress = (m: Quick) => {
    const number = m === 'knet' ? knetNumber(mode, ref) : ''
    setMode(m); setRef(number); setTendered('')      // what the ordinary button would send if this press gets no answer
    if (asksNumber(m, knetRef, number)) askNumber(); else checkout(m, number)
  }

  if (!branch) return <p className="muted">{t('common.loading')}</p>
  const staffName = (id: number) => { const p = staff.find((x) => x.id === id); return p ? (lang === 'en' && p.full_name_en ? p.full_name_en : p.full_name_ar) : '' }
  const myCats = (cats.data ?? []).filter((c) => c.business_type === branch.business_type)
  const match = (x: { name_ar: string; name_en?: string }) => !q || nameOf(x, lang).toLowerCase().includes(q.toLowerCase())
  const shownServices = branchServices.filter((s) => (cat === 'all' || s.category === cat) && match(s))
  const shownProducts = (products.data ?? []).filter((p) => p.is_active && p.kind === 'retail' && (p.sale_price || p.open_price) && match(p))
  const shownPlans = (plans.data ?? []).filter((p) => p.is_active && branchServices.some((s) => s.id === p.service) && match(p))
  const pkgFor = (serviceId: number) => (wallet.data?.packages ?? []).filter((p) => p.service_id === serviceId && p.sessions_left > 0)
  return (
    <div id="v-pos">
      <div className="tbar tonly"><Logo biz={membership!.tenant_business_type} title={membership!.tenant_name} sub={t('nav.branchSub', { name: nameOf(branch, lang) })} />
        <span className="clock">{clock}</span>
        <HelpButton className="btn sm" />
        <button className="btn sm" onClick={() => { setTablet(false); nav('/bookings') }}><Icon name="calendar" />{t('nav.bookingsShort')}</button>
        <button className="btn sm" onClick={() => setTablet(false)}><Icon name="grid" />{t('pos.menu')}</button></div>
      <Head title={t('nav.pos')} sub={`${nameOf(branch, lang)} · ${new Date().toLocaleDateString(lang === 'ar' ? 'ar-KW' : 'en-GB', { weekday: 'long', day: 'numeric', month: 'long', timeZone: 'Asia/Kuwait' })}`}>
        <button className="btn" onClick={() => setTablet(true)}>📱 {t('pos.tablet')}</button>
        <input className="input" placeholder={t('pos.search')} style={{ width: 240 }} value={q} onChange={(e) => setQ(e.target.value)} />
      </Head>
      <PopStack>
        {session.data === null && <Pop id="shift-closed" tone="bad" icon="alert" keep>{t('pos.shiftClosed')}{can('cash.session.open') && <> <Link to="/cash" style={{ color: 'inherit', fontWeight: 700 }}>{t('pos.openDrawer')}</Link></>}</Pop>}
        <OfflineSetup />
      </PopStack>
      <ShiftDueNotice shift={session.data} />
      <div className="pos">
        <div className="tleft">
          <div className="tsearch tonly"><input className="input" placeholder={t('pos.search')} value={q} onChange={(e) => setQ(e.target.value)} /></div>
          {/* one chip row like the reference: all · offers · each category · products */}
          <div className="seg cats">
            <button className={tab === 'service' && cat === 'all' ? 'on' : ''} onClick={() => { setTab('service'); setCat('all') }}>{t('pos.all')}</button>
            {shownPlans.length > 0 && <button className={tab === 'package' ? 'on' : ''} onClick={() => setTab('package')}>🎁 {t('pos.offers')}</button>}
            {myCats.map((c) => <button key={c.id} className={tab === 'service' && cat === c.id ? 'on' : ''} onClick={() => { setTab('service'); setCat(c.id) }}>{nameOf(c, lang)}</button>)}
            {can('inventory.view') && <button className={tab === 'product' ? 'on' : ''} onClick={() => setTab('product')}>{t('pos.tab.product')}</button>}
          </div>
          {tab === 'service' && <>
            <div className="grid items">
              {shownServices.map((s) => <button key={s.id} className="item" disabled={!s.current_price && !s.open_price} onClick={() => add('service', s.id)}>
                <SvcIcon s={s} /><b>{nameOf(s, lang)}</b>
                <span className="cap muted"><bdi>{s.duration_minutes}</bdi> {t('svc.min')}</span>
                <span className="money">{s.open_price ? t('inv2.openPrice') : s.current_price ? formatKWD(s.current_price, lang) : t('svc.noPrice')}</span></button>)}
              {shownServices.length === 0 && <div className="empty">{t('pos.noItems')}</div>}
            </div>
          </>}
          {tab === 'product' && <div className="grid items">
            {shownProducts.map((p) => { const qty = Number(p.stock.qty); return <button key={p.id} className="item" disabled={qty <= 0} onClick={() => add('product', p.id)}>
              <span className="ic"><Icon name="box" /></span><b>{nameOf(p, lang)}</b>
              <span className={`stk pill ${qty > 5 ? 'mute' : qty > 0 ? 'warn' : 'bad'}`}><bdi>{qty}</bdi></span>
              <span className="money">{p.open_price ? t('inv2.openPrice') : formatKWD(p.sale_price!, lang)}</span></button> })}
            {shownProducts.length === 0 && <div className="empty">{t('pos.noItems')}</div>}
          </div>}
          {tab === 'package' && <div className="grid items">
            {shownPlans.map((p) => <button key={p.id} className="item" onClick={() => add('package', p.id)}>
              <span className="ic"><Icon name="layers" /></span><b>{nameOf(p, lang)}</b>
              <span className="cap muted">{t('pkg.sessions', { n: p.sessions })}</span>
              <span className="money">{formatKWD(p.price, lang)}</span></button>)}
          </div>}
        </div>

        <div className="card cart">
          <div className="row sb"><h2>{t('pos.invoice')}</h2><button className="btn ghost sm danger" onClick={reset}>{t('pos.clear')}</button></div>
          {appointment && <div className="notice info"><Icon name="calendar" />{t('pos.fromBooking', { name: appointment.beneficiary_name || appointment.customer_name })}</div>}
          {customer ? <div className="li"><span className="av">{(kidName || customer.full_name)[0]}</span><div className="grow"><b>{kidName || customer.full_name}</b>{kidName && <span className="cap muted"> · {customer.full_name}</span>} <bdi className="cap muted">+{customer.phone}</bdi>
            {wallet.data && <div className="cap muted">⭐ <bdi>{wallet.data.points}</bdi> {t('pos.pointsUnit')}{wallet.data.packages.length > 0 && ` · ${t('pos.hasPackages', { n: wallet.data.packages.length })}`}</div>}</div>
            {!appointment && <button className="btn sm ghost" onClick={() => { setCustomer(null); setBeneficiary(null); setPoints(''); setLines(lines.map((l) => ({ ...l, redeem_package_id: null }))) }}><Icon name="close" /></button>}</div>
            : <>
              <input className="input" placeholder={t('pos.customer')} value={cq} onChange={(e) => setCq(e.target.value)} />
              {can('customers.manage') && !cq && branch?.business_type === 'kids' && <div className="two">
                <label className="field">{t('pos.childName')}<input className="input" placeholder={t('pos.childPh')} value={quick.child} onChange={(e) => setQuick({ ...quick, child: e.target.value })} /></label>
                <label className="field">{t('pos.guardianPhone')}<input className="input" dir="ltr" inputMode="tel" placeholder="5xxxxxxx" value={quick.phone} onChange={(e) => setQuick({ ...quick, phone: e.target.value.replace(/[^\d+]/g, '') })} /></label>
              </div>}
              {quick.child.trim() && quick.phone.length >= 8 && !cq && <button className="btn sm" disabled={quickBusy} onClick={quickAdd}><Icon name="user-plus" />{t('pos.quickAdd')}</button>}
              <ErrorText error={quickErr} />
              {found.data && found.data.length > 0 && <div className="list">{found.data.slice(0, 4).map((c) => <button key={c.id} className="li btn ghost" style={{ justifyContent: 'flex-start' }}
                onClick={() => { setCustomer(c); setBeneficiary(c.beneficiaries.find((b) => b.relation !== 'self')?.id ?? c.beneficiaries[0]?.id ?? null) }}>
                <b>{c.full_name}</b> <bdi className="cap muted">+{c.phone}</bdi></button>)}</div>}
            </>}
          {customer && customer.beneficiaries.length > 1 && <select className="input" value={beneficiary ?? ''} onChange={(e) => setBeneficiary(Number(e.target.value))}>
            {customer.beneficiaries.map((b) => <option key={b.id} value={b.id}>{b.full_name}</option>)}</select>}

          {perInvoice && lines.some((l) => l.kind === 'service') && <label className="field">{t('pos.invStaff')}
            <select className="input" value={invStaff ?? ''} onChange={(e) => { const v = Number(e.target.value) || null; setInvStaff(v)
              setLines(lines.map((l) => (l.kind === 'service' ? { ...l, staff_id: v } : l))); if (v && !tipStaff) setTipStaff(v) }}>
              <option value="">{t('pos.staff')}</option>
              {staff.filter((p) => p.is_active && (!branch || p.branch_ids.includes(branch.id))).map((p) => <option key={p.id} value={p.id}>{staffName(p.id)}</option>)}</select></label>}
          <div className="lines">
            {lines.map((l, i) => <div className="line" key={l.key}>
              <b className="small">{name(l)}{l.kind !== 'service' && <> <span className="pill mute">{t(`pos.tab.${l.kind}`)}</span></>}</b>
              <span className="money small">{fresh && quote.data!.lines[i] ? formatKWD(quote.data!.lines[i].total, lang) : '…'}</span>
              {l.kind === 'service' && !perInvoice ? <select className="input" style={{ padding: '4px 8px', fontSize: 13 }} value={l.staff_id ?? ''} onChange={(e) => setLine(l.key, { staff_id: Number(e.target.value) || null })}>
                <option value="">{t('pos.staff')}</option>
                {staffFor(l.id).map((p) => <option key={p.id} value={p.id}>{staffName(p.id)}</option>)}</select> : <span />}
              <div className="qty">
                <button onClick={() => l.qty > 1 ? setLine(l.key, { qty: l.qty - 1 }) : setLines(lines.filter((x) => x.key !== l.key))} aria-label="-">−</button>
                <bdi>{l.qty}</bdi><button disabled={l.kind === 'package'} onClick={() => setLine(l.key, { qty: l.qty + 1 })} aria-label="+">+</button>
              </div>
              {l.unit_price !== undefined && <label className="field" style={{ gridColumn: '1 / -1' }}>{t('pos.enterPrice')}
                <input className="input" dir="ltr" inputMode="decimal" autoFocus placeholder="0.000" value={l.unit_price} onChange={(e) => setLine(l.key, { unit_price: e.target.value })} /></label>}
              {l.kind === 'service' && pkgFor(l.id).length > 0 && <label className="cap row" style={{ gridColumn: '1 / -1', gap: 6 }}>
                <input type="checkbox" checked={!!l.redeem_package_id} onChange={(e) => setLine(l.key, { redeem_package_id: e.target.checked ? pkgFor(l.id)[0].id : null, discount: '0' })} />
                {t('pos.usePackage', { left: pkgFor(l.id)[0].sessions_left })}</label>}
              {!l.redeem_package_id && (can('pos.discount.line') || can('pos.discount.override')) && <label className="cap muted row" style={{ gridColumn: '1 / -1', gap: 6 }}>{t('pos.discount')}
                <input className="input" dir="ltr" inputMode="decimal" style={{ width: 90, padding: '3px 8px' }} value={l.discount} onChange={(e) => setLine(l.key, { discount: e.target.value })} /></label>}
            </div>)}
            {lines.length === 0 && <div className="empty small">{t('pos.empty')}</div>}
          </div>
          {upsells.length > 0 && <div className="row" style={{ gap: 6, flexWrap: 'wrap', margin: '4px 0 8px' }}>
            {upsells.map((u) => <button key={u.id} type="button" className="btn sm" style={{ borderRadius: 99, background: 'var(--brand-soft)' }} onClick={() => add('service', u.id)}>✨ {t('pos.upsell', { name: nameOf(u, lang) })}</button>)}</div>}

          <div className="two">
            <input className="input" dir="ltr" placeholder={t('pos.coupon')} style={{ textTransform: 'uppercase' }} value={coupon} onChange={(e) => setCoupon(e.target.value)} />
            {customer && (wallet.data?.points ?? 0) > 0
              ? <input className="input" dir="ltr" inputMode="numeric" placeholder={t('pos.redeemPoints', { n: wallet.data!.points })} value={points} onChange={(e) => setPoints(e.target.value.replace(/\D/g, ''))} />
              : <span />}
          </div>
          {quote.error ? <ErrorText error={quote.error} /> : null}
          {quote.data && <>
            <div className="tot"><span className="muted">{t('pos.subtotal')}</span><span className="money">{formatKWD(quote.data.subtotal, lang)}</span></div>
            <div className="tot"><span className="muted">{t('pos.discount')}{quote.data.coupon_discount !== '0.000' && ` (${t('pos.couponApplied')})`}{quote.data.points > 0 && ` (⭐ ${quote.data.points})`}</span><span className="money">{formatKWD(quote.data.discount_total, lang)}</span></div>
            {quote.data.tax_total && <div className="cap muted">{t('tax.included')}: <span className="money">{formatKWD(quote.data.tax_total, lang)}</span></div>}
            {deposit > 0n && <div className="tot"><span className="muted">{t('pos.depositPaid')}</span><span className="money">-{formatKWD(quote.data.deposit!, lang)}</span></div>}
          </>}
          <div className="two">
            <label className="field">{t('pos.tip')}<input className="input" dir="ltr" inputMode="decimal" placeholder="0.000" value={tip} onChange={(e) => setTip(e.target.value)} /></label>
            {safeFils(tip) > 0n ? <label className="field">{t('pos.tipFor')}<select className="input" value={tipStaff ?? ''} onChange={(e) => setTipStaff(Number(e.target.value) || null)}>
              <option value="">—</option>{staff.filter((p) => p.is_active).map((p) => <option key={p.id} value={p.id}>{staffName(p.id)}</option>)}</select></label> : <span />}
          </div>
          <div className="tot big"><span>{t('pos.total')}</span><span className="money">{quote.data ? formatKWD(totalStr, lang) : '—'}</span></div>

          {salonSet?.till_one_press && mode !== 'split' && mode !== 'credit' && <OnePress due={total} round={salonSet.cash_rounding} ready={ready} noCash={overCashLimit(quote.data?.total, salonSet.cash_limit) ? t('errors.cash_over_limit') : undefined} onPay={onePress} />}
          {total > 0n && <div className="pay">
            {(['cash', 'knet', 'transfer', 'split'] as const).map((m) => <button key={m} className={mode === m ? 'on' : ''} onClick={() => setMode(m)}>{t(`pos.m.${m}`)}</button>)}
            {ownMethods.map((m) => <button key={m.id} className={mode === `custom:${m.id}` ? 'on' : ''} onClick={() => setMode(`custom:${m.id}`)}>{(i18n.language === 'en' && m.name_en) || m.name_ar}</button>)}
            {can('pos.credit_sale') && <button className={mode === 'credit' ? 'on' : ''} onClick={() => setMode('credit')}>{t('pos.m.credit')}</button>}
          </div>}
          {total > 0n && mode === 'cash' && <>
            <label className="field">{t('pos.tendered')}<input className="input" dir="ltr" inputMode="decimal" value={tendered} onChange={(e) => setTendered(e.target.value)} /></label>
            {salonSet?.till_quick_cash && <QuickCash due={total + extra} value={tendered ? safeFils(tendered) : null} onPick={setTendered} />}
            {change !== null && <div className="tot"><span className="muted">{t('pos.change')}</span><b className="money">{change >= 0n ? formatKWD(fromFils(change), lang) : '—'}</b></div>}
          </>}
          {mode === 'split' && <div className="two">
            <label className="field">{t('pos.m.cash')}<input className="input" dir="ltr" inputMode="decimal" value={split.cash} onChange={(e) => setSplit({ ...split, cash: e.target.value })} /></label>
            <label className="field">{t('pos.m.knet')}<input className="input" dir="ltr" inputMode="decimal" value={split.card} onChange={(e) => setSplit({ ...split, card: e.target.value })} /></label>
          </div>}
          {splitBad && <div className="notice bad" role="alert">{t('errors.invalid_amount')}</div>}
          <Rounding extra={extra} cash={(mode === 'split' ? safeFils(split.cash) : total) + extra} />
          {(mode === 'transfer' || (knetRef && (mode === 'knet' || (mode === 'split' && safeFils(split.card) > 0n))) || ownMethods.some((m) => mode === `custom:${m.id}` && m.needs_reference)) && total > 0n &&
            <label className="field">{t(mode === 'transfer' ? 'pos.transferRef' : mode.startsWith('custom:') ? 'pos.txRef' : 'pos.knetRef')}<input id={mode === 'knet' ? 'knet-ref' : undefined} className="input" dir="ltr" value={ref} onChange={(e) => setRef(e.target.value)} /></label>}
          {mode === 'credit' && <>
            <div className="small muted">{t('pos.creditHelp')}</div>
            <label className="field">{t('pos.paidNow')}<input className="input" dir="ltr" inputMode="decimal" value={paidNow} onChange={(e) => setPaidNow(e.target.value)} /></label>
          </>}
          {noCash && <div className="notice bad">{t('errors.cash_over_limit')}</div>}
          {!splitOk && <div className="notice bad">{t('pos.splitMismatch')}</div>}
          <ErrorText error={error} />
          {keep && error instanceof ApiError && error.code === 'idempotency_key_mismatch' && <div className="notice">{t('pos.cartPaidBefore')}</div>}
          <button id="checkout" className="btn brand lg" disabled={!ready || !splitOk || noCash}
            onClick={() => checkout()}>{busy ? t('common.loading') : t('pos.checkout')}</button>
        </div>
      </div>
      {receipt && <Receipt invoice={receipt} onOpen={() => finished(receipt)} onClose={() => setReceipt(null)} />}
    </div>
  )
}

export { safeFils }
