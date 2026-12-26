import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, type Domain, type Plan, type TenantRow } from '../api/client'
import { ErrorText } from '../components/ErrorText'
import { useSave } from '../components/hooks'
import { Dialog, Head, Icon, nameOf, Stat, useToast } from '../components/ui'
import { formatKWD } from '../money'
import { SupportAccessDialog } from './PlatformConsole'

type BizT = 'kids' | 'men' | 'women'
const STATUS_PILL: Record<string, string> = { trial: 'info', active: 'good', past_due: 'warn', read_only: 'warn', suspended: 'bad' }
const usePlans = () => useQuery({ queryKey: ['plans'], queryFn: () => api<Plan[]>('/platform/plans') })

type Invite = { channel: string; link?: string; to?: string; email?: string; purpose?: string }

/** Where the owner's set-password link went; when nothing could send it, the link itself to copy and hand over. */
function InviteResult({ r }: { r: Invite }) {
  const { t } = useTranslation()
  const toast = useToast()
  if (r.channel === 'none') return <div className="notice">{t('platform.noOwner')}</div>
  if (r.channel !== 'manual') return <div className="notice"><Icon name="check" />{t(`platform.inviteSent.${r.channel}`, { to: r.to ?? r.email })}</div>
  return <div className="notice" style={{ display: 'block' }}>
    <div className="small">{t('platform.inviteManual', { email: r.email })}</div>
    <div className="row" style={{ gap: 6, marginTop: 6 }}><input className="input" dir="ltr" readOnly value={r.link} onFocus={(e) => e.target.select()} style={{ flex: 1 }} />
      <button type="button" className="btn sm" onClick={() => { navigator.clipboard?.writeText(r.link ?? ''); toast(t('platform.copied')) }}><Icon name="copy" />{t('platform.copy')}</button></div>
    <div className="cap muted" style={{ marginTop: 4 }}>{t('platform.inviteOnce')}</div></div>
}

