import { here, link } from './base'
import { setShopWords } from './i18n/words'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Trans, useTranslation } from 'react-i18next'
import { Navigate, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from './auth'
import { useFeatures } from './features'
import { BranchProvider, useBranch } from './branch'
import { LangToggle } from './components/ErrorText'
import { Icon, Logo, useBizTheme, type Biz } from './components/ui'
import { Kuw1Logo } from './falcon'
import Bookings from './pages/Bookings'
import Cash from './pages/Cash'
import Customers from './pages/Customers'
import Invoices from './pages/Invoices'
import Installments from './pages/Installments'
import POS from './pages/POS'
import RetailPOS from './pages/RetailPOS'
import Quotations from './pages/Quotations'
import Promotions from './crm/Promotions'
import GiftCards from './crm/GiftCards'
import OfflinePOS from './pages/OfflinePOS'
import CustomerDisplay from './display/CustomerDisplay'
import Devices from './hardware/Devices'
import TillSettings from './till/TillSettings'
import { LostAnswer, ParkedSales } from './till/LostAnswer'
import { cartKey, dropCart } from './till/salonCart'
import { sentPlace } from './till/sent'
import { useSent } from './till/useCheckout'
import HardwareHost from './hardware/HardwareHost'
import Labels from './hardware/Labels'
import OfflineReceipts from './pages/OfflineReceipts'
import { useRegister } from './register'
import { OfflineProvider, useOffline } from './offline/OfflineProvider'
import { OfflineBanner } from './offline/OfflineSetup'
import JournalEntry from './pages/JournalEntry'
import { PlatformBooks } from './pages/PlatformBooks'
import Login from './pages/Login'
import Org from './pages/Org'
import { PlatformPlans, PlatformTenants } from './pages/Platform'
import { PlatformBilling, PlatformHome, PlatformLeads, PlatformSettingsPage, PlatformSupport } from './pages/PlatformConsole'
import { OwnerFeatures, PlatformFeatures } from './pages/Features'
import Reports, { CompanyHome, Home } from './pages/Reports'
import Settings, { useTraining } from './pages/Settings'
import Support from './pages/Support'
import { api, type Appointment } from './api/client'
import Services from './pages/Services'
import Staff from './pages/Staff'
import Subscription from './pages/Subscription'
import Payables from './pages/Payables'
import TrialBalance from './pages/TrialBalance'
import WhatsApp from './pages/WhatsApp'
import Imports from './pages/Imports'
import Inventory from './pages/Inventory'
import Loyalty from './pages/Loyalty'
import LoyaltyPrograms from './pages/LoyaltyPrograms'
import { LoyaltyCard, LoyaltyJoin } from './pages/LoyaltyPublic'
import Marketing from './pages/Marketing'
import Social from './pages/Social'
import Commissions from './pages/Commissions'
import BuyingSettings from './pages/BuyingSettings'
import Purchasing from './pages/Purchasing'
import Stock, { STOCK_FEATURES } from './pages/Stock'
import Insights from './reporting/Insights'
import RetailReports from './reporting/RetailReports'
import Products from './pages/Products'
import ProductView from './pages/ProductView'
import SupplierAccounts from './pages/SupplierAccounts'
import { closest, gather, type Module, type NavItem, type Page } from './moduleList'
import { ModuleShell } from './modules'
import type { Loc } from './tabs'
import Users from './pages/Users'
import SetPassword from './pages/SetPassword'
import SignUp from './signup/SignUp'
import { TrialNotes } from './signup/TrialNotes'
import { CrashGuard } from './support/CrashGuard'
import { HelpButton, HelpProvider } from './support/Help'
import Rate from './pages/Rate'
import Pay from './pages/Pay'
import OnlinePayments from './pages/OnlinePayments'
import PlatformPayments from './pages/PlatformPayments'
import Feedback from './pages/Feedback'
import RetailBooks from './accounting/RetailBooks'
import Tax from './accounting/Tax'
import Policies from './accounting/Policies'
import XbrlReport from './pages/XbrlReport'
import Treasury from './pages/Treasury'
import { Assets, Expenses, Periods, Settlements, Statements } from './pages/Finance'

const ACCOUNT_PERMS = ['inventory.order', 'inventory.order.approve', 'report.view.cost_profit']
/** Any of these opens at least one retail report; the server decides which. */
const REPORT_PERMS = ['pos.invoices.view', 'inventory.view', 'accounting.view', 'report.view.cost_profit']

const ellipsis = { display: 'block', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' } as const

function Shell({ biz, plat, title, sub, groups, children }: {
  biz: Biz; plat?: boolean; title: string; sub: string; groups: [string, NavItem[]][]; children: React.ReactNode
}) {
  const { t, i18n } = useTranslation()
  const { me, membership, logout } = useAuth()
  const nav = useNavigate()
  const loc = useLocation()
  // The closest entry: /reports/retail is not also /reports.
  const at = groups.flatMap(([, items]) => items).filter((x) => x.show && loc.pathname.startsWith(x.path)).reduce((a, x) => (x.path.length > a.length ? x.path : a), '')
  const [open, setOpen] = useState(false)
  useBizTheme(biz)
  const { company, branch, setCompany } = useBranch()
  const ownerInBranch = !!membership?.all_branches && !membership.support && !company && !!branch
  const role = membership ? (i18n.language === 'en' ? membership.role_name.en : membership.role_name.ar) : t('platform.staff')
  const brand = plat ? <div className="plogo"><Kuw1Logo /><span>{sub}</span></div> : <Logo biz={biz} title={title} sub={sub} />   // KUW1's own console
  return (
    <div className="app">
      <aside className={`nav${plat ? ' plat' : ''}${open ? ' open' : ''}`}>
        {brand}
        <HelpButton className="" />
        {!plat && <BranchSelect />}
        {groups.map(([g, items]) => {
          const vis = items.filter((x) => x.show)
          return vis.length ? <div key={g}>
            <div className="grp">{g}</div>
            {vis.map((x) => <button key={x.path} className={x.path === at ? 'on' : ''}
              onClick={() => { nav(x.path); setOpen(false) }}><Icon name={x.icon} /><span>{x.label}</span>{!!x.badge && <span className="badge">{x.badge}</span>}</button>)}
          </div> : null
        })}
        <div className="me">
          <span className="av">{(me!.full_name || me!.email)[0].toUpperCase()}</span>
          <div style={{ flex: 1, lineHeight: 1.4, minWidth: 0, overflow: 'hidden' }}><b className="small" style={ellipsis}>{me!.full_name || me!.email}</b><div className="cap muted" style={ellipsis}>{role}</div></div>
          <LangToggle className="btn sm ghost" short />
          <button className="btn sm ghost" onClick={logout} title={t('common.logout')} aria-label={t('common.logout')} style={{ color: 'inherit' }}><Icon name="logout" /></button>
        </div>
      </aside>
      <div>
        <div className={`topbar${plat ? ' plat' : ''}`}>{brand}
          <div className="row" style={{ flexWrap: 'nowrap' }}><HelpButton className="btn sm" /><button className="btn sm" onClick={() => setOpen(!open)} aria-label={t('common.menu')}><Icon name="menu" /></button></div></div>
        {ownerInBranch && <div className="imp" style={{ background: 'var(--brand-900)' }}><span><Icon name="store" /> <Trans i18nKey="nav.ownerIn" values={{ name: bName(branch!, i18n.language) }} components={{ b: <b /> }} /></span>
          <button className="btn sm" onClick={() => { setCompany(true); nav('/company') }}>{t('nav.backCompany')}</button></div>}
        {membership?.support && <SupportBanner />}
        {membership && <><TrainingBanner /><TrialNotes /></>}
        {membership && !plat && !membership.support && <OfflineBanner />}
        <main>{children}</main>
      </div>
    </div>
  )
}

/** A shop's modules, or the menu at the side for everyone else. */
type Shop = { modules: Module[]; till?: Page; home: string; blocked: React.ReactNode; pages: (at?: Loc) => React.ReactNode }
function Frame({ modules: m, ...rest }: Parameters<typeof Shell>[0] & { modules?: Shop }) {
  return m ? <ShopFrame {...m} title={rest.title} /> : <Shell {...rest} />
}

function ShopFrame({ title, ...m }: Shop & { title: string }) {
  const { t, i18n } = useTranslation()
  const { me, membership, logout } = useAuth()
  useBizTheme('retail')
  const role = i18n.language === 'en' ? membership!.role_name.en : membership!.role_name.ar
  return <ModuleShell {...m} key={membership!.tenant_id} tenant={membership!.tenant_id} title={title} branch={<BranchSelect />} banners={<>{membership!.support && <SupportBanner />}<TrainingBanner /><TrialNotes />{!membership!.support && <OfflineBanner />}</>}
    me={{ name: me!.full_name || me!.email, role, actions: <><LangToggle className="btn sm" short /><button className="btn sm" onClick={logout}><Icon name="logout" />{t('common.logout')}</button></> }} />
}

/** The till switches to offline selling by itself when the connection drops (D-013). */
function TillRoute() {
  const { online } = useOffline()
  const { branch } = useBranch()
  const { has, mode, ready } = useFeatures(branch?.id)
  const [busy, setBusy] = useState(false)      // a receipt made offline is still on the screen: let the cashier finish with it
  const { me, membership } = useAuth()
  const [n, setN] = useState(0)
  const place = sentPlace(membership?.tenant_id, branch?.id)
  // a sale on its way keeps its screen: the offline till would hold the same goods, and sell them a second time
  const held = useSent(place).some((x) => !x.parked) && ready && !busy
  const next = () => { dropCart(`qassa.till.${membership?.tenant_id}.${branch?.id}`); dropCart(cartKey(membership?.tenant_id, branch?.id, me?.id)); setN(n + 1) }
  return <><ParkedSales place={place} online={online} /><LostAnswer place={place} onPark={next} />
    {online && !busy && !ready ? null : (!online && !held) || busy ? <OfflinePOS key={n} onBusy={setBusy} /> : has('retail_pos') && mode !== 'salon' ? <RetailPOS key={n} /> : <POS key={n} />}</>
}

function TrainingBanner() {
  const { t } = useTranslation()
  const { membership } = useAuth()
  const nav = useNavigate()
  if (!useTraining()) return null
  return <div className="notice" style={{ margin: '12px 16px 0' }}><Icon name="info" /><span className="grow">{t('train.banner')}</span>
    {membership?.role === 'owner' && !membership.self_opened && <button className="btn sm" onClick={() => nav('/settings')}>{t('train.start')}</button>}</div>
}

function SupportBanner() {
  const { t } = useTranslation()
  const { membership } = useAuth()
  const books = membership!.role === 'books'
  const end = async () => {
    await api(`/platform/tenants/${membership!.tenant_id}/${books ? 'books' : 'support'}`, { method: 'DELETE' }).catch(() => undefined)
    sessionStorage.removeItem('qassa.tenant')
    window.location.assign(link(books ? '/platform/books' : '/platform/tenants'))
  }
  return <div className="notice bad" style={{ margin: '12px 16px 0' }}><Icon name="shield" />
    <span className="grow">{t(books ? 'pbk.banner' : 'pc.supportBanner', { name: membership!.tenant_name, until: new Date(membership!.expires_at!).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Kuwait' }) })}</span>
    <button className="btn sm" onClick={end}>{t('pc.endSupport')}</button></div>
}

const bName = (b: { name_ar: string; name_en?: string }, lang: string) => (lang === 'en' && b.name_en ? b.name_en : b.name_ar)

/** Reference: "🏢 كل الفروع" switches an all-branches member to the company view; picking a branch enters it. */
function BranchSelect() {
  const { t, i18n } = useTranslation()
  const { membership } = useAuth()
  const { branch, branches, setBranchId, company, setCompany } = useBranch()
  const nav = useNavigate()
  const canCo = !!membership?.all_branches
  if (branches.length < 2 && !canCo) return null
  return <select className="input" style={{ margin: '0 4px 6px', width: 'auto' }} aria-label={t('nav.branch')} value={company ? 'all' : branch?.id ?? ''}
    onChange={(e) => {
      if (e.target.value === 'all') { setCompany(true); nav('/company'); return }
      setBranchId(Number(e.target.value)); if (company) { setCompany(false); nav('/home') }
    }}>
    {canCo && <option value="all">{t('nav.allBranches')}</option>}
    {branches.map((b) => <option key={b.id} value={b.id}>{t('nav.branchOf', { name: bName(b, i18n.language) })}</option>)}
  </select>
}

function TenantPicker() {
  const { t, i18n } = useTranslation()
  const { me, chooseTenant, logout } = useAuth()
  useBizTheme('retail')
  return (
    <div className="login stage"><Kuw1Logo /><div className="card">
      <h1>{t('tenant.choose')}</h1>
      {me!.memberships.length === 0 && <p className="muted">{t('tenant.none')}</p>}
      <div className="list">{me!.memberships.map((m) => <button key={m.tenant_id} className="btn" style={{ justifyContent: 'space-between' }} onClick={() => chooseTenant(m.tenant_id)}>
        <span>{m.tenant_name}</span><span className="muted small">{i18n.language === 'en' ? m.role_name.en : m.role_name.ar}</span></button>)}</div>
      <button className="btn ghost" onClick={logout}>{t('common.logout')}</button>
    </div></div>
  )
}

export default function App() {
  const { t } = useTranslation()
  const { me, loading, membership, can } = useAuth()
  setShopWords(membership?.tenant_business_type === 'retail')
  if (loading) return <div className="center muted">{t('common.loading')}</div>
  if (here() === '/set-password') return <SetPassword />
  if (here() === '/signup') return <SignUp />
  if (here().startsWith('/rate/')) return <Rate />
  if (here().startsWith('/pay/')) return <Pay />
  if (/^\/display(\/|$)/.test(here())) return <CustomerDisplay />
  if (here().startsWith('/loyalty/join/')) return <LoyaltyJoin />
  if (here().startsWith('/loyalty/card/')) return <LoyaltyCard />
  if (!me) return <Login />   // the public site is plain HTML served by nginx (frontend/site)

  if (me.is_platform_staff && !membership?.support) {
    return (
      <Shell biz="retail" plat title={t('app.name')} sub={t('platform.sub')} groups={[[t('platform.group'), [
        { path: '/platform/home', label: t('pc.home'), icon: 'home', show: true },
        { path: '/platform/tenants', label: t('platform.tenants'), icon: 'store', show: true },
        { path: '/platform/billing', label: t('pc.billing'), icon: 'receipt', show: true },
        { path: '/platform/payments', label: t('nav.onlinePay'), icon: 'link', show: true },
        { path: '/platform/support', label: t('pc.support'), icon: 'support', show: true },
        { path: '/platform/books', label: t('pbk.title'), icon: 'book', show: true },
        { path: '/platform/leads', label: t('pc.leads'), icon: 'user-plus', show: true },
        { path: '/platform/plans', label: t('platform.plans'), icon: 'layers', show: true },
        { path: '/platform/features', label: t('feat.platformTitle'), icon: 'grid', show: true },
        { path: '/platform/settings', label: t('pc.settings'), icon: 'settings', show: true },
      ]]]}>
        <Routes>
          <Route path="/platform/home" element={<PlatformHome />} />
          <Route path="/platform/tenants" element={<PlatformTenants />} />
          <Route path="/platform/billing" element={<PlatformBilling />} />
          <Route path="/platform/payments" element={<PlatformPayments />} />
          <Route path="/platform/support" element={<PlatformSupport />} />
          <Route path="/platform/books" element={<PlatformBooks />} />
          <Route path="/platform/leads" element={<PlatformLeads />} />
          <Route path="/platform/plans" element={<PlatformPlans />} />
          <Route path="/platform/features" element={<PlatformFeatures />} />
          <Route path="/platform/settings" element={<PlatformSettingsPage />} />
          <Route path="*" element={<Navigate to="/platform/home" replace />} />
        </Routes>
      </Shell>
    )
  }

  if (me.is_platform_accountant && !membership?.support) {
    return <Shell biz="retail" plat title={t('app.name')} sub={t('pbk.title')} groups={[[t('platform.group'), [{ path: '/platform/books', label: t('pbk.title'), icon: 'book', show: true }]]]}>
      <Routes><Route path="/platform/books" element={<PlatformBooks />} /><Route path="*" element={<Navigate to="/platform/books" replace />} /></Routes></Shell>
  }

  if (!membership) return <TenantPicker />
  return <BranchProvider mainFirst={membership.tenant_business_type === 'retail'} canCompany={!!membership.all_branches && can('pos.invoices.view')}><OfflineProvider><HardwareHost /><HelpProvider><TenantApp /></HelpProvider></OfflineProvider></BranchProvider>
}

function TenantApp() {
  const { t, i18n } = useTranslation()
  const { membership: m, can } = useAuth()
  const membership = m!
  const { company, branch } = useBranch()
  const { has } = useFeatures(company ? undefined : branch?.id)
  useRegister()      // before the screens below ask anything
  const loc = useLocation()
  const canCo = !!membership.all_branches && can('pos.invoices.view')
  const shop = membership.tenant_business_type === 'retail'      // shops have modules; salons keep the menu they know
  const today = new Date(Date.now() - 4 * 3600e3).toLocaleDateString('en-CA', { timeZone: 'Asia/Kuwait' })
  const appts = useQuery({ enabled: !company && !!branch && can('booking.view') && has('appointments'), queryKey: ['appointments', branch?.id, today], refetchInterval: 30000,
    queryFn: () => api<Appointment[]>(`/booking/appointments?branch_id=${branch!.id}&date=${today}`) })
  const waiting = (appts.data ?? []).filter((a) => a.status === 'booked' || a.status === 'arrived' || a.status === 'in_service').length
  // the bank, the KNET clearing account and manual entries belong to the whole company: the server refuses them to a member of some branches
  const wholeCompany = !!membership.all_branches
  const canCash = can('cash.session.open') || can('cash.variance.approve') || can('accounting.journal.post')
  const acc = (all: boolean): NavItem[] => [
    { path: '/accounting/statements', label: t('nav.statements'), icon: 'chart', show: can('accounting.view') && all },
    { path: '/accounting/expenses', label: t('nav.expenses'), icon: 'wallet', show: can('accounting.view') },
    { path: '/treasury', label: t('nav.treasury'), icon: 'wallet', show: canCash || can('accounting.view') },
    { path: '/accounting/assets', label: t('nav.assets'), icon: 'box', show: can('accounting.view') },
    { path: '/accounting/settlements', label: t('nav.settlements'), icon: 'bank', show: can('accounting.view') && wholeCompany },
    { path: '/accounting/journal', label: t('nav.journal'), icon: 'book', show: can('accounting.journal.post') && wholeCompany },
    { path: '/accounting/payables', label: t('nav.payables'), icon: 'truck', show: can('accounting.journal.post') && can('report.view.cost_profit') },
    { path: '/accounting/trial-balance', label: t('nav.trialBalance'), icon: 'chart', show: can('accounting.view') },
    { path: '/accounting/periods', label: t('nav.periods'), icon: 'calendar', show: can('accounting.view') },
    { path: '/accounting/retail', label: t('acr.title'), icon: 'layers', show: has('retail_accounting') && can('accounting.view') },
    { path: '/accounting/policies', label: t('pol.title'), icon: 'shield', show: has('accounting_policies') && can('accounting.view') && wholeCompany },
    { path: '/accounting/tax', label: t('tax.title'), icon: 'percent', show: has('tax') && can('accounting.view') && wholeCompany },
    { path: '/accounting/xbrl', label: t('nav.xbrl'), icon: 'file', show: can('accounting.view') && all },
  ]
  const system: NavItem[] = [
    { path: '/settings', label: t('nav.settingsSub'), icon: 'settings', show: can('org.manage') || can('data.export') },
    { path: '/subscription', label: t('nav.subscription'), icon: 'award', show: can('org.manage') },
    { path: '/features', label: t('feat.title'), icon: 'grid', show: can('org.manage') },
    { path: '/whatsapp', label: t('nav.whatsapp'), icon: 'whatsapp', show: can('org.manage') },
    { path: '/online-payments', label: t('nav.onlinePay'), icon: 'link', show: has('online_payments') && (can('org.manage') || can('pos.invoices.view')) },
    { path: '/support', label: t('nav.support'), icon: 'support', show: can('org.manage') && !membership.support },
  ]
  // the till has a section of its own: what holds in each branch, and its devices
  const tillPages: NavItem[] = [
    { path: '/till-settings', label: t('tset.title'), icon: 'cart', show: can('org.manage') },
    { path: '/devices', label: t('hw.title'), icon: 'printer', show: (!company || shop) && (has('hardware') || has('customer_display')) && can('pos.sell') },
  ]
  // Same menus as the reference (js/core/auth-nav.js CPAGES / PAGES), plus the accounting screens it doesn't have.
  const companyMenu: [string, NavItem[]][] = [
    [t('nav.g.company'), [
      { path: '/company', label: t('nav.overview'), icon: 'chart', show: true },
      { path: '/org', label: t('nav.branchesNav'), icon: 'store', show: true },
      { path: '/reports', label: t('nav.branchReports'), icon: 'trend', show: true },
      { path: '/reports/retail', label: t('rrep.title'), icon: 'chart', show: has('retail_reports') && REPORT_PERMS.some(can) },
      { path: '/insights', label: t('ins.title'), icon: 'trend', show: has('insights') && REPORT_PERMS.some(can) },
    ]],
    [t('nav.g.central'), [
      { path: '/services', label: t('nav.services'), icon: 'sparkle', show: has('service_sales') && can('catalog.view') },
      { path: '/marketing', label: t('nav.offers'), icon: 'tag', show: can('catalog.view') },
      { path: '/promotions', label: t('promo.title'), icon: 'tag', show: has('promotions') && can('catalog.view') },
      { path: '/social', label: t('soc.title'), icon: 'sparkle', show: has('social_marketing') && can('marketing.manage') },
      { path: '/gift-cards', label: t('gift.title'), icon: 'gift', show: has('gift_cards') && can('pos.giftcards.manage') },
      { path: '/loyalty', label: t('nav.loyalty'), icon: 'award', show: can('customers.view') },
      { path: '/loyalty/programs', label: t('loy2.title'), icon: 'gift', show: can('loyalty.view') },
      { path: '/feedback', label: t('nav.feedback'), icon: 'star', show: can('customers.view') },
      { path: '/customers', label: t('nav.customers'), icon: 'users', show: can('customers.view') },
      { path: '/staff', label: t('nav.staff'), icon: 'user', show: can('staff.view') },
      { path: '/commissions', label: t('nav.commissions'), icon: 'percent', show: can('commission.view.all') },
      { path: '/users', label: t('nav.users'), icon: 'user-plus', show: can('org.manage') },
    ]],
    [t('mod.till'), tillPages],
    [t('nav.accounting'), acc(true)],
    [t('nav.g.system'), system],
  ]
  const branchMenu: [string, NavItem[]][] = [
    [t('nav.g.main'), [
      { path: '/home', label: t('nav.home'), icon: 'home', show: true },
      { path: '/pos', label: t('nav.pos'), icon: 'cart', show: can('pos.sell') },
      { path: '/bookings', label: t('nav.bookingsShort'), icon: 'calendar', show: can('booking.view') && has('appointments'), badge: waiting },
      { path: '/invoices', label: t('nav.invoices'), icon: 'receipt', show: can('pos.invoices.view') },
      { path: '/quotations', label: t('till.quotations'), icon: 'file', show: has('quotations') && can('pos.sell') },
      { path: '/installments', label: t('nav.installments'), icon: 'calendar', show: can('pos.invoices.view') },
      { path: '/offline-receipts', label: t('nav.offline'), icon: 'refresh', show: can('pos.invoices.view') },
    ]],
    [t('nav.g.customers'), [
      { path: '/customers', label: t('nav.customers'), icon: 'users', show: can('customers.view') },
      { path: '/promotions', label: t('promo.title'), icon: 'tag', show: has('promotions') && can('catalog.view') },
      { path: '/social', label: t('soc.title'), icon: 'sparkle', show: has('social_marketing') && can('marketing.manage') },
      { path: '/gift-cards', label: t('gift.title'), icon: 'gift', show: has('gift_cards') && can('pos.giftcards.manage') },
      { path: '/loyalty', label: t('nav.loyalty'), icon: 'award', show: can('customers.view') },
      { path: '/loyalty/programs', label: t('loy2.title'), icon: 'gift', show: can('loyalty.view') },
      { path: '/feedback', label: t('nav.feedback'), icon: 'star', show: can('customers.view') },
      { path: '/marketing', label: t('nav.marketing'), icon: 'tag', show: can('catalog.view') && !canCo },
    ]],
    [t('nav.g.services'), [
      { path: '/services', label: t('nav.services'), icon: 'sparkle', show: has('service_sales') && can('catalog.view') && !canCo },
      { path: '/products', label: t('ret.title'), icon: 'tag', show: has('product_catalogue') && can('inventory.view') },
      { path: '/labels', label: t('lab.title'), icon: 'scan', show: has('barcode') && can('inventory.view') },
      { path: '/inventory', label: t('nav.inventory'), icon: 'box', show: can('inventory.view') },
      { path: '/stock', label: t('stk.title'), icon: 'layers', show: STOCK_FEATURES.some(has) && can('inventory.view') },
      { path: '/purchasing', label: t('pur.title'), icon: 'truck', show: (has('purchase_orders') || has('landed_cost')) && ['inventory.order', 'inventory.order.approve', 'inventory.purchase', 'inventory.bill.approve', 'report.view.cost_profit'].some((p) => can(p)) },
      { path: '/supplier-accounts', label: t('sacc.title'), icon: 'wallet', show: has('product_catalogue') && ACCOUNT_PERMS.some(can) },
      { path: '/buying-settings', label: t('bset.title'), icon: 'settings', show: has('product_catalogue') && can('inventory.view') },
      { path: '/imports', label: t('impc.title'), icon: 'file', show: has('import_center') && can('inventory.adjust') },
    ]],
    [t('nav.g.accounts'), [
      { path: '/staff', label: t('nav.staff'), icon: 'user', show: can('staff.view') },
      { path: '/accounting/expenses', label: t('nav.expenses'), icon: 'wallet', show: can('accounting.view') },
      { path: '/cash', label: t('nav.cashShort'), icon: 'bank', show: canCash },
      { path: '/treasury', label: t('nav.treasury'), icon: 'wallet', show: canCash || can('accounting.view') },
      { path: '/reports', label: t('nav.reports'), icon: 'chart', show: can('pos.invoices.view') },
      { path: '/reports/retail', label: t('rrep.title'), icon: 'chart', show: has('retail_reports') && REPORT_PERMS.some(can) },
      { path: '/insights', label: t('ins.title'), icon: 'trend', show: has('insights') && REPORT_PERMS.some(can) },
      { path: '/commissions', label: t('nav.commissions'), icon: 'percent', show: can('commission.view.all') && !canCo },
    ]],
    [t('mod.till'), tillPages],
    // the owner inside a branch: the other settings are in the company's menu
    ...(canCo ? [] : [
      [t('nav.accounting'), acc(false).filter((x) => x.path !== '/accounting/expenses' && x.path !== '/treasury')],
      [t('nav.g.system'), [{ path: '/org', label: t('nav.org'), icon: 'store', show: true },
        { path: '/users', label: t('nav.users'), icon: 'user-plus', show: can('org.manage') }, ...system]],
    ] as [string, NavItem[]][]),
  ]
  const groups = company ? companyMenu : branchMenu
  const { modules, till } = gather(groups, !shop || !canCo ? [] : company ? branchMenu : companyMenu, company)
  const home = company ? '/company' : '/home'
  // a page typed into the address bar that this person may not open: back to their home page
  const here = groups.flatMap(([, items]) => items).filter((x) => x.path === loc.pathname)
  const needs: Record<string, string> = { '/pos': 'pos.sell', '/bookings': 'booking.view', '/inventory': 'inventory.view' }
  const listed = shop && closest(modules, loc.pathname).page?.path === loc.pathname      // may be on the other menu
  const blocked = (!listed && here.length > 0 && here.every((x) => !x.show)) || (loc.pathname in needs && !can(needs[loc.pathname])) || (loc.pathname === '/cash' && !canCash) || (loc.pathname === '/bookings' && !has('appointments'))
  const sub = company || !branch ? t('nav.allBranchesSub') : t('nav.branchSub', { name: bName(branch, i18n.language) })
  const out = blocked ? <Navigate to={home} replace /> : null
  const pages = (at?: Loc) => <CrashGuard at={(at ?? loc).pathname}><Routes location={at}>
    <Route path="/pos" element={<TillRoute />} />
    <Route path="/quotations" element={<Quotations />} />
    <Route path="/offline-receipts" element={<OfflineReceipts />} />
    <Route path="/bookings" element={<Bookings />} />
    <Route path="/invoices" element={<Invoices />} />
    <Route path="/installments" element={<Installments />} />
    <Route path="/cash" element={<Cash />} />
    <Route path="/treasury" element={<Treasury />} />
    <Route path="/org" element={<Org />} />
    <Route path="/services" element={<Services />} />
    <Route path="/staff" element={<Staff />} />
    <Route path="/customers" element={<Customers />} />
    <Route path="/inventory" element={<Inventory />} />
    <Route path="/products" element={<Products />} />
    <Route path="/products/:id" element={<ProductView />} />
    <Route path="/devices" element={<Devices />} />
    <Route path="/till-settings" element={can('org.manage') ? <TillSettings /> : <Navigate to="/" replace />} />
    <Route path="/labels" element={<Labels />} />
    <Route path="/stock" element={<Stock />} />
    <Route path="/purchasing" element={<Purchasing />} />
    <Route path="/buying-settings" element={<BuyingSettings />} />
    <Route path="/supplier-accounts" element={<SupplierAccounts />} />
    <Route path="/imports" element={<Imports />} />
    <Route path="/marketing" element={<Marketing />} />
    {has('social_marketing') && <Route path="/social" element={<Social />} />}
    <Route path="/promotions" element={<Promotions />} />
    <Route path="/gift-cards" element={<GiftCards />} />
    <Route path="/loyalty" element={<Loyalty />} />
    <Route path="/loyalty/programs" element={<LoyaltyPrograms />} />
    <Route path="/feedback" element={<Feedback />} />
    {has('online_payments') && <Route path="/online-payments" element={<OnlinePayments />} />}
    <Route path="/commissions" element={<Commissions />} />
    <Route path="/users" element={<Users />} />
    <Route path="/support" element={<Support />} />
    <Route path="/home" element={<Home />} />
    <Route path="/company" element={<CompanyHome />} />
    <Route path="/reports" element={<Reports />} />
    <Route path="/reports/retail" element={<RetailReports />} />
    <Route path="/insights" element={<Insights />} />
    <Route path="/settings" element={<Settings />} />
    <Route path="/features" element={<OwnerFeatures />} />
    <Route path="/whatsapp" element={<WhatsApp />} />
    <Route path="/subscription" element={<Subscription />} />
    <Route path="/accounting/journal" element={<JournalEntry />} />
    <Route path="/accounting/payables" element={<Payables />} />
    <Route path="/accounting/trial-balance" element={<TrialBalance />} />
    <Route path="/accounting/retail" element={<RetailBooks />} />
    <Route path="/accounting/policies" element={<Policies />} />
    <Route path="/accounting/tax" element={<Tax />} />
    <Route path="/accounting/xbrl" element={<XbrlReport />} />
    <Route path="/accounting/statements" element={<Statements />} />
    <Route path="/accounting/expenses" element={<Expenses />} />
    <Route path="/accounting/assets" element={<Assets />} />
    <Route path="/accounting/settlements" element={<Settlements />} />
    <Route path="/accounting/periods" element={<Periods />} />
    <Route path="*" element={<Navigate to={shop && membership.role === 'cashier' && can('pos.sell') ? '/pos' : home} replace />} />
  </Routes></CrashGuard>
  return (
    <Frame biz={membership.tenant_business_type} title={membership.tenant_name} sub={sub} groups={groups} modules={shop ? { modules, till, home, blocked: out, pages } : undefined}>
      {out ?? pages()}
    </Frame>
  )
}
