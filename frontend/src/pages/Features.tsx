/** Features: the owner's switches, and the platform's industries, activities, plan contents and per-company agreements. */
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, type Plan, type TenantRow } from '../api/client'
import { ErrorText } from '../components/ErrorText'
import { FeatureGroups, FeaturePicker, type FeatureDef } from '../components/FeaturePicker'
import { useSave } from '../components/hooks'
import { Dialog, Head, Icon, nameOf, Stat, useToast } from '../components/ui'
import { formatKWD } from '../money'

export type Activity = { id: number; industry: string; code: string; name_ar: string; name_en: string; business_type: string; pos_mode: string; features: string[]; categories: string[][]; units: string[]; regulated: boolean; is_active: boolean; sort: number }
type Industry = { id: number; code: string; name_ar: string; name_en: string; is_active: boolean; sort: number }
type Usage = Record<string, { used: number; limit: number | null }>
type State = FeatureDef & { usable: boolean; entitled: boolean; reason: string; enabled?: boolean | null; blocked?: boolean; approved?: boolean; own?: boolean | null }
export const MODES = ['salon', 'fast', 'touch', 'fashion', 'electronics', 'wholesale'] as const
export const LIMIT_KEYS = ['users', 'products', 'warehouses', 'pos_devices', 'registers'] as const
type Limits = Record<string, number | null>

export const useFeatureDefs = () => useQuery({ queryKey: ['pfeatures'], queryFn: () => api<FeatureDef[]>('/platform/features') })
export const useActivities = () => useQuery({ queryKey: ['pactivities'], queryFn: () => api<Activity[]>('/platform/activities') })
export const useIndustries = () => useQuery({ queryKey: ['pindustries'], queryFn: () => api<Industry[]>('/platform/industries') })

/** Why a feature is off, in words ("needs:barcode" names the missing one). */
function useReason(all: { code: string; name_ar: string; name_en: string }[]) {
  const { t, i18n } = useTranslation()
  return (r: string) => {
    if (r.startsWith('needs:')) { const f = all.find((x) => x.code === r.slice(6)); return t('feat.why.needs', { name: f ? nameOf(f, i18n.language) : r.slice(6) }) }
    return t(`feat.why.${r}`)
  }
}

function UsageStats({ usage }: { usage: Usage }) {
  const { t } = useTranslation()
  return <div className="grid stats" style={{ marginBottom: 14 }}>{Object.entries(usage).map(([k, u]) =>
    <Stat key={k} label={t(`feat.limit.${k}`)} value={<bdi>{u.used}{u.limit != null && !((k === 'branches' || k === 'staff') && u.limit >= 99) ? ` / ${u.limit}` : ''}</bdi>} />)}</div>
}

function LimitFields({ value, onChange }: { value: Limits; onChange: (v: Limits) => void }) {
  const { t } = useTranslation()
  return <div className="grid" style={{ gridTemplateColumns: 'repeat(auto-fill,minmax(150px,1fr))', gap: 8 }}>{LIMIT_KEYS.map((k) =>
    <label className="field" key={k}>{t(`feat.limit.${k}`)}<input className="input" type="number" min={0} placeholder={t('feat.noLimit')} value={value[k] ?? ''}
      onChange={(e) => onChange({ ...value, [k]: e.target.value === '' ? null : Number(e.target.value) })} /></label>)}</div>
}

// ---------- company owner ----------
export function OwnerFeatures() {
  const { t, i18n } = useTranslation()
  const toast = useToast()
  const q = useQuery({ queryKey: ['feature-settings'], queryFn: () => api<{ activity: Activity | null; features: State[]; usage: Usage }>('/features/settings') })
  const { save, busy, error } = useSave([['feature-settings'], ['features']], () => toast(t('common.saved')))
  const rows = q.data?.features ?? []
  const why = useReason(rows)
  return <>
    <Head title={t('feat.title')} sub={q.data?.activity ? t('feat.subActivity', { name: nameOf(q.data.activity, i18n.language) }) : t('feat.sub')} />
    <ErrorText error={q.error ?? error} />
    {q.isPending && <p className="muted">{t('common.loading')}</p>}
    {q.data && <UsageStats usage={q.data.usage} />}
    <FeatureGroups features={rows} row={(f) => <label key={f.code} className="chk"><span>{nameOf(f, i18n.language)}
      {!f.usable && f.reason !== 'off' && <small>{why(f.reason)}</small>}</span>
      <input type="checkbox" className="sw" checked={f.usable} disabled={busy || f.reason === 'blocked' || f.reason === 'needs_approval' || f.reason === 'inactive'}
        onChange={() => save({ path: '/features/settings', method: 'PATCH', body: { feature: f.code, enabled: !f.usable } })} /></label>} />
    <div className="notice info" style={{ marginTop: 14 }}><Icon name="info" />{t('feat.ownerNote')}</div>
  </>
}

