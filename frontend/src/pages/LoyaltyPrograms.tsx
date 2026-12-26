import { useQuery } from '@tanstack/react-query'
import QRCode from 'qrcode'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, type LoyaltySettings } from '../api/client'
import { useAuth } from '../auth'
import { link } from '../base'
import { ErrorText } from '../components/ErrorText'
import { useSave } from '../components/hooks'
import { Dialog, Head, Icon, useToast } from '../components/ui'

type Rules = { points_per_kd?: number; stamps_target?: number; reward_points?: number; reward?: string }
type Program = {
  id: number; kind: 'points' | 'stamp' | 'cashback' | 'tier'; name_ar: string; name_en: string; slug: string
  status: 'draft' | 'published' | 'archived'; rule_version: number; rules: Rules; is_active: boolean; join_path: string; members: number
}
type Member = {
  id: number; number: string; token: string; points_balance: number; stamps_balance: number; customer: { id: number; name: string; phone: string }
  ledger?: { type: string; points: number; stamps: number; reason: string; at: string }[]
}
type Form = { id?: number; live: boolean; kind: 'points' | 'stamp'; name_ar: string; name_en: string; slug: string; per_kd: string; target: string; reward: string; reward_points: string; rules: Rules }

const BLANK: Form = { live: false, kind: 'stamp', name_ar: '', name_en: '', slug: '', per_kd: '10', target: '6', reward: '', reward_points: '100', rules: {} }
const digits = (v: string) => v.replace(/\D/g, '')

