import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { RECEIPT_FIELDS, fillReceipt, type ReceiptValues } from '../receiptText'
import { useTranslation } from 'react-i18next'
import { api, getTenant, type Me } from '../api/client'
import { useAuth } from '../auth'
import { ErrorText } from '../components/ErrorText'
import { useSave } from '../components/hooks'
import { useNavigate } from 'react-router-dom'
import { ImportCard } from '../components/ImportCard'
import { Head, Icon, useToast } from '../components/ui'
import { usePayMethods, type PayMethod } from '../payMethods'

type Tab = 'gen' | 'rcpt' | 'tax' | 'ntf' | 'sub' | 'data'

export type SalonSettings = { training?: boolean; receipt_header_ar: string; receipt_header_en?: string; receipt_footer_ar: string; show_customer_on_receipt?: boolean; show_payments_on_receipt?: boolean; receipt_footer_en: string; commercial_registration: string; show_staff_on_receipt: boolean; staff_assignment: 'line' | 'invoice'; knet_reference?: boolean; cash_rounding?: boolean; phone_country_code?: string; cash_limit?: string; transfer_limit?: string | null } & Partial<Record<TillSwitch, boolean>>
/** The switches of the till settings screen. All off until the owner turns them on. */
export type TillSwitch = 'till_keep_cart' | 'till_quick_cash' | 'till_one_press' | 'till_auto_print' | 'till_together' | 'till_card' | 'till_card_pin' | 'till_card_void' | 'till_card_close' | 'till_blind_count'
/** With a branch: the till switches as they are there. A till always asks for its own branch. */
export const useSalonSettings = (branchId?: number) => useQuery({ queryKey: ['salon-settings', getTenant(), ...(branchId ? [branchId] : [])], queryFn: () => api<SalonSettings>(`/salon-settings${branchId ? `?branch_id=${branchId}` : ''}`), staleTime: 300000 })

/** Whether the salon is still practising. The settings are re-read while it is, so every screen notices going live. */
export function useTraining(): boolean {
  const { membership } = useAuth()
  const q = useQuery({ queryKey: ['salon-settings', getTenant()], queryFn: () => api<SalonSettings>('/salon-settings'), staleTime: 60000,
    enabled: !!membership?.training, refetchInterval: 60000 })
  return !!membership?.training && q.data?.training !== false
}

/** Salon settings (reference v-set) in the reference's tabs. Settings that live on their own screens (branches and hours,
 * WhatsApp, subscription) are linked from their tab instead of duplicated. Kuwait has no VAT today, so no tax is calculated. */