/** One branch's activity, till layout and switches. */
export function BranchFeaturesDialog({ branch, onClose }: { branch: { id: number; name_ar: string; name_en?: string }; onClose: () => void }) {
  const { t, i18n } = useTranslation()
  const toast = useToast()
  const path = `/org/branches/${branch.id}/features`
  const q = useQuery({ queryKey: ['branch-features', branch.id], queryFn: () => api<{ activity: Activity | null; pos_mode: string; site: string; features: State[] }>(path) })
  const { save, busy, error } = useSave([['branch-features', branch.id], ['features']], () => toast(t('common.saved')))
  const rows = q.data?.features ?? []
  const why = useReason(rows)
  return <Dialog open wide title={t('feat.branchTitle', { name: nameOf(branch, i18n.language) })} onClose={onClose}>
    <ErrorText error={q.error ?? error} />
    {q.data && <label className="field">{t('feat.posMode')}<select className="input" value={q.data.pos_mode} disabled={busy} onChange={(e) => save({ path, method: 'PATCH', body: { pos_mode: e.target.value } })}>
      {MODES.map((m) => <option key={m} value={m}>{t(`feat.mode.${m}`)}</option>)}</select></label>}
    {q.data && <label className="field">{t('feat.site')}<select className="input" value={q.data.site} disabled={busy} onChange={(e) => save({ path, method: 'PATCH', body: { site: e.target.value } })}>
      <option value="">{t('feat.sites.shop')}</option>{SITES.map((s) => <option key={s} value={s} disabled={s === 'coop' && q.data.site !== 'coop'}>{t(`feat.sites.${s}`)}</option>)}</select><span className="cap muted">{t('feat.siteHelp')}</span></label>}
    <FeatureGroups features={rows} row={(f) => <label key={f.code} className="field" style={{ margin: '6px 0' }}><span className="small">{nameOf(f, i18n.language)}
      {!f.usable && f.reason !== 'off' && <span className="cap muted"> · {why(f.reason)}</span>}</span>
      <select className="input" value={f.own == null ? '' : f.own ? 'on' : 'off'} disabled={busy}
        onChange={(e) => save({ path, method: 'PATCH', body: { features: { [f.code]: e.target.value === '' ? null : e.target.value === 'on' } } })}>
        <option value="">{t('feat.followCompany')}</option><option value="on">{t('feat.on')}</option><option value="off">{t('feat.off')}</option></select></label>} />
  </Dialog>
}

// ---------- platform ----------
export const SITES = ['kiosk', 'exhibition', 'coop', 'market'] as const
type Rule = { id: number; activity: string | null; name_ar: string; name_en: string; site: string; mode: string; amount: string; buying: boolean; starts_on: string; is_active: boolean; note: string }

type Goods = { id: number; goods: string; min_age: number; only_sites: string[]; not_sites: string[]; not_activities: string[]; no_offers: boolean; starts_on: string; is_active: boolean; note: string }