function OnboardDialog({ onClose }: { onClose: () => void }) {
  const { t, i18n } = useTranslation()
  const toast = useToast()
  const plans = usePlans()
  const [key] = useState(() => crypto.randomUUID())
  const [f, setF] = useState({ tenant_name: '', legal_name_ar: '', legal_name_en: '', commercial_registration: '', owner_name: '', owner_email: '', owner_phone: '', business_type: 'kids' as BizT, plan_code: 'basic', subdomain: '', custom_domain: '' })
  const [branches, setBranches] = useState([{ name_ar: '', name_en: '', code: 'MAIN', business_type: 'kids' as BizT }])
  const [done, setDone] = useState<{ slug: string; owner_invite: Invite } | null>(null)
  const { save, busy, error } = useSave<{ id: number; slug: string; owner_invite: Invite }>([['tenants']], (r) => { toast(t('platform.created', { slug: r.slug })); setDone(r) })
  const plan = plans.data?.find((p) => p.code === f.plan_code)
  const sub = f.subdomain.trim().toLowerCase()
  const check = useQuery({ queryKey: ['subcheck', sub], queryFn: () => api<{ available: boolean; code: string; host: string; base: string; auto_coolify: boolean }>(`/platform/subdomain-check?name=${encodeURIComponent(sub || 'x')}`) })
  const set = (k: keyof typeof f, v: string) => setF({ ...f, [k]: v })
  const setB = (i: number, k: string, v: string) => setBranches(branches.map((b, j) => (j === i ? { ...b, [k]: v } : b)))
  if (done) return <Dialog open title={t('platform.created', { slug: done.slug })} onClose={onClose}><InviteResult r={done.owner_invite} /></Dialog>
  return (
    <Dialog open wide title={t('platform.onboard')} onClose={onClose} busy={busy} submitLabel={t('platform.create')}
      onSubmit={() => save({ path: '/platform/tenants', idempotencyKey: key, body: { ...f, branches } })}>
      <h3>{t('platform.company')}</h3>
      <div className="two">
        <label className="field">{t('platform.tenantName')}<input className="input" value={f.tenant_name} onChange={(e) => set('tenant_name', e.target.value)} required /></label>
        <label className="field">{t('platform.plan')}<select className="input" value={f.plan_code} onChange={(e) => set('plan_code', e.target.value)}>
          {plans.data?.map((p) => <option key={p.code} value={p.code}>{nameOf(p, i18n.language)} — {formatKWD(p.monthly_price, i18n.language as 'ar' | 'en')}</option>)}</select></label>
      </div>
      <div className="two">
        <label className="field">{t('platform.legalAr')}<input className="input" value={f.legal_name_ar} onChange={(e) => set('legal_name_ar', e.target.value)} required /></label>
        <label className="field">{t('platform.legalEn')}<input className="input" dir="ltr" value={f.legal_name_en} onChange={(e) => set('legal_name_en', e.target.value)} /></label>
      </div>
      <div className="two">
        <label className="field">{t('org.cr')}<input className="input" dir="ltr" value={f.commercial_registration} onChange={(e) => set('commercial_registration', e.target.value)} /></label>
        <label className="field">{t('platform.mainType')}<select className="input" value={f.business_type} onChange={(e) => set('business_type', e.target.value)}>
          {(['kids', 'men', 'women'] as const).map((x) => <option key={x} value={x}>{t(`biz.${x}`)}</option>)}</select></label>
      </div>
      <h3>{t('platform.address')}</h3>
      <div className="two">
        <label className="field">{t('platform.subdomain')}
          <div className="row" style={{ gap: 6, alignItems: 'center' }} dir="ltr"><input className="input" style={{ flex: 1 }} placeholder="mykids" value={f.subdomain}
            onChange={(e) => set('subdomain', e.target.value.toLowerCase().replace(/[^a-z0-9-]/g, ''))} /><span className="small muted">.{check.data?.base ?? ''}</span></div>
          <small className={sub && check.data && !check.data.available ? '' : 'muted'} style={sub && check.data && !check.data.available ? { color: 'var(--danger, #c0392b)' } : undefined}>
            {!sub ? t('platform.subdomainAuto') : check.data ? (check.data.available ? t('platform.subdomainFree', { host: check.data.host }) : t(`errors.${check.data.code}`)) : ''}</small></label>
        <label className="field">{t('platform.customDomain')}<input className="input" dir="ltr" placeholder="book.salon.com" disabled={!plan?.custom_domain} value={f.custom_domain} onChange={(e) => set('custom_domain', e.target.value.trim().toLowerCase())} />
          <small className="muted">{plan?.custom_domain ? t('platform.customDomainHelp') : t('platform.customDomainPlan')}</small></label>
      </div>
      {check.data && <div className="notice"><Icon name="info" />{check.data.auto_coolify ? t('platform.coolifyAuto') : t('platform.coolifyManual')}</div>}
      <h3>{t('platform.owner')}</h3>
      <div className="two">
        <label className="field">{t('platform.ownerName')}<input className="input" value={f.owner_name} onChange={(e) => set('owner_name', e.target.value)} required /></label>
        <label className="field">{t('auth.email')}<input className="input" type="email" dir="ltr" value={f.owner_email} onChange={(e) => set('owner_email', e.target.value)} required /></label>
        <label className="field">{t('platform.ownerPhone')}<input className="input" type="tel" dir="ltr" inputMode="tel" placeholder="5xxxxxxx" value={f.owner_phone} onChange={(e) => set('owner_phone', e.target.value)} /></label>
      </div>
      <div className="row sb"><h3>{t('org.branches')}</h3>
        <button type="button" className="btn sm" disabled={!!plan && branches.length >= plan.max_branches}
          onClick={() => setBranches([...branches, { name_ar: '', name_en: '', code: `B${branches.length + 1}`, business_type: f.business_type }])}><Icon name="plus" />{t('org.addBranch')}</button></div>
      {plan && <div className="small muted">{t('platform.planAllows', { n: plan.max_branches >= 99 ? t('plan.unlimited') : plan.max_branches })}</div>}
      {branches.map((b, i) => <div className="row" key={i} style={{ flexWrap: 'nowrap' }}>
        <input className="input" placeholder={t('common.nameAr')} value={b.name_ar} onChange={(e) => setB(i, 'name_ar', e.target.value)} required />
        <input className="input" dir="ltr" style={{ width: 110 }} placeholder={t('org.code')} value={b.code} onChange={(e) => setB(i, 'code', e.target.value.toUpperCase())} required />
        <select className="input" style={{ width: 120 }} value={b.business_type} onChange={(e) => setB(i, 'business_type', e.target.value)}>
          {(['kids', 'men', 'women'] as const).map((x) => <option key={x} value={x}>{t(`biz.${x}`)}</option>)}</select>
        {branches.length > 1 && <button type="button" className="btn sm ghost" aria-label={t('common.remove')} onClick={() => setBranches(branches.filter((_, j) => j !== i))}><Icon name="trash" /></button>}
      </div>)}
      <div className="notice"><Icon name="info" />{t('platform.ownerInviteNote')}</div>
      <ErrorText error={error} />
    </Dialog>
  )
}