export default function Settings() {
  const { t } = useTranslation()
  const { can } = useAuth()
  const toast = useToast()
  const q = useSalonSettings()
  const [f, setF] = useState<SalonSettings | null>(null)
  const [seen, setSeen] = useState<typeof q.data>()
  if (q.data && q.data !== seen) { setSeen(q.data); setF(q.data) }      // not again when the page is only looked at again: it would undo what was typed
  const s = useSave<SalonSettings>([['salon-settings']], () => toast(t('common.saved')))
  const today = new Date().toLocaleDateString('en-CA', { timeZone: 'Asia/Kuwait' })
  const download = async (kind: 'customers' | 'invoices') => {
    const res = await fetch(`/api/v1/export/${kind}${kind === 'invoices' ? `?from=${today.slice(0, 4)}-01-01&to=${today}` : ''}`, { credentials: 'include', headers: { 'X-Tenant': String(getTenant()) } })
    if (!res.ok) { toast(t('errors.unknown')); return }
    const a = document.createElement('a'); a.href = URL.createObjectURL(await res.blob()); a.download = `qassa-${kind}.csv`; a.click()
  }
  const manage = can('org.manage')
  const nav = useNavigate()
  const [tab, setTab] = useState<Tab>('gen')
  const go = (title: string, help: string, to: string, icon: string) => <div className="card"><h2>{title}</h2><div className="small muted" style={{ margin: '6px 0 12px' }}>{help}</div>
    <button className="btn" onClick={() => nav(to)}><Icon name={icon} />{t('set.open')}</button></div>
  const save = <>{<ErrorText error={s.error} />}{manage && <button className="btn primary" disabled={s.busy} onClick={() => s.save({ path: '/salon-settings', method: 'PATCH', body: f })}>{t('common.save')}</button>}</>
  return (
    <>
      <Head title={t('nav.settings')} sub={t('set.sub')} />
      <div className="tabs">{(['gen', 'rcpt', 'tax', 'ntf', 'sub', 'data'] as Tab[]).map((x) => <button key={x} className={tab === x ? 'on' : ''} onClick={() => setTab(x)}>{t(`set.tab.${x}`)}</button>)}</div>
      {tab === 'gen' && <><GoLive /><TwoStep /><ChangePassword /></>}
      {tab === 'gen' && f && <div className="card" style={{ maxWidth: 620, marginBottom: 14 }}>
        <h2>{t('set.staffMode')}</h2>
        <div className="small muted" style={{ margin: '6px 0 10px' }}>{t('set.staffModeHelp')}</div>
        {(['line', 'invoice'] as const).map((m) => <label className="chk" key={m}><span>{t(`set.staffMode_${m}`)}</span>
          <input type="radio" name="staffmode" disabled={!manage} checked={f.staff_assignment === m} onChange={() => setF({ ...f, staff_assignment: m })} /></label>)}
        <label className="field" style={{ maxWidth: 320 }}>{t('set.moveLimit')}<input className="input" dir="ltr" inputMode="decimal" disabled={!manage} value={f.transfer_limit ?? ''} onChange={(e) => setF({ ...f, transfer_limit: e.target.value.trim() || null })} /><small className="muted">{t('set.moveLimitHelp')}</small></label>
        <label className="chk"><span>{t('set.rounding')}<small>{t('set.roundingHelp')}</small></span><input type="checkbox" className="sw" disabled={!manage} checked={f.cash_rounding === true} onChange={(e) => setF({ ...f, cash_rounding: e.target.checked })} /></label>
        {save}
      </div>}
      {tab === 'gen' && <div className="grid g2">
        {go(t('set.branches'), t('set.branchesHelp'), '/org', 'store')}
        {go(t('nav.staff'), t('set.staffHelp'), '/staff', 'users')}
      </div>}
      {tab === 'rcpt' && f && <div className="card" style={{ maxWidth: 980 }}>
        <h2>{t('set.receipt')}</h2>
        <ReceiptDesigner f={f} setF={setF} manage={manage} />
        <label className="chk"><span>{t('set.showStaff')}</span><input type="checkbox" className="sw" disabled={!manage} checked={f.show_staff_on_receipt} onChange={(e) => setF({ ...f, show_staff_on_receipt: e.target.checked })} /></label>
        <label className="field" style={{ maxWidth: 260 }}>{t('set.countryCode')}<input className="input" dir="ltr" inputMode="numeric" disabled={!manage} value={'+' + (f.phone_country_code ?? '965')} onChange={(e) => setF({ ...f, phone_country_code: e.target.value.replace(/\D/g, '').slice(0, 4) })} /><small className="muted">{t('set.countryCodeHelp')}</small></label>
        <label className="chk"><span>{t('set.knetRef')}<small>{t('set.knetRefHelp')}</small></span><input type="checkbox" className="sw" disabled={!manage} checked={f.knet_reference !== false} onChange={(e) => setF({ ...f, knet_reference: e.target.checked })} /></label>
        {save}
      </div>}
      {tab === 'tax' && f && <div className="card" style={{ maxWidth: 620 }}>
        <h2>{t('set.tax')}</h2>
        <div className="notice"><Icon name="info" />{t('set.noVat')}</div>
        <label className="field">{t('set.cr')}<input className="input" dir="ltr" disabled={!manage} value={f.commercial_registration} onChange={(e) => setF({ ...f, commercial_registration: e.target.value })} /></label>
        <div className="small muted" style={{ margin: '8px 0' }}>{t('set.payMethods')}</div>
        {save}
      </div>}
      {tab === 'tax' && <PaymentMethods manage={manage} />}
      {tab === 'ntf' && <div className="grid g2">{go(t('nav.whatsapp'), t('set.ntfHelp'), '/whatsapp', 'whatsapp')}</div>}
      {tab === 'sub' && <div className="grid g2">{go(t('nav.subscription'), t('set.subHelp'), '/subscription', 'receipt')}</div>}
      {tab === 'data' && (can('customers.manage') || can('catalog.manage')) && <div className="grid g2" style={{ marginBottom: 14 }}>
        {can('customers.manage') && <ImportCard kind="customers" />}
        {can('catalog.manage') && can('catalog.price.change') && <ImportCard kind="services" />}
      </div>}
      {tab === 'data' && <div className="card" style={{ maxWidth: 620 }}>
        <h2>{t('set.data')}</h2>
        <div className="small muted">{t('set.dataHelp')}</div>
        {can('data.export') ? <div className="row">
          <button className="btn" onClick={() => download('customers')}><Icon name="download" />{t('set.exportCustomers')}</button>
          <button className="btn" onClick={() => download('invoices')}><Icon name="download" />{t('set.exportInvoices')}</button>
        </div> : <div className="notice">{t('set.noExport')}</div>}
      </div>}
    </>
  )
}