/** Tobacco and energy drinks: the age, the places and no offers. Off until the platform turns each one on. */
export function GoodsRulesCard() {
  const { t, i18n } = useTranslation()
  const toast = useToast()
  const q = useQuery({ queryKey: ['goods-rules'], queryFn: () => api<Goods[]>('/platform/goods-rules') })
  const acts = useActivities()
  const [f, setF] = useState<Omit<Goods, 'id'> & { id?: number } | null>(null)
  const { save, busy, error, reset } = useSave([['goods-rules']], () => { toast(t('common.saved')); setF(null) })
  const flip = (list: string[], v: string) => (list.includes(v) ? list.filter((x) => x !== v) : [...list, v])
  const act = (c: string) => { const a = acts.data?.find((x) => x.code === c); return a ? nameOf(a, i18n.language) : c }
  const says = (r: Goods) => [t('goods.age', { age: r.min_age }), ...(r.only_sites.length ? [`${t('goods.only')}: ${r.only_sites.map((s) => t(`feat.sites.${s}`)).join('، ')}`] : []),
    ...(r.not_sites.length + r.not_activities.length ? [`${t('goods.not')}: ${[...r.not_sites.map((s) => t(`feat.sites.${s}`)), ...r.not_activities.map(act)].join('، ')}`] : []), ...(r.no_offers ? [t('goods.noOffers')] : [])].join(' · ')
  const places = (k: 'only_sites' | 'not_sites', label: string) => <div className="field">{label}{SITES.map((s) => <label className="chk" key={s}>{t(`feat.sites.${s}`)}<input type="checkbox" checked={f![k].includes(s)} onChange={() => setF({ ...f!, [k]: flip(f![k], s) })} /></label>)}</div>
  return <div className="card"><div className="row sb"><h2>{t('goods.title')}</h2>
    <button type="button" className="btn sm" onClick={() => { reset(); setF({ goods: 'tobacco', min_age: 21, only_sites: [], not_sites: [], not_activities: [], no_offers: false, starts_on: '', is_active: false, note: '' }) }}><Icon name="plus" />{t('cashRule.add')}</button></div>
    <p className="small muted">{t('goods.help')}</p><ErrorText error={q.error ?? (f ? null : error)} />
    <div className="list">{q.data?.map((r) => <div className="li" key={r.id}><span className="grow"><b>{t(`goods.${r.goods}`)}</b><span className="cap muted" style={{ display: 'block' }}>{says(r)} · {t('cashRule.from')} <bdi>{r.starts_on}</bdi>{r.note && <bdi style={{ display: 'block' }}>{r.note}</bdi>}</span></span>
      <button type="button" className="btn ghost sm" onClick={() => { reset(); setF(r) }}>{t('common.edit')}</button>
      <input type="checkbox" className="sw" aria-label={`${t(`goods.${r.goods}`)} ${r.starts_on}`} checked={r.is_active} disabled={busy} onChange={() => save({ path: `/platform/goods-rules/${r.id}`, method: 'PATCH', body: { is_active: !r.is_active } })} /></div>)}</div>
    <Dialog open={!!f} title={t('goods.title')} onClose={() => setF(null)} busy={busy} onSubmit={() => { const { id, ...body } = f!; save({ path: id ? `/platform/goods-rules/${id}` : '/platform/goods-rules', method: id ? 'PATCH' : 'POST', body }) }}>
      {f && <><label className="field">{t('ret.restricted')}<select className="input" value={f.goods} onChange={(e) => setF({ ...f, goods: e.target.value })}>{['tobacco', 'energy'].map((g) => <option key={g} value={g}>{t(`goods.${g}`)}</option>)}</select></label>
        <label className="field">{t('goods.minAge')}<input className="input" type="number" min={0} max={99} dir="ltr" required value={f.min_age} onChange={(e) => setF({ ...f, min_age: Number(e.target.value) })} /></label>
        <label className="field">{t('cashRule.from')}<input className="input" type="date" dir="ltr" required value={f.starts_on} onChange={(e) => setF({ ...f, starts_on: e.target.value })} /></label>
        {places('only_sites', t('goods.only'))}{places('not_sites', t('goods.not'))}
        <label className="field">{t('goods.notActivities')}<select className="input" multiple size={6} value={f.not_activities} onChange={(e) => setF({ ...f, not_activities: [...e.target.selectedOptions].map((o) => o.value) })}>{acts.data?.map((a) => <option key={a.code} value={a.code}>{nameOf(a, i18n.language)}</option>)}</select></label>
        <label className="chk">{t('goods.noOffers')}<input type="checkbox" className="sw" checked={f.no_offers} onChange={(e) => setF({ ...f, no_offers: e.target.checked })} /></label><ErrorText error={error} /></>}
    </Dialog></div>
}