/** Rewards programs: stamp cards and points. The owner switches them on, publishes a program and shares its join link or QR. */
export default function LoyaltyPrograms() {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { can } = useAuth()
  const toast = useToast()
  const settings = useQuery({ queryKey: ['loyalty-settings'], queryFn: () => api<LoyaltySettings>('/loyalty/settings') })
  const on = !!settings.data?.rewards_enabled
  const programs = useQuery({ queryKey: ['loyalty-programs'], enabled: on, queryFn: () => api<Program[]>('/loyalty/programs') })
  const keys = [['loyalty-programs'], ['loyalty-settings']]
  const [form, setForm] = useState<Form | null>(null)
  const [qr, setQr] = useState<Program | null>(null)
  const [members, setMembers] = useState<Program | null>(null)
  const flip = useSave<LoyaltySettings>([['loyalty-settings']], () => toast(t('common.saved')))
  const save = useSave<Program>(keys, () => { setForm(null); toast(t('common.saved')) })
  const act = useSave<Program>(keys, () => toast(t('common.saved')))
  const manage = can('loyalty.manage_programs')
  const pName = (p: Program) => (lang === 'en' && p.name_en ? p.name_en : p.name_ar)
  const url = (p: Program) => location.origin + link(p.join_path)
  const setOn = (v: boolean) => { if (v || confirm(t('loy2.offConfirm'))) flip.save({ path: '/loyalty/settings', method: 'PATCH', body: { rewards_enabled: v } }) }
  const copy = async (p: Program) => {
    try { await navigator.clipboard.writeText(url(p)); toast(t('loy2.linkCopied')) } catch { setQr(p) }   // the QR window shows the link to copy by hand
  }
  const submit = () => {
    const f = form!
    const rules: Rules = { ...f.rules, reward: f.reward.trim() }
    if (f.kind === 'points') { rules.points_per_kd = Number(f.per_kd); rules.reward_points = Number(f.reward_points) } else rules.stamps_target = Number(f.target)
    const body = { name_ar: f.name_ar.trim(), name_en: f.name_en.trim(), rules }
    save.save(f.id ? { path: `/loyalty/programs/${f.id}`, method: 'PATCH', body } : { path: '/loyalty/programs', method: 'POST', body: { ...body, kind: f.kind, slug: f.slug } })
  }
  const edit = (p: Program) => {
    save.reset()
    setForm({ id: p.id, live: p.status === 'published', kind: p.kind as Form['kind'], name_ar: p.name_ar, name_en: p.name_en, slug: p.slug, rules: p.rules, per_kd: String(p.rules.points_per_kd ?? ''),
      target: String(p.rules.stamps_target ?? ''), reward: p.rules.reward ?? '', reward_points: String(p.rules.reward_points ?? '') })
  }

  return (
    <>
      <Head title={t('loy2.title')} sub={t('loy2.sub')}>
        {on && can('marketing.manage') && <button className="btn" disabled={flip.busy} onClick={() => setOn(false)}>{t('loy2.turnOff')}</button>}
        {on && manage && <button className="btn primary" onClick={() => { save.reset(); setForm(BLANK) }}><Icon name="plus" />{t('loy2.newProgram')}</button>}
      </Head>
      <ErrorText error={settings.error ?? (on ? programs.error : null) ?? flip.error ?? act.error} />
      {(settings.isPending || (on && programs.isPending)) && <p className="muted">{t('common.loading')}</p>}

      {settings.data && !on && <div className="card" style={{ maxWidth: 560 }}>
        <h2>{t('loy2.offTitle')}</h2>
        <p className="small muted">{t('loy2.offText')}</p>
        {can('marketing.manage') ? <button className="btn primary" disabled={flip.busy} onClick={() => setOn(true)}>{t('loy2.turnOn')}</button>
          : <p className="small">{t('loy2.askOwner')}</p>}
      </div>}

      {on && programs.data?.length === 0 && <div className="card" style={{ maxWidth: 560 }}><h2>{t('loy2.noneTitle')}</h2><p className="small muted">{t('loy2.noneText')}</p></div>}
      {on && <div className="grid" style={{ gridTemplateColumns: 'repeat(auto-fill,minmax(min(100%,320px),1fr))', gap: 14 }}>
        {programs.data?.map((p) => {
          const live = p.status === 'published' && p.is_active
          return <div className="card" key={p.id}>
            <div className="row sb"><h2 style={{ margin: 0 }}>{pName(p)}</h2>
              <span className={`pill ${live ? 'good' : 'mute'}`}>{p.is_active ? t(`loy2.st.${p.status}`) : t('loy2.paused')}</span></div>
            <div className="small muted">{t(`loy2.k.${p.kind}`)} · {t('loy2.membersN', { n: p.members })}</div>
            <div className="small">{p.kind === 'stamp' ? t('loy2.ruleStamp', { n: p.rules.stamps_target ?? '—' }) : t('loy2.rulePoints', { n: p.rules.points_per_kd ?? '—' })}
              {p.rules.reward && <> · <b>{p.rules.reward}</b></>}</div>
            <div className="row" style={{ flexWrap: 'wrap', gap: 8, marginTop: 10 }}>
              {p.rule_version > 0 && <button className="btn sm" onClick={() => setMembers(p)}><Icon name="users" />{t('loy2.members')}</button>}
              {live && <button className="btn sm" onClick={() => copy(p)}><Icon name="link" />{t('loy2.copyLink')}</button>}
              {live && <button className="btn sm" onClick={() => setQr(p)}>{t('loy2.qr')}</button>}
              {manage && (p.kind === 'points' || p.kind === 'stamp') && <button className="btn sm" onClick={() => edit(p)}><Icon name="edit" />{t('common.edit')}</button>}
              {manage && p.status !== 'published' && <button className="btn sm primary" disabled={act.busy} onClick={() => act.save({ path: `/loyalty/programs/${p.id}/publish`, method: 'POST', body: {} })}>{t('loy2.publish')}</button>}
              {manage && p.status === 'published' && <button className="btn sm" disabled={act.busy}
                onClick={() => act.save({ path: `/loyalty/programs/${p.id}`, method: 'PATCH', body: { is_active: !p.is_active } })}>{p.is_active ? t('loy2.pause') : t('loy2.resume')}</button>}
            </div>
          </div>
        })}
      </div>}

      <Dialog open={!!form} title={form?.id ? t('common.edit') : t('loy2.newProgram')} onClose={() => setForm(null)} busy={save.busy} onSubmit={submit}>
        {form && <>
          {!form.id && <div className="seg">{(['stamp', 'points'] as const).map((k) => <button type="button" key={k} className={form.kind === k ? 'on' : ''} onClick={() => setForm({ ...form, kind: k })}>{t(`loy2.k.${k}`)}</button>)}</div>}
          <div className="small muted">{t(form.kind === 'stamp' ? 'loy2.howStamp' : 'loy2.howPoints')}</div>
          {form.live && <div className="small muted">{t('loy2.liveEdit')}</div>}
          <label className="field">{t('common.nameAr')}<input className="input" required maxLength={120} value={form.name_ar} onChange={(e) => setForm({ ...form, name_ar: e.target.value })} /></label>
          <label className="field">{t('common.nameEn')}<input className="input" dir="ltr" maxLength={120} value={form.name_en} onChange={(e) => setForm({ ...form, name_en: e.target.value })} /></label>
          {!form.id && <label className="field">{t('loy2.slug')}<input className="input" dir="ltr" required maxLength={60} placeholder="vip-card" value={form.slug}
            onChange={(e) => setForm({ ...form, slug: e.target.value.toLowerCase().replace(/[^a-z0-9-]/g, '-') })} /></label>}
          {form.kind === 'points'
            ? <><label className="field">{t('loy2.pointsPerKd')}<input className="input" dir="ltr" inputMode="numeric" required value={form.per_kd} onChange={(e) => setForm({ ...form, per_kd: digits(e.target.value) })} /></label>
              <label className="field">{t('loy2.rewardPoints')}<input className="input" dir="ltr" inputMode="numeric" required value={form.reward_points} onChange={(e) => setForm({ ...form, reward_points: digits(e.target.value) })} /></label></>
            : <label className="field">{t('loy2.stampsTarget')}<input className="input" dir="ltr" inputMode="numeric" required value={form.target} onChange={(e) => setForm({ ...form, target: digits(e.target.value) })} /></label>}
          <label className="field">{t('loy2.reward')}<input className="input" required maxLength={120} placeholder={t('loy2.rewardEx')} value={form.reward} onChange={(e) => setForm({ ...form, reward: e.target.value })} /></label>
          <ErrorText error={save.error} />
        </>}
      </Dialog>

      <Dialog open={!!qr} title={qr ? pName(qr) : ''} onClose={() => setQr(null)}>{qr && <Qr url={url(qr)} name={qr.slug} />}</Dialog>
      <Dialog open={!!members} wide title={members ? `${t('loy2.members')} · ${pName(members)}` : ''} onClose={() => setMembers(null)}>{members && <Members program={members} lang={lang} />}</Dialog>
    </>
  )
}