/** The printed receipt: top and bottom text in Arabic and English with {fields}, what to show, and a paper preview. */
function ReceiptDesigner({ f, setF, manage }: { f: SalonSettings; setF: (x: SalonSettings) => void; manage: boolean }) {
  const { t } = useTranslation()
  const { membership } = useAuth()
  const [lang, setLang] = useState<'ar' | 'en'>('ar')
  const hk = lang === 'ar' ? 'receipt_header_ar' : 'receipt_header_en'
  const fk = lang === 'ar' ? 'receipt_footer_ar' : 'receipt_footer_en'
  const [focus, setFocus] = useState<'h' | 'f'>('h')
  const ar = lang === 'ar'
  const v: ReceiptValues = { salon: membership?.tenant_name ?? 'Salon', branch: ar ? 'حولي' : 'Hawally', customer: ar ? 'نورة' : 'Noura', number: 'INV-2026-000123',
    date: '2026-12-15 18:30', total: '17.500', cr: f.commercial_registration || '123456' }
  const add = (x: string) => { const k = focus === 'h' ? hk : fk; setF({ ...f, [k]: `${(f[k] as string) ?? ''}{${x}}` }) }
  const lines = (s: string) => s.split('\n').filter(Boolean).map((x, i) => <div key={i} className="rc cap">{x}</div>)
  const kd = (x: string) => `${x} ${ar ? 'د.ك' : 'KD'}`
  return <>
    <div className="row" style={{ alignItems: 'center', gap: 8 }}>
      <div className="small muted" style={{ flex: 1 }}>{t('set.rcptHelp')}</div>
      <div className="seg"><button className={ar ? 'on' : ''} onClick={() => setLang('ar')}>العربية</button><button className={!ar ? 'on' : ''} onClick={() => setLang('en')}>English</button></div>
    </div>
    <div className="row" style={{ gap: 6, flexWrap: 'wrap', margin: '8px 0' }}>
      {RECEIPT_FIELDS.map((x) => <button key={x} className="btn sm" disabled={!manage} onClick={() => add(x)}>{`{${x}}`} · {t(`set.rf.${x}`)}</button>)}
    </div>
    <div className="grid g2">
      <div>
        <label className="field">{t('set.rcptTop')}<textarea className="input" rows={4} dir={ar ? 'rtl' : 'ltr'} disabled={!manage} value={(f[hk] as string) ?? ''} onFocus={() => setFocus('h')}
          onChange={(e) => setF({ ...f, [hk]: e.target.value })} placeholder={ar ? 'مثال: أهلًا بكم في {salon}' : 'e.g. Welcome to {salon}'} /></label>
        <label className="field">{t('set.rcptBottom')}<textarea className="input" rows={4} dir={ar ? 'rtl' : 'ltr'} disabled={!manage} value={(f[fk] as string) ?? ''} onFocus={() => setFocus('f')}
          onChange={(e) => setF({ ...f, [fk]: e.target.value })} placeholder={t('inv.thanks')} /></label>
        <label className="field">{t('set.cr')}<input className="input" dir="ltr" disabled={!manage} value={f.commercial_registration} onChange={(e) => setF({ ...f, commercial_registration: e.target.value })} /></label>
        <label className="chk"><span>{t('set.showCustomer')}</span><input type="checkbox" className="sw" disabled={!manage} checked={f.show_customer_on_receipt !== false} onChange={(e) => setF({ ...f, show_customer_on_receipt: e.target.checked })} /></label>
        <label className="chk"><span>{t('set.showPayments')}</span><input type="checkbox" className="sw" disabled={!manage} checked={f.show_payments_on_receipt !== false} onChange={(e) => setF({ ...f, show_payments_on_receipt: e.target.checked })} /></label>
      </div>
      <div className="field">{t('wa.tpl.preview')}
        <div id="receipt" dir={ar ? 'rtl' : 'ltr'} style={{ background: '#fff', border: '1px dashed var(--line-strong)', borderRadius: 8, padding: 14, maxWidth: 320, fontSize: 13 }}>
          <div className="rc"><b>{v.salon}</b><div>{v.branch}</div></div>
          {lines(fillReceipt(f[hk] as string, v))}
          <div className="rc cap">{v.number} · {v.date}</div>
          <hr />
          <div className="r"><span>{ar ? 'قص شعر' : 'Haircut'}{f.show_staff_on_receipt && <span className="cap muted"> · {ar ? 'سارة' : 'Sara'}</span>}</span><span className="money">{kd('7.500')}</span></div>
          <div className="r"><span>{ar ? 'صبغة' : 'Colour'}{f.show_staff_on_receipt && <span className="cap muted"> · {ar ? 'ريم' : 'Reem'}</span>}</span><span className="money">{kd('10.000')}</span></div>
          <hr />
          <div className="r"><b>{t('pos.total')}</b><b className="money">{kd('17.500')}</b></div>
          {f.show_payments_on_receipt !== false && <div className="r"><span>{ar ? 'كي-نت' : 'KNET'}</span><span className="money">{kd('17.500')}</span></div>}
          <hr />
          {f.show_customer_on_receipt !== false && <div className="rc cap">{v.customer} · <bdi>+96599887766</bdi></div>}
          {f.commercial_registration && <div className="rc cap">{t('set.crShort')} <bdi>{f.commercial_registration}</bdi></div>}
          {lines(fillReceipt(f[fk] as string, v) || t('inv.thanks'))}
        </div>
      </div>
    </div>
  </>
}