/** Cash by law, per activity or kind of place. Off until the platform turns each one on. */
export function CashRulesCard() {
  const { t, i18n } = useTranslation()
  const toast = useToast()
  const q = useQuery({ queryKey: ['cash-rules'], queryFn: () => api<Rule[]>('/platform/cash-rules') })
  const acts = useActivities()
  const [f, setF] = useState<(Omit<Rule, 'id' | 'name_ar' | 'name_en' | 'activity'> & { id?: number; target: string }) | null>(null)
  const { save, busy, error, reset } = useSave([['cash-rules']], () => { toast(t('common.saved')); setF(null) })
  const who = (r: Rule) => (r.site ? t(`feat.sites.${r.site}`) : nameOf(r, i18n.language))
  const capped = f?.mode === 'whole' || f?.mode === 'part'
  return <div className="card"><div className="row sb"><h2>{t('cashRule.title')}</h2>
    <button type="button" className="btn sm" onClick={() => { reset(); setF({ target: '', site: '', mode: 'none', amount: '', buying: false, starts_on: '', is_active: false, note: '' }) }}><Icon name="plus" />{t('cashRule.add')}</button></div>
    <p className="small muted">{t('cashRule.help')}</p><ErrorText error={q.error ?? (f ? null : error)} />
    <div className="list">{q.data?.map((r) => <div className="li" key={r.id}><span className="grow"><b>{who(r)}</b><span className="cap muted" style={{ display: 'block' }}>{t(`cashRule.mode.${r.mode}`, { amount: formatKWD(r.amount, i18n.language as 'ar' | 'en') })} · {t('cashRule.from')} <bdi>{r.starts_on}</bdi>{r.note && <bdi style={{ display: 'block' }}>{r.note}</bdi>}</span></span>
      <button type="button" className="btn ghost sm" onClick={() => { reset(); setF({ ...r, target: r.activity ?? `site:${r.site}` }) }}>{t('common.edit')}</button>
      <input type="checkbox" className="sw" aria-label={who(r)} checked={r.is_active} disabled={busy} onChange={() => save({ path: `/platform/cash-rules/${r.id}`, method: 'PATCH', body: { is_active: !r.is_active } })} /></div>)}</div>
    <Dialog open={!!f} title={t('cashRule.title')} onClose={() => setF(null)} busy={busy}
      onSubmit={() => { const { id, target, amount, site: _, ...b } = f!; const at = target.startsWith('site:') ? { activity: null, site: target.slice(5) } : { activity: target, site: '' }
        save({ path: id ? `/platform/cash-rules/${id}` : '/platform/cash-rules', method: id ? 'PATCH' : 'POST', body: { ...b, ...at, amount: capped ? amount : '0' } }) }}>
      {f && <><label className="field">{t('cashRule.who')}<select className="input" required value={f.target} onChange={(e) => setF({ ...f, target: e.target.value })}><option value="" />
        {SITES.map((s) => <option key={s} value={`site:${s}`}>{t(`feat.sites.${s}`)}</option>)}{acts.data?.map((a) => <option key={a.code} value={a.code}>{nameOf(a, i18n.language)}</option>)}</select></label>
        <label className="field">{t('cashRule.what')}<select className="input" value={f.mode} onChange={(e) => setF({ ...f, mode: e.target.value })}>{['none', 'whole', 'part', 'open'].map((m) => <option key={m} value={m}>{t(`cashRule.pick.${m}`)}</option>)}</select></label>
        {capped && <label className="field">{t('inv.amount')} (KWD)<input className="input" dir="ltr" inputMode="decimal" required value={f.amount} onChange={(e) => setF({ ...f, amount: e.target.value.replace(/[^\d.]/g, '') })} /></label>}
        <label className="field">{t('cashRule.from')}<input className="input" type="date" dir="ltr" required value={f.starts_on} onChange={(e) => setF({ ...f, starts_on: e.target.value })} /></label>
        <label className="chk">{t('cashRule.buying')}<input type="checkbox" className="sw" checked={f.buying} onChange={(e) => setF({ ...f, buying: e.target.checked })} /></label>
        <ErrorText error={error} /></>}
    </Dialog></div>
}