function ManageDialog({ tenant, onClose }: { tenant: TenantRow; onClose: () => void }) {
  const { t, i18n } = useTranslation()
  const toast = useToast()
  const plans = usePlans()
  const domains = useQuery({ queryKey: ['domains', tenant.id], queryFn: () => api<Domain[]>(`/platform/tenants/${tenant.id}/domains`) })
  const [f, setF] = useState({ status: tenant.status, plan_code: tenant.plan ?? 'basic', owner_phone: tenant.owner_phone ? tenant.owner_phone.replace(/^965/, '') : '', reason: '' })
  const [host, setHost] = useState('')
  const change = useSave<TenantRow>([['tenants']], () => { toast(t('common.saved')); onClose() })
  const addDomain = useSave<Domain>([['domains', tenant.id]], () => { setHost(''); toast(t('common.saved')) })
  const toggle = useSave<Domain>([['domains', tenant.id], ['tenants']], () => toast(t('common.saved')))
  const plan = plans.data?.find((p) => p.code === f.plan_code)
  const [inv, setInv] = useState<Invite | null>(null)
  const invite = useSave<Invite>([], (r) => setInv(r))
  return (
    <Dialog open wide title={tenant.name} onClose={onClose} busy={change.busy}
      onSubmit={() => change.save({ path: `/platform/tenants/${tenant.id}`, method: 'PATCH', body: f })}>
      <div className="two">
        <label className="field">{t('platform.status')}<select className="input" value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })}>
          {Object.keys(STATUS_PILL).map((s) => <option key={s} value={s}>{t(`platform.st.${s}`)}</option>)}</select></label>
        <label className="field">{t('platform.plan')}<select className="input" value={f.plan_code} onChange={(e) => setF({ ...f, plan_code: e.target.value })}>
          {plans.data?.map((p) => <option key={p.code} value={p.code}>{nameOf(p, i18n.language)}</option>)}</select></label>
      </div>
      <label className="field">{t('platform.ownerPhone')}<input className="input" dir="ltr" inputMode="tel" placeholder="5xxxxxxx" value={f.owner_phone} onChange={(e) => setF({ ...f, owner_phone: e.target.value })} /></label>
      <div className="small muted">{t('platform.ownerPhoneHelp')}</div>
      <label className="field">{t('platform.reason')}<input className="input" value={f.reason} onChange={(e) => setF({ ...f, reason: e.target.value })} required /></label>
      <ErrorText error={change.error} />
      <h3>{t('platform.ownerAccess')}</h3>
      <div className="row" style={{ gap: 8 }}><button type="button" className="btn" disabled={invite.busy} onClick={() => invite.save({ path: `/platform/tenants/${tenant.id}/owner-invite` })}><Icon name="key" />{t('platform.ownerLink')}</button>
        <span className="small muted">{t('platform.ownerLinkHelp')}</span></div>
      {inv && <InviteResult r={inv} />}
      <ErrorText error={invite.error} />
      <h3>{t('platform.domains')}</h3>
      <div className="small muted">{t('platform.domainsHelp')}</div>
      <div className="list">{domains.data?.map((d) => <div className="li" key={d.id}>
        <Icon name="link" /><div className="grow"><span className="code">{d.host}</span> <span className="pill mute">{t(`platform.kind.${d.kind}`)}</span></div>
        {d.is_active ? <span className="pill good">{t('common.active')}</span> : <span className="pill warn">{t('platform.pending')}</span>}
        <button type="button" className="btn sm" disabled={toggle.busy || !f.reason}
          onClick={() => toggle.save({ path: `/platform/domains/${d.id}`, method: 'PATCH', body: { is_active: !d.is_active, reason: f.reason } })}>
          {d.is_active ? t('platform.deactivate') : t('platform.activate')}</button>
      </div>)}</div>
      <ErrorText error={toggle.error} />
      {plan?.custom_domain ? <div className="row" style={{ flexWrap: 'nowrap' }}>
        <input className="input" dir="ltr" placeholder="book.salon.com" value={host} onChange={(e) => setHost(e.target.value)} />
        <button type="button" className="btn" disabled={!host || addDomain.busy} onClick={() => addDomain.save({ path: `/platform/tenants/${tenant.id}/domains`, body: { host } })}><Icon name="plus" />{t('platform.addDomain')}</button>
      </div> : <div className="notice"><Icon name="info" />{t('platform.noCustomDomain')}</div>}
      <ErrorText error={addDomain.error} />
    </Dialog>
  )
}