/** Change your own password: current one, then the new one twice. */
/** The salon's own payment methods: added here, they appear as buttons at every till (dashboard and tablet). */
function PaymentMethods({ manage }: { manage: boolean }) {
  const { t } = useTranslation()
  const toast = useToast()
  const list = usePayMethods()
  const [f, setF] = useState<Partial<PayMethod> | null>(null)
  const s = useSave<PayMethod>([['payment-methods']], () => { setF(null); toast(t('common.saved')) })
  return <div className="card" style={{ maxWidth: 620, marginTop: 14 }}>
    <div className="row sb"><h2 style={{ margin: 0 }}>{t('set.pm.title')}</h2>
      {manage && !f && <button className="btn primary sm" onClick={() => { s.reset(); setF({ name_ar: '', name_en: '', needs_reference: false }) }}><Icon name="plus" />{t('set.pm.add')}</button>}</div>
    <div className="small muted" style={{ margin: '6px 0 10px' }}>{t('set.pm.help')}</div>
    <div className="list">
      <div className="li"><Icon name="wallet" /><div className="grow">{t('pos.m.cash')} · {t('pos.m.knet')} · {t('pos.m.transfer')}</div><span className="pill mute">{t('set.pm.builtIn')}</span></div>
      {list.data?.map((m) => <div className="li" key={m.id}><Icon name="wallet" />
        <div className="grow"><b>{m.name_ar}</b>{m.name_en && <span className="muted"> · {m.name_en}</span>}{m.needs_reference && <div className="cap muted">{t('set.pm.asksRef')}</div>}</div>
        {m.is_active ? <span className="pill good">{t('common.active')}</span> : <span className="pill mute">{t('common.inactive')}</span>}
        {manage && <button className="btn sm" onClick={() => { s.reset(); setF(m) }}>{t('common.edit')}</button>}</div>)}
    </div>
    {f && <div className="card" style={{ padding: 12, marginTop: 10 }}>
      <div className="two">
        <label className="field">{t('common.nameAr')}<input className="input" autoFocus value={f.name_ar ?? ''} placeholder={t('set.pm.example')} onChange={(e) => setF({ ...f, name_ar: e.target.value })} /></label>
        <label className="field">{t('common.nameEn')}<input className="input" dir="ltr" value={f.name_en ?? ''} placeholder="Tabby" onChange={(e) => setF({ ...f, name_en: e.target.value })} /></label>
      </div>
      <label className="chk"><span>{t('set.pm.needsRef')}<div className="cap muted">{t('set.pm.needsRefHelp')}</div></span>
        <input type="checkbox" className="sw" checked={!!f.needs_reference} onChange={(e) => setF({ ...f, needs_reference: e.target.checked })} /></label>
      {f.id && <label className="chk">{t('common.active')}<input type="checkbox" className="sw" checked={f.is_active !== false} onChange={(e) => setF({ ...f, is_active: e.target.checked })} /></label>}
      <ErrorText error={s.error} />
      <div className="row"><button className="btn primary" disabled={!f.name_ar?.trim() || s.busy}
        onClick={() => s.save({ path: f.id ? `/pos/payment-methods/${f.id}` : '/pos/payment-methods', method: f.id ? 'PATCH' : 'POST',
          body: { name_ar: f.name_ar, name_en: f.name_en, needs_reference: !!f.needs_reference, is_active: f.is_active !== false } })}>{t('common.save')}</button>
        <button className="btn" onClick={() => setF(null)}>{t('common.cancel')}</button></div>
    </div>}
    <div className="cap muted" style={{ marginTop: 10 }}>{t('set.pm.acct')}</div>
  </div>
}