export function PlanFeaturesDialog({ plan, onClose }: { plan: Plan; onClose: () => void }) {
  const { t, i18n } = useTranslation()
  const toast = useToast()
  const defs = useFeatureDefs()
  const q = useQuery({ queryKey: ['plan-features', plan.id], queryFn: () => api<{ features: string[]; limits: Limits }>(`/platform/plans/${plan.id}/features`) })
  const [edit, setEdit] = useState<{ features: string[]; limits: Limits } | null>(null)
  const { save, busy, error } = useSave([['plan-features', plan.id]], () => { toast(t('common.saved')); onClose() })
  const v = edit ?? q.data
  const base = (defs.data ?? []).filter((f) => f.baseline).map((f) => f.code)
  return <Dialog open wide title={t('feat.planTitle', { name: nameOf(plan, i18n.language) })} onClose={onClose} busy={busy || !v}
    onSubmit={() => v && save({ path: `/platform/plans/${plan.id}/features`, method: 'PUT', body: { features: v.features.filter((c) => !base.includes(c)), limits: v.limits } })}>
    <ErrorText error={q.error ?? error} />
    {v && defs.data && <>
      <div className="notice info"><Icon name="info" />{t('feat.planNote')}</div>
      <h3>{t('feat.limits')}</h3><LimitFields value={v.limits} onChange={(limits) => setEdit({ ...v, limits })} />
      <FeaturePicker features={defs.data.filter((f) => f.is_active)} value={[...new Set([...v.features, ...base])]} onChange={(features) => setEdit({ ...v, features })}
        locked={(f) => (f.baseline ? t('feat.baseline') : undefined)} />
    </>}
  </Dialog>
}

type TenantFeatures = { branches: { id: number; name_ar: string; name_en: string; coop: boolean }[]; activity: Activity | null; pos_mode: string; features: State[]; limits: Limits; usage: Usage
  grants: { feature: string; source: string; monthly_price: string; starts_at: string; expires_at: string | null; ended_at: string | null; note: string }[] }