function Qr({ url, name }: { url: string; name: string }) {
  const { t } = useTranslation()
  const [src, setSrc] = useState('')
  useEffect(() => { QRCode.toDataURL(url, { width: 640, margin: 2 }).then(setSrc).catch(() => setSrc('')) }, [url])
  return <div style={{ textAlign: 'center' }}>
    {src && <img src={src} alt={t('loy2.qr')} style={{ width: 260, maxWidth: '100%' }} />}
    <p className="small muted">{t('loy2.qrHelp')}</p>
    <input className="input" dir="ltr" readOnly value={url} aria-label={t('loy2.enrollLink')} onFocus={(e) => e.target.select()} />
    {src && <a className="btn primary" style={{ marginTop: 10 }} href={src} download={`qassa-${name}.png`}><Icon name="download" />{t('loy2.qrSave')}</a>}
  </div>
}

function Members({ program, lang }: { program: Program; lang: 'ar' | 'en' }) {
  const { t } = useTranslation()
  const { can } = useAuth()
  const toast = useToast()
  const [q, setQ] = useState('')
  const [add, setAdd] = useState<{ phone: string; full_name: string } | null>(null)
  const [id, setId] = useState<number | null>(null)
  const [fix, setFix] = useState<{ sign: 1 | -1; n: string; reason: string } | null>(null)
  const list = useQuery({ queryKey: ['loyalty-members', program.id, q], queryFn: () => api<Member[]>(`/loyalty/memberships?program_id=${program.id}&q=${encodeURIComponent(q)}`) })
  const one = useQuery({ queryKey: ['loyalty-member', id], enabled: id !== null, queryFn: () => api<Member>(`/loyalty/memberships/${id}`) })
  const keys = [['loyalty-members'], ['loyalty-member'], ['loyalty-programs']]
  const enroll = useSave<Member>(keys, (m) => { setAdd(null); setId(m.id) })
  const move = useSave<Member>(keys, () => { setFix(null); toast(t('common.saved')) })
  const stamp = program.kind === 'stamp'
  const need = (stamp ? program.rules.stamps_target : program.rules.reward_points) ?? 0
  const bal = (m: Member) => (stamp ? m.stamps_balance : m.points_balance)
  const unit = stamp ? 'stamps' : 'points'
  const when = (iso: string) => new Date(iso).toLocaleDateString(lang === 'ar' ? 'ar-KW' : 'en-GB', { day: 'numeric', month: 'long', timeZone: 'Asia/Kuwait' })
  const m = one.data

  if (id !== null) return <>
    <button type="button" className="btn sm" onClick={() => { setId(null); setFix(null); move.reset() }}>{t('common.back')}</button>
    <ErrorText error={one.error} />
    {m && <>
      <div className="row sb"><div><h2 style={{ margin: 0 }}>{m.customer.name}</h2><bdi className="small muted">+{m.customer.phone}</bdi></div>
        <div style={{ textAlign: 'end' }}><b style={{ fontSize: 26 }}><bdi>{bal(m)}{need > 0 && ` / ${need}`}</bdi></b><div className="cap muted">{t(`loy2.${unit}`)}</div></div></div>
      {program.rules.reward && <div className="small">{t('loy2.reward')}: <b>{program.rules.reward}</b></div>}
      <div className="row" style={{ flexWrap: 'wrap', gap: 8 }}>
        {stamp && can('loyalty.earn_rewards') && <button type="button" className="btn primary" disabled={move.busy}
          onClick={() => move.save({ path: '/loyalty/earn', body: { membership_id: m.id, stamps: 1, reason: 'stamp' } })}><Icon name="plus" />{t('loy2.addStamp')}</button>}
        {need > 0 && can('loyalty.redeem_rewards') && <button type="button" className="btn" disabled={move.busy || bal(m) < need}
          onClick={() => { if (confirm(t('loy2.redeemConfirm', { n: need }))) move.save({ path: '/loyalty/redeem', body: { membership_id: m.id, [unit]: need, reason: 'reward' } }) }}>{t('loy2.redeem')}</button>}
        {can('loyalty.adjust_balance') && !fix && <button type="button" className="btn" onClick={() => { move.reset(); setFix({ sign: 1, n: '', reason: '' }) }}>{t('loy2.fix')}</button>}
        <button type="button" className="btn" onClick={() => navigator.clipboard?.writeText(location.origin + link(`/loyalty/card/${m.token}`)).then(() => toast(t('loy2.linkCopied')))}><Icon name="link" />{t('loy2.cardLink')}</button>
      </div>
      <div className="cap muted">{t('loy2.redeemNote')}</div>
      {fix && <div className="card">
        <div className="seg"><button type="button" className={fix.sign === 1 ? 'on' : ''} onClick={() => setFix({ ...fix, sign: 1 })}>{t('loy.add')}</button>
          <button type="button" className={fix.sign === -1 ? 'on' : ''} onClick={() => setFix({ ...fix, sign: -1 })}>{t('loy.deduct')}</button></div>
        <label className="field">{t(`loy2.${unit}`)}<input className="input" dir="ltr" inputMode="numeric" value={fix.n} onChange={(e) => setFix({ ...fix, n: digits(e.target.value) })} /></label>
        <label className="field">{t('loy.reason')}<input className="input" maxLength={200} value={fix.reason} onChange={(e) => setFix({ ...fix, reason: e.target.value })} /></label>
        <div className="row"><button type="button" className="btn primary" disabled={move.busy || !Number(fix.n) || !fix.reason.trim()}
          onClick={() => move.save({ path: '/loyalty/adjust', body: { membership_id: m.id, [`${unit}_delta`]: fix.sign * Number(fix.n), reason: fix.reason } })}>{t('common.save')}</button>
          <button type="button" className="btn" onClick={() => setFix(null)}>{t('common.cancel')}</button></div>
      </div>}
      <ErrorText error={move.error} />
      <div className="list">{m.ledger?.map((e, i) => { const v = stamp ? e.stamps : e.points; return <div className="li" key={i}>
        <div className="grow small">{t(`loy2.mv.${e.type}`, { defaultValue: t('loy2.mv.adjustment') })}<div className="cap muted">{when(e.at)}</div></div>
        <b style={v < 0 ? { color: 'var(--danger)' } : undefined}><bdi>{v > 0 ? '+' : ''}{v}</bdi></b></div> })}
        {m.ledger?.length === 0 && <div className="small muted">{t('common.empty')}</div>}</div>
    </>}
  </>

  return <>
    <div className="row"><input className="input grow" placeholder={t('loy2.search')} value={q} onChange={(e) => setQ(e.target.value)} />
      {can('loyalty.earn_rewards') && !add && <button type="button" className="btn primary" onClick={() => { enroll.reset(); setAdd({ phone: '', full_name: '' }) }}><Icon name="plus" />{t('loy2.addMember')}</button>}</div>
    {add && <div className="card">
      <label className="field">{t('loy2.phone')}<input className="input" dir="ltr" inputMode="tel" value={add.phone} onChange={(e) => setAdd({ ...add, phone: e.target.value })} /></label>
      <label className="field">{t('common.name')}<input className="input" maxLength={120} value={add.full_name} onChange={(e) => setAdd({ ...add, full_name: e.target.value })} /></label>
      <ErrorText error={enroll.error} />
      <div className="row"><button type="button" className="btn primary" disabled={enroll.busy || !add.phone.trim()} onClick={() => enroll.save({ path: '/loyalty/memberships', body: { program_id: program.id, ...add } })}>{t('common.save')}</button>
        <button type="button" className="btn" onClick={() => setAdd(null)}>{t('common.cancel')}</button></div>
    </div>}
    <ErrorText error={list.error} />
    <div className="list">{list.data?.map((x) => <button type="button" className="li btn ghost" key={x.id} style={{ justifyContent: 'flex-start', width: '100%' }} onClick={() => { move.reset(); setId(x.id) }}>
      <span className="grow" style={{ textAlign: 'start' }}><b>{x.customer.name}</b> <bdi className="cap muted">+{x.customer.phone}</bdi></span>
      {need > 0 && bal(x) >= need && <span className="pill good">{t('loy2.ready')}</span>}
      <b><bdi>{bal(x)}{stamp && need > 0 && ` / ${need}`}</bdi></b></button>)}
      {list.data?.length === 0 && <div className="small muted">{t('common.empty')}</div>}</div>
  </>
}