function ChangePassword() {
  const { t } = useTranslation()
  const toast = useToast()
  const [f, setF] = useState({ current: '', new: '', again: '' })
  const s = useSave<null>([], () => { setF({ current: '', new: '', again: '' }); toast(t('set.pwChanged')) })
  const mismatch = f.again !== '' && f.new !== f.again
  return <div className="card" style={{ marginBottom: 14, maxWidth: 620 }}>
    <h2>{t('set.pwTitle')}</h2>
    <label className="field">{t('set.pwCurrent')}<input className="input" type="password" autoComplete="current-password" value={f.current} onChange={(e) => setF({ ...f, current: e.target.value })} /></label>
    <label className="field">{t('set.pwNew')}<input className="input" type="password" autoComplete="new-password" value={f.new} onChange={(e) => setF({ ...f, new: e.target.value })} /></label>
    <label className="field">{t('set.pwAgain')}<input className="input" type="password" autoComplete="new-password" value={f.again} onChange={(e) => setF({ ...f, again: e.target.value })} /></label>
    {mismatch && <div className="cap" style={{ color: 'var(--danger)' }}>{t('errors.password_mismatch')}</div>}
    <button className="btn primary" disabled={!f.current || !f.new || f.new !== f.again || s.busy}
      onClick={() => s.save({ path: '/auth/password/change', body: { current: f.current, new: f.new } })}>{t('common.save')}</button>
    <ErrorText error={s.error} />
  </div>
}