export function PlatformTenants() {
  const { t, i18n } = useTranslation()
  const q = useQuery({ queryKey: ['tenants'], queryFn: () => api<TenantRow[]>('/platform/tenants') })
  const [onboard, setOnboard] = useState(false)
  const [manage, setManage] = useState<TenantRow | null>(null)
  const [support, setSupport] = useState<TenantRow | null>(null)
  const all = q.data ?? []
  const [find, setFind] = useState('')
  const [st, setSt] = useState<string>('all')
  const sts = ['all', ...[...new Set(all.map((r) => r.status))]]
  const rows = all.filter((r) => (st === 'all' || r.status === st) &&
    (!find || `${r.name} ${r.slug} ${r.owner_phone}`.toLowerCase().includes(find.toLowerCase())))
  const plans = usePlans()
  const planName = (code: string | null) => { const p = plans.data?.find((x) => x.code === code); return p ? nameOf(p, i18n.language) : code ?? '—' }
  return (
    <>
      <Head title={t('platform.tenants')} sub={t('platform.tenantsSub')}>
        <input className="input" style={{ width: 220 }} placeholder={t('platform.search')} value={find} onChange={(e) => setFind(e.target.value)} />
        <button className="btn primary" onClick={() => setOnboard(true)}><Icon name="plus" />{t('platform.onboard')}</button>
      </Head>
      <div className="grid stats" style={{ marginBottom: 14 }}>
        <Stat label={t('platform.total')} value={<bdi>{all.length}</bdi>} />
        <Stat label={t('platform.st.active')} value={<bdi>{all.filter((r) => r.status === 'active').length}</bdi>} />
        <Stat label={t('platform.st.trial')} value={<bdi>{all.filter((r) => r.status === 'trial').length}</bdi>} />
        <Stat label={t('platform.branchesTotal')} value={<bdi>{all.reduce((a, r) => a + r.branches, 0)}</bdi>} />
      </div>
      <div className="seg" style={{ marginBottom: 10 }}>{sts.map((x) => <button key={x} className={st === x ? 'on' : ''} onClick={() => setSt(x)}>
        {x === 'all' ? t('pos.all') : t(`platform.st.${x}`)} <bdi className="cap muted">{x === 'all' ? all.length : all.filter((r) => r.status === x).length}</bdi></button>)}</div>
      <ErrorText error={q.error} />
      <div className="tw"><table><thead><tr><th>{t('platform.company')}</th><th>{t('org.type')}</th><th>{t('platform.plan')}</th><th>{t('org.branches')}</th><th>{t('platform.appLink')}</th><th>{t('platform.status')}</th><th></th></tr></thead>
        <tbody>{rows.map((r) => <tr key={r.id}>
          <td><b>{r.name}</b><div className="cap muted code">{r.slug}</div></td>
          <td><span className="pill info">{t(`biz.${r.default_business_type}`)}</span></td>
          <td>{planName(r.plan)}</td><td><bdi>{r.branches}</bdi></td>
          <td>{r.hosts.map((h) => <div key={h}><a className="small" href={`https://${h}`} target="_blank" rel="noreferrer" dir="ltr">{h}</a></div>)}</td>
          <td><span className={`pill ${STATUS_PILL[r.status]}`}>{t(`platform.st.${r.status}`)}</span>{r.training && <span className="pill info"> {t('train.title')}</span>}</td>
          <td className="row" style={{ flexWrap: 'nowrap' }}>{r.owner_phone && <a className="btn sm ghost" style={{ color: '#25D366' }} href={`https://wa.me/${r.owner_phone.replace(/\D/g, '')}`} target="_blank" rel="noreferrer" aria-label="WhatsApp"><Icon name="whatsapp" /></a>}<button className="btn sm" onClick={() => setManage(r)}>{t('platform.manage')}</button>
            <button className="btn sm ghost" onClick={() => setSupport(r)}><Icon name="eye" />{t('pc.viewAs')}</button></td></tr>)}
          {q.isPending && <tr><td colSpan={7} className="empty">{t('common.loading')}</td></tr>}</tbody></table></div>
      {onboard && <OnboardDialog onClose={() => setOnboard(false)} />}
      {manage && <ManageDialog tenant={manage} onClose={() => setManage(null)} />}
      <SupportAccessDialog tenant={support} onClose={() => setSupport(null)} />
    </>
  )
}