export function TenantFeaturesDialog({ tenant, onClose }: { tenant: TenantRow; onClose: () => void }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const toast = useToast()
  const acts = useActivities()
  const path = `/platform/tenants/${tenant.id}/features`
  const key = ['tenant-features', tenant.id]
  const q = useQuery({ queryKey: key, queryFn: () => api<TenantFeatures>(path) })
  const { save, busy, error } = useSave([key], () => toast(t('common.saved')))
  const [reason, setReason] = useState('')
  const [limits, setLimits] = useState<Limits | null>(null)
  const [g, setG] = useState({ feature: '', source: 'trial', until: '', price: '0', note: '' })
  const d = q.data
  const why = useReason(d?.features ?? [])
  const label = (code: string) => { const f = d?.features.find((x) => x.code === code); return f ? nameOf(f, lang) : code }
  const patch = (body: object) => save({ path, method: 'PATCH', body: { ...body, reason } })
  const noReason = busy || !reason.trim()
  return <Dialog open wide title={t('feat.tenantTitle', { name: tenant.name })} onClose={onClose}>
    <ErrorText error={q.error ?? error} />
    {d && <>
      <UsageStats usage={d.usage} />
      <label className="field">{t('platform.reason')}<input className="input" value={reason} onChange={(e) => setReason(e.target.value)} /></label>
      <div className="field">{t('feat.coopBranches')}{d.branches.map((b) => <label className="chk" key={b.id}>{nameOf(b, lang)}<input type="checkbox" className="sw" checked={b.coop} disabled={noReason} onChange={() => patch({ coop_branch: b.id, coop: !b.coop })} /></label>)}</div>
      <div className="two">
        <label className="field">{t('feat.activity')}<select className="input" value={d.activity?.code ?? ''} disabled={noReason} onChange={(e) => e.target.value && patch({ activity: e.target.value })}>
          <option value="">{t('feat.noActivity')}</option>{acts.data?.filter((a) => a.is_active).map((a) => <option key={a.code} value={a.code}>{nameOf(a, lang)}</option>)}</select></label>
        <div className="field">{t('feat.posMode')}<div style={{ paddingTop: 8 }}>{t(`feat.mode.${d.pos_mode}`)}</div></div>
      </div>
      <h3>{t('feat.limitsOwn')}</h3><LimitFields value={limits ?? d.limits} onChange={setLimits} />
      <div><button type="button" className="btn sm" disabled={!limits || noReason} onClick={() => patch({ limits })}>{t('common.save')}</button></div>
      <h3>{t('feat.grants')}</h3>
      <div className="list">{d.grants.map((x, i) => <div className="li" key={i}><div className="grow"><b className="small">{label(x.feature)}</b>
        <div className="cap muted">{t(`feat.source.${x.source}`)} · {formatKWD(x.monthly_price, lang)}{x.expires_at && <> · {t('feat.until')} <bdi>{x.expires_at.slice(0, 10)}</bdi></>}{x.note && ` · ${x.note}`}</div></div>
        {x.ended_at ? <span className="pill mute">{t('feat.ended')}</span>
          : <button type="button" className="btn sm" disabled={noReason} onClick={() => save({ path: `/platform/tenants/${tenant.id}/grants`, method: 'PATCH', body: { feature: x.feature, reason } })}>{t('feat.end')}</button>}</div>)}</div>
      <div className="row" style={{ gap: 8, alignItems: 'end' }}>
        <label className="field">{t('feat.feature')}<select className="input" value={g.feature} onChange={(e) => setG({ ...g, feature: e.target.value })}><option value="">—</option>
          {d.features.filter((f) => !f.entitled).map((f) => <option key={f.code} value={f.code}>{nameOf(f, lang)}</option>)}</select></label>
        <label className="field">{t('feat.sourceL')}<select className="input" value={g.source} onChange={(e) => setG({ ...g, source: e.target.value })}>
          {['trial', 'addon', 'enterprise'].map((s) => <option key={s} value={s}>{t(`feat.source.${s}`)}</option>)}</select></label>
        <label className="field">{t('feat.until')}<input className="input" type="date" value={g.until} onChange={(e) => setG({ ...g, until: e.target.value })} /></label>
        <label className="field">{t('feat.price')}<input className="input" dir="ltr" inputMode="decimal" style={{ width: 90 }} value={g.price} onChange={(e) => setG({ ...g, price: e.target.value })} /></label>
        <button type="button" className="btn" disabled={busy || !g.feature || (g.source === 'trial' && !g.until)}
          onClick={() => save({ path: `/platform/tenants/${tenant.id}/grants`, body: { feature: g.feature, source: g.source, monthly_price: g.price || '0', note: reason, expires_at: g.until ? `${g.until}T23:59:59+03:00` : null } })}>
          <Icon name="plus" />{t('feat.grant')}</button>
      </div>
      <h3>{t('feat.title')}</h3>
      <FeatureGroups features={d.features} row={(f) => <div key={f.code} className="row sb" style={{ padding: '5px 0', gap: 6, flexWrap: 'nowrap' }}>
        <span className="small grow">{nameOf(f, lang)} {f.usable ? <span className="pill good">{t('feat.on')}</span> : <span className="cap muted">· {why(f.reason)}</span>}</span>
        {f.regulated && !f.approved && <button type="button" className="btn sm" disabled={noReason} onClick={() => patch({ feature: f.code, approved: true })}>{t('feat.approve')}</button>}
        {f.entitled && <select className="input" style={{ width: 'auto' }} aria-label={nameOf(f, lang)} disabled={noReason} value={f.blocked ? 'blocked' : f.enabled == null ? '' : f.enabled ? 'on' : 'off'}
          onChange={(e) => { const x = e.target.value; patch({ feature: f.code, blocked: x === 'blocked', ...(x === 'blocked' ? {} : { enabled: x === '' ? null : x === 'on' }) }) }}>
          <option value="">{t('feat.default')}</option><option value="on">{t('feat.on')}</option><option value="off">{t('feat.off')}</option><option value="blocked">{t('feat.why.blocked')}</option></select>}
      </div>} />
    </>}
  </Dialog>
}