/** Training mode: shown until the owner goes live, which erases the practice work and cannot be undone. */
function GoLive() {
  const { t } = useTranslation()
  const { membership, setMe } = useAuth()
  const training = useTraining()
  const toast = useToast()
  const qc = useQueryClient()
  const [open, setOpen] = useState(false)
  const [sure, setSure] = useState(false)
  const [pw, setPw] = useState('')
  const s = useSave<{ training: boolean }>([], async () => {
    toast(t('train.done'))
    await qc.invalidateQueries()   // everything on screen may be erased practice data
    await api<Me>('/auth/me').then(setMe).catch(() => undefined)
  })
  if (!training) return null
  return <div className="card" style={{ marginBottom: 14, maxWidth: 620 }}>
    <h2>{t('train.title')}</h2>
    <div className="small muted" style={{ margin: '6px 0 12px' }}>{t('train.help')}</div>
    {membership?.role !== 'owner' ? <div className="notice"><Icon name="info" />{t('train.ownerOnly')}</div>
      : membership.self_opened ? <div className="notice"><Icon name="info" />{t(membership.in_review ? 'trial.liveLater' : 'trial.liveAsk')}</div>
      : !open ? <button className="btn primary" onClick={() => setOpen(true)}>{t('train.start')}</button>
      : <>
        <div className="notice bad"><Icon name="alert" /><span>{t('train.erased')}</span></div>
        <div className="notice" style={{ margin: '8px 0' }}><Icon name="info" /><span>{t('train.kept')}</span></div>
        <label className="chk"><span>{t('train.sure')}</span><input type="checkbox" checked={sure} onChange={(e) => setSure(e.target.checked)} /></label>
        <label className="field">{t('set.pwCurrent')}<input className="input" type="password" autoComplete="current-password" value={pw} onChange={(e) => setPw(e.target.value)} /></label>
        <ErrorText error={s.error} />
        <div className="row"><button className="btn primary" disabled={!sure || !pw || s.busy} onClick={() => s.save({ path: '/training/go-live', body: { password: pw } })}>{t('train.confirm')}</button>
          <button className="btn ghost" disabled={s.busy} onClick={() => { setOpen(false); setPw(''); setSure(false) }}>{t('common.cancel')}</button></div>
      </>}
  </div>
}

/** Two-step verification is each user's choice (platform staff excepted); changing it asks for the password. */
function TwoStep() {
  const { t } = useTranslation()
  const { me, setMe } = useAuth()
  const toast = useToast()
  const [want, setWant] = useState<boolean | null>(null)
  const [pw, setPw] = useState('')
  const s = useSave<Me>([], (r) => { setMe(r); setWant(null); setPw(''); toast(r.mfa_required ? t('set.mfaOn') : t('set.mfaOff')) })
  if (!me) return null
  return <div className="card" style={{ marginBottom: 14, maxWidth: 620 }}>
    <label className="chk"><span>{t('set.mfa')}<small>{t('set.mfaHelp')}</small></span>
      <input type="checkbox" className="sw" checked={want ?? me.mfa_required} onChange={(e) => setWant(e.target.checked)} /></label>
    {want !== null && want !== me.mfa_required && <div className="row" style={{ gap: 8, alignItems: 'flex-end', flexWrap: 'wrap' }}>
      <label className="field" style={{ flex: 1 }}>{t('set.mfaPassword')}<input className="input" type="password" autoComplete="current-password" value={pw} onChange={(e) => setPw(e.target.value)} /></label>
      <button className="btn primary" disabled={!pw || s.busy} onClick={() => s.save({ path: '/auth/mfa/preference', body: { enabled: want, password: pw } })}>{t('common.save')}</button>
      <button className="btn" onClick={() => { setWant(null); setPw('') }}>{t('common.cancel')}</button>
    </div>}
    {want === false && me.mfa_required && <div className="cap muted">{t('set.mfaRisk')}</div>}
    <ErrorText error={s.error} />
  </div>
}