export function PlatformPlans() {
  const { t, i18n } = useTranslation()
  const toast = useToast()
  const plans = usePlans()
  const [edit, setEdit] = useState<Plan | null>(null)
  const { save, busy, error, reset } = useSave<Plan>([['plans']], () => { setEdit(null); toast(t('common.saved')) })
  const tenants = useQuery({ queryKey: ['tenants'], queryFn: () => api<TenantRow[]>('/platform/tenants') })
  const lang = i18n.language as 'ar' | 'en'
  return (
    <>
      <Head title={t('platform.plans')} sub={t('platform.plansSub')}>
        <a className="btn" href="/ar/pricing" target="_blank" rel="noreferrer"><Icon name="eye" />{t('pc.previewSite')}</a>
      </Head>
      <div className="cards">{plans.data?.map((p) => <div key={p.id} className="plan" style={p.highlight ? { borderColor: 'var(--ink)', borderWidth: 2 } : undefined}>
        <div className="row sb"><b>{nameOf(p, lang)}</b>{p.highlight && <span className="pill good">{t('site.popular')}</span>}</div>
        <div className="price">{formatKWD(p.monthly_price, lang)}<span className="small muted"> / {t('plan.month')}</span></div>
        <ul>
          <li><Icon name="store" />{t('plan.branches', { n: p.max_branches >= 99 ? t('plan.unlimited') : p.max_branches })}</li>
          <li><Icon name="users" />{t('plan.staff', { n: p.max_staff >= 99 ? t('plan.unlimited') : p.max_staff })}</li>
          <li><Icon name="link" />{p.custom_domain ? t('plan.customDomain') : t('plan.subdomain')}</li>
          {((lang === 'en' ? p.features_en : p.features_ar) ?? []).map((f) => <li key={f}><Icon name="check" />{f}</li>)}
        </ul>
        <div className="row sb" style={{ marginTop: 'auto', borderTop: '1px solid var(--line)', paddingTop: 10 }}>
          <span className="small muted">{t('platform.subscribers', { n: (tenants.data ?? []).filter((x) => x.plan === p.code).length })}</span>
          <button className="btn sm" onClick={() => { reset(); setEdit({ ...p }) }}>{t('common.edit')}</button></div>
      </div>)}</div>
      <Dialog open={!!edit} title={t('platform.editPlan')} onClose={() => setEdit(null)} busy={busy}
        onSubmit={() => { const { id, code, ...body } = edit!; void code; save({ path: `/platform/plans/${id}`, method: 'PATCH', body: { ...body, features_ar: body.features_ar?.map((x) => x.trim()).filter(Boolean), features_en: body.features_en?.map((x) => x.trim()).filter(Boolean) } }) }}>
        {edit && <>
          <div className="two">
            <label className="field">{t('common.nameAr')}<input className="input" value={edit.name_ar} onChange={(e) => setEdit({ ...edit, name_ar: e.target.value })} required /></label>
            <label className="field">{t('common.nameEn')}<input className="input" dir="ltr" value={edit.name_en} onChange={(e) => setEdit({ ...edit, name_en: e.target.value })} required /></label>
          </div>
          <label className="field">{t('platform.monthly')} (KWD)<input className="input" dir="ltr" inputMode="decimal" pattern="\d+(\.\d{1,3})?" value={edit.monthly_price} onChange={(e) => setEdit({ ...edit, monthly_price: e.target.value })} required /></label>
          <div className="two">
            <label className="field">{t('platform.maxBranches')}<input className="input" type="number" min={1} value={edit.max_branches} onChange={(e) => setEdit({ ...edit, max_branches: Number(e.target.value) })} /></label>
            <label className="field">{t('platform.maxStaff')}<input className="input" type="number" min={1} value={edit.max_staff} onChange={(e) => setEdit({ ...edit, max_staff: Number(e.target.value) })} /></label>
          </div>
          <label className="chk">{t('plan.customDomain')}<input type="checkbox" className="sw" checked={edit.custom_domain} onChange={(e) => setEdit({ ...edit, custom_domain: e.target.checked })} /></label>
          <label className="chk">{t('site.popular')}<input type="checkbox" className="sw" checked={!!edit.highlight} onChange={(e) => setEdit({ ...edit, highlight: e.target.checked })} /></label>
          <div className="two">
            <label className="field">{t('pc.featuresAr')}<textarea className="input" rows={5} value={(edit.features_ar ?? []).join('\n')} onChange={(e) => setEdit({ ...edit, features_ar: e.target.value.split('\n') })} /></label>
            <label className="field">{t('pc.featuresEn')}<textarea className="input" dir="ltr" rows={5} value={(edit.features_en ?? []).join('\n')} onChange={(e) => setEdit({ ...edit, features_en: e.target.value.split('\n') })} /></label>
          </div>
          <div className="cap muted">{t('pc.featuresHelp')}</div>
          <ErrorText error={error} />
        </>}
      </Dialog>
    </>
  )
}