export function PlatformFeatures() {
  const { t, i18n } = useTranslation()
  const lang = i18n.language
  const toast = useToast()
  const [tab, setTab] = useState<'activities' | 'industries' | 'features'>('activities')
  const defs = useFeatureDefs(), acts = useActivities(), inds = useIndustries()
  const [act, setAct] = useState<Activity | null>(null)
  const [ind, setInd] = useState<Industry | null>(null)
  const saved = () => { toast(t('common.saved')); setAct(null); setInd(null) }
  const { save, busy, error, reset } = useSave([['pactivities'], ['pindustries'], ['pfeatures']], saved)
  const indName = (c: string) => { const x = inds.data?.find((y) => y.code === c); return x ? nameOf(x, lang) : c }
  const defName = (c: string) => { const x = defs.data?.find((y) => y.code === c); return x ? nameOf(x, lang) : c }
  const newAct = (): Activity => ({ id: 0, industry: inds.data?.[0]?.code ?? '', code: '', name_ar: '', name_en: '', business_type: 'retail', pos_mode: 'touch', features: [], categories: [], units: ['pc'], regulated: false, is_active: true, sort: 100 })
  const submit = (base: string, x: { id: number }) => { const { id, ...body } = x; save({ path: id ? `${base}/${id}` : base, method: id ? 'PATCH' : 'POST', body }) }
  return <>
    <Head title={t('feat.platformTitle')} sub={t('feat.platformSub')}>
      {tab === 'activities' && <button className="btn primary" onClick={() => { reset(); setAct(newAct()) }}><Icon name="plus" />{t('feat.addActivity')}</button>}
      {tab === 'industries' && <button className="btn primary" onClick={() => { reset(); setInd({ id: 0, code: '', name_ar: '', name_en: '', is_active: true, sort: 100 }) }}><Icon name="plus" />{t('feat.addIndustry')}</button>}
    </Head>
    <div className="tabs">{(['activities', 'industries', 'features'] as const).map((x) => <button key={x} className={tab === x ? 'on' : ''} onClick={() => setTab(x)}>{t(`feat.tab.${x}`)}</button>)}</div>
    <ErrorText error={acts.error ?? inds.error ?? defs.error} />
    {tab === 'activities' && <div className="tw"><table><thead><tr><th>{t('feat.activity')}</th><th>{t('feat.industry')}</th><th>{t('feat.posMode')}</th><th>{t('feat.title')}</th><th>{t('org.status')}</th><th></th></tr></thead>
      <tbody>{acts.data?.map((a) => <tr key={a.id}><td><b>{nameOf(a, lang)}</b> {a.regulated && <span className="pill warn">{t('feat.regulated')}</span>}<div className="cap muted code">{a.code}</div></td>
        <td>{indName(a.industry)}</td><td>{t(`feat.mode.${a.pos_mode}`)}</td><td><bdi>{a.features.length}</bdi></td>
        <td><span className={`pill ${a.is_active ? 'good' : 'mute'}`}>{t(a.is_active ? 'common.active' : 'common.inactive')}</span></td>
        <td><button className="btn sm" onClick={() => { reset(); setAct(a) }}>{t('common.edit')}</button></td></tr>)}</tbody></table></div>}
    {tab === 'industries' && <div className="tw"><table><thead><tr><th>{t('feat.industry')}</th><th>{t('feat.tab.activities')}</th><th>{t('org.status')}</th><th></th></tr></thead>
      <tbody>{inds.data?.map((x) => <tr key={x.id}><td><b>{nameOf(x, lang)}</b><div className="cap muted code">{x.code}</div></td><td><bdi>{acts.data?.filter((a) => a.industry === x.code).length ?? 0}</bdi></td>
        <td><span className={`pill ${x.is_active ? 'good' : 'mute'}`}>{t(x.is_active ? 'common.active' : 'common.inactive')}</span></td>
        <td><button className="btn sm" onClick={() => { reset(); setInd(x) }}>{t('common.edit')}</button></td></tr>)}</tbody></table></div>}
    {tab === 'features' && <div className="tw"><table><thead><tr><th>{t('feat.feature')}</th><th>{t('feat.group')}</th><th>{t('feat.needs')}</th><th>{t('feat.live')}</th></tr></thead>
      <tbody>{defs.data?.map((f) => <tr key={f.id}><td><b>{nameOf(f, lang)}</b> {f.baseline && <span className="pill info">{t('feat.baseline')}</span>} {f.regulated && <span className="pill warn">{t('feat.regulated')}</span>}<div className="cap muted code">{f.code}</div></td>
        <td>{t(`feat.g.${f.group}`)}</td><td className="small">{f.requires.map(defName).join('، ') || '—'}</td>
        <td><input type="checkbox" className="sw" aria-label={nameOf(f, lang)} checked={f.is_active} disabled={busy}
          onChange={() => { if (!f.is_active || window.confirm(t('feat.confirmOff', { name: nameOf(f, lang) }))) save({ path: `/platform/features/${f.id}`, method: 'PATCH', body: { is_active: !f.is_active } }) }} /></td></tr>)}</tbody></table></div>}
    {!act && !ind && <ErrorText error={error} />}
    <Dialog open={!!act} wide title={act?.id ? nameOf(act, lang) : t('feat.addActivity')} onClose={() => setAct(null)} busy={busy} onSubmit={() => act && submit('/platform/activities', act)}>
      {act && <>
        <div className="two"><label className="field">{t('common.nameAr')}<input className="input" value={act.name_ar} onChange={(e) => setAct({ ...act, name_ar: e.target.value })} required /></label>
          <label className="field">{t('common.nameEn')}<input className="input" dir="ltr" value={act.name_en} onChange={(e) => setAct({ ...act, name_en: e.target.value })} required /></label></div>
        <div className="two"><label className="field">{t('org.code')}<input className="input" dir="ltr" pattern="[a-z0-9_\-]+" value={act.code} disabled={!!act.id} onChange={(e) => setAct({ ...act, code: e.target.value.toLowerCase() })} required /></label>
          <label className="field">{t('feat.industry')}<select className="input" value={act.industry} onChange={(e) => setAct({ ...act, industry: e.target.value })}>{inds.data?.map((x) => <option key={x.code} value={x.code}>{nameOf(x, lang)}</option>)}</select></label></div>
        <div className="two"><label className="field">{t('feat.posMode')}<select className="input" value={act.pos_mode} onChange={(e) => setAct({ ...act, pos_mode: e.target.value })}>{MODES.map((m) => <option key={m} value={m}>{t(`feat.mode.${m}`)}</option>)}</select></label>
          <label className="field">{t('feat.units')}<input className="input" dir="ltr" value={act.units.join(', ')} onChange={(e) => setAct({ ...act, units: e.target.value.split(',').map((x) => x.trim()).filter(Boolean) })} /></label></div>
        <label className="chk">{t('common.active')}<input type="checkbox" className="sw" checked={act.is_active} onChange={(e) => setAct({ ...act, is_active: e.target.checked })} /></label>
        <h3>{t('feat.defaults')}</h3>
        <FeaturePicker features={defs.data ?? []} value={act.features} onChange={(features) => setAct({ ...act, features })} />
        <ErrorText error={error} /></>}
    </Dialog>
    <Dialog open={!!ind} title={ind?.id ? nameOf(ind, lang) : t('feat.addIndustry')} onClose={() => setInd(null)} busy={busy} onSubmit={() => ind && submit('/platform/industries', ind)}>
      {ind && <>
        <div className="two"><label className="field">{t('common.nameAr')}<input className="input" value={ind.name_ar} onChange={(e) => setInd({ ...ind, name_ar: e.target.value })} required /></label>
          <label className="field">{t('common.nameEn')}<input className="input" dir="ltr" value={ind.name_en} onChange={(e) => setInd({ ...ind, name_en: e.target.value })} required /></label></div>
        <label className="field">{t('org.code')}<input className="input" dir="ltr" pattern="[a-z0-9_\-]+" value={ind.code} disabled={!!ind.id} onChange={(e) => setInd({ ...ind, code: e.target.value.toLowerCase() })} required /></label>
        <label className="chk">{t('common.active')}<input type="checkbox" className="sw" checked={ind.is_active} onChange={(e) => setInd({ ...ind, is_active: e.target.checked })} /></label>
        <ErrorText error={error} /></>}
    </Dialog>
  </>
}
