/** New company wizard: activity → company → branches → features → payments and money → owner. The server configures
 *  the company in one transaction, so nothing exists until the last step succeeds. */
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, plansFor, type Plan } from '../api/client'
import { ErrorText } from '../components/ErrorText'
import { FeaturePicker } from '../components/FeaturePicker'
import { useSave } from '../components/hooks'
import { Dialog, Icon, nameOf, useToast } from '../components/ui'
import { formatKWD } from '../money'
import { InviteResult, type Invite } from './Platform'
import { useActivities, useFeatureDefs, useIndustries } from './Features'

const STEPS = ['activity', 'company', 'branches', 'features', 'money', 'owner'] as const
type Method = { name_ar: string; name_en: string; needs_reference: boolean }

export function OnboardWizard({ onClose }: { onClose: () => void }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const toast = useToast()
  const plans = useQuery({ queryKey: ['plans'], queryFn: () => api<Plan[]>('/platform/plans') })
  const acts = useActivities(), inds = useIndustries(), defs = useFeatureDefs()
  const [key] = useState(() => crypto.randomUUID())
  const [step, setStep] = useState(0)
  const [f, setF] = useState({ activity: '', tenant_name: '', legal_name_ar: '', legal_name_en: '', commercial_registration: '', owner_name: '', owner_email: '', owner_phone: '', plan_code: 'basic', subdomain: '', custom_domain: '', base_currency: 'KWD', fiscal_year_start_month: 1 })
  const [branches, setBranches] = useState([{ name_ar: '', name_en: '', code: 'MAIN', activity: '' }])
  const [features, setFeatures] = useState<string[] | null>(null)      // null = the activity's own defaults
  const [methods, setMethods] = useState<Method[]>([])
  const [done, setDone] = useState<{ slug: string; owner_invite: Invite } | null>(null)
  const { save, busy, error, reset } = useSave<{ id: number; slug: string; owner_invite: Invite }>([['tenants']], (r) => { toast(t('platform.created', { slug: r.slug })); setDone(r) })
  const set = (k: keyof typeof f, v: string | number) => setF({ ...f, [k]: v })
  const setB = (i: number, k: string, v: string) => setBranches(branches.map((b, j) => (j === i ? { ...b, [k]: v } : b)))
  const setM = (i: number, x: Partial<Method>) => setMethods(methods.map((m, j) => (j === i ? { ...m, ...x } : m)))
  const plan = plans.data?.find((p) => p.code === f.plan_code)
  const planF = useQuery({ enabled: !!plan, queryKey: ['plan-features', plan?.id], queryFn: () => api<{ features: string[] }>(`/platform/plans/${plan!.id}/features`) })
  const act = acts.data?.find((a) => a.code === f.activity)
  // the plan already chosen if it is for this kind of company, else the first one that is
  const planOf = (biz: string) => { const mine = plansFor(plans.data, biz); return (mine.find((p) => p.code === f.plan_code) ?? mine[0])?.code ?? f.plan_code }
  const live = (acts.data ?? []).filter((a) => a.is_active)
  const allowed = (code: string) => { const d = defs.data?.find((x) => x.code === code); return !!d && (d.baseline || !!planF.data?.features.includes(code)) }
  // what the activity wants and the plan has
  const chosen = features ?? (act?.features ?? []).filter(allowed)
  const missing = (act?.features ?? []).filter((c) => !allowed(c))
  const sub = f.subdomain.trim()
  const check = useQuery({ queryKey: ['subcheck', sub], queryFn: () => api<{ available: boolean; code: string; host: string; base: string; auto_coolify: boolean }>(`/platform/subdomain-check?name=${encodeURIComponent(sub || 'x')}`) })
  if (done) return <Dialog open title={t('platform.created', { slug: done.slug })} onClose={onClose}><InviteResult r={done.owner_invite} /></Dialog>

  const name = STEPS[step], last = step === STEPS.length - 1
  const next = () => {
    if (!last) { setStep(step + 1); return }
    save({ path: '/platform/tenants', idempotencyKey: key, body: { ...f, features: features === null && missing.length === 0 ? null : chosen, payment_methods: methods, branches } })
  }
  return <Dialog open wide title={t('platform.onboard')} onClose={onClose} busy={busy || (name === 'activity' && !act) || (name === 'features' && !planF.data)} submitLabel={last ? t('platform.create') : t('wiz.next')} onSubmit={next}>
    <div className="tabs" role="list">{STEPS.map((s, i) => <button type="button" role="listitem" key={s} className={i === step ? 'on' : ''} disabled={i > step} aria-current={i === step ? 'step' : undefined}
      onClick={() => { reset(); setStep(i) }}><bdi>{i + 1}</bdi>. {t(`wiz.${s}`)}</button>)}</div>
    {name === 'activity' && <>
      <ErrorText error={acts.error ?? inds.error} />
      {inds.data?.filter((x) => x.is_active && live.some((a) => a.industry === x.code)).map((x) => <div key={x.code}><b className="small">{nameOf(x, lang)}</b>
        <div className="row" style={{ gap: 6, margin: '6px 0 12px', flexWrap: 'wrap' }}>{live.filter((a) => a.industry === x.code).map((a) =>
          <button type="button" key={a.code} className={`btn sm${a.code === f.activity ? ' primary' : ''}`} aria-pressed={a.code === f.activity} onClick={() => { setF({ ...f, activity: a.code, plan_code: planOf(a.business_type) }); setFeatures(null) }}>{nameOf(a, lang)}</button>)}</div></div>)}
      {act?.regulated && <div className="notice"><Icon name="alert" />{t('wiz.regulated')}</div>}
    </>}
    {name === 'company' && <>
      <div className="two">
        <label className="field">{t('platform.tenantName')}<input className="input" value={f.tenant_name} onChange={(e) => set('tenant_name', e.target.value)} required /></label>
        <label className="field">{t('platform.plan')}<select className="input" value={f.plan_code} onChange={(e) => { set('plan_code', e.target.value); setFeatures(null) }}>
          {plansFor(plans.data, act?.business_type, f.plan_code).map((p) => <option key={p.code} value={p.code}>{nameOf(p, lang)} — {formatKWD(p.monthly_price, lang)}</option>)}</select></label>
      </div>
      <div className="two">
        <label className="field">{t('platform.legalAr')}<input className="input" value={f.legal_name_ar} onChange={(e) => set('legal_name_ar', e.target.value)} required /></label>
        <label className="field">{t('platform.legalEn')}<input className="input" dir="ltr" value={f.legal_name_en} onChange={(e) => set('legal_name_en', e.target.value)} /></label>
      </div>
      <label className="field">{t('org.cr')}<input className="input" dir="ltr" value={f.commercial_registration} onChange={(e) => set('commercial_registration', e.target.value)} /></label>
      <div className="two">
        <label className="field">{t('platform.subdomain')}
          <div className="row" style={{ gap: 6, alignItems: 'center' }} dir="ltr"><input className="input" style={{ flex: 1 }} placeholder="mykids" value={f.subdomain}
            onChange={(e) => set('subdomain', e.target.value.toLowerCase().replace(/[^a-z0-9-]/g, ''))} /><span className="small muted">.{check.data?.base ?? ''}</span></div>
          <small className={sub && check.data && !check.data.available ? '' : 'muted'} style={sub && check.data && !check.data.available ? { color: 'var(--danger, #c0392b)' } : undefined}>
            {!sub ? t('platform.subdomainAuto') : check.data ? (check.data.available ? t('platform.subdomainFree', { host: check.data.host }) : t(`errors.${check.data.code}`)) : ''}</small></label>
        <label className="field">{t('platform.customDomain')}<input className="input" dir="ltr" placeholder="shop.example.com" disabled={!plan?.custom_domain} value={f.custom_domain} onChange={(e) => set('custom_domain', e.target.value.trim().toLowerCase())} />
          <small className="muted">{plan?.custom_domain ? t('platform.customDomainHelp') : t('platform.customDomainPlan')}</small></label>
      </div>
      {check.data && <div className="notice"><Icon name="info" />{check.data.auto_coolify ? t('platform.coolifyAuto') : t('platform.coolifyManual')}</div>}
    </>}
    {name === 'branches' && <>
      <div className="row sb">{plan ? <div className="small muted">{t('platform.planAllows', { n: plan.max_branches >= 99 ? t('plan.unlimited') : plan.max_branches })}</div> : <span />}
        <button type="button" className="btn sm" disabled={!!plan && branches.length >= plan.max_branches} onClick={() => setBranches([...branches, { name_ar: '', name_en: '', code: `B${branches.length + 1}`, activity: '' }])}><Icon name="plus" />{t('org.addBranch')}</button></div>
      {branches.map((b, i) => <div className="row" key={i} style={{ gap: 6, marginTop: 8 }}>
        <input className="input" style={{ flex: '1 1 160px' }} aria-label={t('common.nameAr')} placeholder={t('common.nameAr')} value={b.name_ar} onChange={(e) => setB(i, 'name_ar', e.target.value)} required />
        <input className="input" style={{ flex: '1 1 140px' }} dir="ltr" aria-label={t('common.nameEn')} placeholder={t('common.nameEn')} value={b.name_en} onChange={(e) => setB(i, 'name_en', e.target.value)} />
        <input className="input" dir="ltr" style={{ width: 100 }} aria-label={t('org.code')} placeholder={t('org.code')} pattern="[A-Za-z0-9_\-]+" value={b.code} onChange={(e) => setB(i, 'code', e.target.value.toUpperCase())} required />
        <select className="input" style={{ width: 'auto' }} aria-label={t('feat.activity')} value={b.activity} onChange={(e) => setB(i, 'activity', e.target.value)}>
          <option value="">{t('wiz.sameActivity')}</option>{live.filter((a) => a.code !== f.activity).map((a) => <option key={a.code} value={a.code}>{nameOf(a, lang)}</option>)}</select>
        {branches.length > 1 && <button type="button" className="btn sm ghost" aria-label={t('common.remove')} onClick={() => setBranches(branches.filter((_, j) => j !== i))}><Icon name="trash" /></button>}
      </div>)}
    </>}
    {name === 'features' && <>
      <ErrorText error={planF.error ?? defs.error} />
      {missing.length > 0 && <div className="notice"><Icon name="alert" /><span>{t('wiz.missing', { names: missing.map((c) => { const d = defs.data?.find((x) => x.code === c); return d ? nameOf(d, lang) : c }).join('، ') })}</span></div>}
      <FeaturePicker features={(defs.data ?? []).filter((d) => d.is_active)} value={chosen} onChange={setFeatures}
        locked={(d) => (d.regulated ? t('feat.why.needs_approval') : allowed(d.code) ? undefined : t('feat.why.not_in_plan'))} />
    </>}
    {name === 'money' && <>
      <div className="two">
        <label className="field">{t('org.currency')}<select className="input" value={f.base_currency} onChange={(e) => set('base_currency', e.target.value)}>{['KWD', 'BHD', 'OMR', 'JOD'].map((c) => <option key={c}>{c}</option>)}</select></label>
        <label className="field">{t('wiz.fiscal')}<select className="input" value={f.fiscal_year_start_month} onChange={(e) => set('fiscal_year_start_month', Number(e.target.value))}>
          {Array.from({ length: 12 }, (_, i) => <option key={i} value={i + 1}>{new Date(2026, i, 1).toLocaleDateString(lang === 'ar' ? 'ar-KW' : 'en-GB', { month: 'long' })}</option>)}</select></label>
      </div>
      <div className="small muted">{t('wiz.chartNote')}</div>
      <div className="row sb"><h3>{t('wiz.methods')}</h3><button type="button" className="btn sm" onClick={() => setMethods([...methods, { name_ar: '', name_en: '', needs_reference: false }])}><Icon name="plus" />{t('wiz.addMethod')}</button></div>
      <div className="small muted">{t('wiz.methodsNote')}</div>
      {methods.map((m, i) => <div className="row" key={i} style={{ gap: 6, marginTop: 8 }}>
        <input className="input" style={{ flex: '1 1 150px' }} aria-label={t('common.nameAr')} placeholder={t('common.nameAr')} maxLength={40} value={m.name_ar} onChange={(e) => setM(i, { name_ar: e.target.value })} required />
        <input className="input" style={{ flex: '1 1 150px' }} dir="ltr" aria-label={t('common.nameEn')} placeholder={t('common.nameEn')} maxLength={40} value={m.name_en} onChange={(e) => setM(i, { name_en: e.target.value })} />
        <label className="row small" style={{ gap: 6 }}><input type="checkbox" checked={m.needs_reference} onChange={(e) => setM(i, { needs_reference: e.target.checked })} />{t('wiz.needsRef')}</label>
        <button type="button" className="btn sm ghost" aria-label={t('common.remove')} onClick={() => setMethods(methods.filter((_, j) => j !== i))}><Icon name="trash" /></button></div>)}
    </>}
    {name === 'owner' && <>
      <div className="two">
        <label className="field">{t('platform.ownerName')}<input className="input" value={f.owner_name} onChange={(e) => set('owner_name', e.target.value)} required /></label>
        <label className="field">{t('auth.email')}<input className="input" type="email" dir="ltr" value={f.owner_email} onChange={(e) => set('owner_email', e.target.value)} required /></label>
        <label className="field">{t('platform.ownerPhone')}<input className="input" type="tel" dir="ltr" inputMode="tel" placeholder="5xxxxxxx" value={f.owner_phone} onChange={(e) => set('owner_phone', e.target.value)} /></label>
      </div>
      <div className="card"><b>{f.tenant_name}</b><div className="small muted">{act && nameOf(act, lang)} · {plan && nameOf(plan, lang)} · {t('wiz.summary', { b: branches.length, f: chosen.length })}</div></div>
      <div className="notice"><Icon name="info" />{t('platform.ownerInviteNote')}</div>
    </>}
    <ErrorText error={error} />
  </Dialog>
}
