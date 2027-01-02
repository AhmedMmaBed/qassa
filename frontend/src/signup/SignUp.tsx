import { useQuery } from '@tanstack/react-query'
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { api, ApiError, type LoginResult } from '../api/client'
import { ErrorText, LangToggle } from '../components/ErrorText'
import { Icon, useBizTheme } from '../components/ui'
import { Falcon, Kuw1Logo } from '../falcon'
import { BotCheck } from './BotCheck'
import { Preview } from './Preview'
import { load, loadForm, save, saveForm, stepOf, suggest, TOOL_ICON, type Draft, type Form, type Tool } from './steps'

type Act = { code: string; name_ar: string; name_en: string; group: string; group_ar: string; group_en: string; business_type: string; tools: Tool[] }
type Info = { open: boolean; trial_days: number; check: string; activities: Act[] }
type Sent = { token?: string; resend_after: number; expires_in: number; debug_code?: string }

const GROUP_ICON: Record<string, string> = { salons: 'sparkle', food: 'cart', fashion: 'tag', electronics: 'phone', beauty: 'gift', home: 'home', general: 'store', health: 'heart', wholesale: 'truck' }
const NAMES = ['type', 'details', 'tools', 'account', 'code', 'password']

/** An owner opens a trial company alone: the trade, names, tools, a WhatsApp code, a password, with a drawing of the result beside it.
 *  Everything that matters is decided by the server. */
export default function SignUp() {
  const { t, i18n } = useTranslation()
  useBizTheme('retail')
  const en = i18n.language === 'en'
  const info = useQuery({ queryKey: ['signup'], queryFn: () => api<Info>('/public/signup') })
  const [draft, setDraft] = useState<Draft | null>(load)
  const [f, setF] = useState<Form>(loadForm)
  const [at, setAt] = useState(0)                // the step before the code
  const [group, setGroup] = useState('')
  const [website, setWebsite] = useState('')
  const [agreed, setAgreed] = useState(false)
  const [show, setShow] = useState(false)
  const [named, setNamed] = useState(!!f.wanted_name && f.wanted_name !== suggest(f.business_name))      // they typed the address themselves
  const title = useRef<HTMLHeadingElement>(null)
  const [check, setCheck] = useState('')         // Cloudflare's answer; good for one try
  const [tries, setTries] = useState(0)
  const [code, setCode] = useState('')
  const [pw, setPw] = useState('')
  const [known, setKnown] = useState(false)
  const [hint, setHint] = useState('')
  const [wait, setWait] = useState(0)
  const [err, setErr] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)
  useEffect(() => { const l = new URLSearchParams(window.location.search).get('lang'); if ((l === 'ar' || l === 'en') && l !== i18n.language) i18n.changeLanguage(l) }, [])   // the language of the page they came from
  useEffect(() => { if (wait <= 0) return; const id = setTimeout(() => setWait(wait - 1), 1000); return () => clearTimeout(id) }, [wait])
  useEffect(() => saveForm(f), [f])
  useEffect(() => { document.title = `${t('su.title')} · KUW1` }, [t])

  const step = !draft ? at : draft.step === 'code' ? 4 : 5
  const first = useRef(true)
  useEffect(() => {      // a new step: its title is read out, and it starts at its top
    if (first.current) { first.current = false; return }
    title.current?.focus({ preventScroll: true })
    window.scrollTo({ top: 0 })
  }, [step, known])

  const go = (d: Draft | null) => { save(d); setDraft(d); setErr(null); if (!d) setAt(3) }
  const to = (n: number) => { setAt(n); setErr(null) }
  const run = (fn: () => Promise<void>) => async (e?: FormEvent) => {
    e?.preventDefault()
    if (busy) return
    setBusy(true); setErr(null)
    try { await fn() } catch (x) {
      if (x instanceof ApiError && x.code === 'signup_unknown') go(null)       // too old: start again
      if (x instanceof ApiError && x.code === 'signup_code_first' && draft) go({ ...draft, step: 'code' })
      if (x instanceof ApiError && x.code === 'signup_wait') setWait(Number(x.details.seconds) || 60)
      if (x instanceof ApiError && x.code === 'signup_has_account') setKnown(true)
      setErr(x)
    } finally { setBusy(false) }
  }
  const sent = (r: Sent) => { setWait(r.resend_after); setHint(r.debug_code ?? '') }
  const start = run(async () => {
    const r = await api<Sent>('/public/signup/start', { method: 'POST', body: { ...f, tools_off: f.tools_off.filter((x) => act?.tools.includes(x)), website, accept_terms: agreed, check, language: en ? 'en' : 'ar' } })
      .catch((x) => { setTries(tries + 1); if (x instanceof ApiError) setAt(stepOf(x.code, x.details.field)); throw x })
    go({ token: r.token!, phone: f.phone, step: 'code' }); setCode(''); sent(r)
  })
  const resend = run(async () => sent(await api<Sent>('/public/signup/resend', { method: 'POST', body: { token: draft!.token } })))
  const verify = run(async () => {
    const r = await api<{ has_account: boolean }>('/public/signup/verify', { method: 'POST', body: { token: draft!.token, code } })
    if (r.has_account) { setKnown(true); return }
    go({ ...draft!, step: 'password' })
  })
  const finish = run(async () => {
    await api('/public/signup/finish', { method: 'POST', body: { token: draft!.token, password: pw } })
    save(null); saveForm(null)
    // signed in like any day after this one; if that does not work, the sign-in page takes over
    await api<LoginResult>('/auth/login', { method: 'POST', body: { email: draft!.phone, password: pw } }).then((r) => window.location.assign('mfa' in r ? '/login' : '/'), () => window.location.assign('/login'))
  })
  const set = (k: Exclude<keyof Form, 'tools_off'>) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value })
  const acts = info.data?.activities ?? []
  const act = acts.find((a) => a.code === f.activity)
  const groups = [...new Map(acts.map((a) => [a.group, a])).values()]
  const shown = group || act?.group || ''
  const inGroup = acts.filter((a) => a.group === shown)
  const nameOf = (a: Act) => (en ? a.name_en : a.name_ar)
  const pickGroup = (g: string) => {
    const only = acts.filter((a) => a.group === g)
    setGroup(g)
    if (act?.group !== g) setF({ ...f, activity: only.length === 1 ? only[0].code : '', tools_off: [] })
  }
  const next = (n: number) => (e: FormEvent) => { e.preventDefault(); to(n) }
  const head = (h: string, sub: ReactNode) => <div><h1 ref={title} tabIndex={-1}>{h}</h1><div className="muted">{sub}</div></div>
  const foot = (main: ReactNode, back?: () => void, label = t('su.back')) => <div className="su-foot">{back ? <button type="button" className="btn" onClick={back} disabled={busy}>{label}</button> : <span />}{main}</div>
  const plain = info.isPending || info.isError || !info.data.open || known
  const body = info.isPending ? <div className="muted">{t('common.loading')}</div>
    : info.isError ? <><ErrorText error={info.error} /><button className="btn" onClick={() => info.refetch()}>{t('common.retry')}</button></>
    : !info.data.open ? <><Falcon pose="support" />{head(t('su.closedTitle'), t('su.closed'))}<a className="btn primary lg" href={en ? '/en/demo' : '/ar/demo'}>{t('su.ask')}</a></>
    : known ? <><Falcon />{head(t('su.knownTitle'), t('su.known'))}<a className="btn primary lg" href="/login">{t('auth.submit')}</a>
      <button className="btn ghost" onClick={() => { setKnown(false); go(null) }}>{t('su.otherPhone')}</button></>
    : step === 0 ? <form onSubmit={next(1)}>
      {head(t('su.typeTitle'), t('su.typeSub'))}
      <div className="su-cards" role="group" aria-label={t('su.typeTitle')}>{groups.map((g) => <button key={g.group} type="button" className={shown === g.group ? 'on' : ''} aria-pressed={shown === g.group} onClick={() => pickGroup(g.group)}>
        <Icon name={GROUP_ICON[g.group] ?? 'store'} />{en ? g.group_en : g.group_ar}</button>)}</div>
      {inGroup.length > 0 && <fieldset className="su-acts"><legend>{t('su.typeWhich')}</legend><div className="chips">{inGroup.map((a) => <label key={a.code}>
        <input type="radio" name="activity" required checked={f.activity === a.code} onChange={() => setF({ ...f, activity: a.code, tools_off: [] })} />{nameOf(a)}</label>)}</div></fieldset>}
      <ErrorText error={err} />
      {foot(<button className="btn primary" disabled={!act}>{t('su.next')}</button>)}
      <div className="small muted have">{t('su.have')} <a href="/login">{t('auth.submit')}</a></div>
    </form>
    : step === 1 ? <form onSubmit={next(2)}>
      {head(t('su.detailsTitle'), t('su.detailsSub'))}
      <label className="field">{t('su.business')}<input className="input" autoComplete="organization" maxLength={120} placeholder={t('su.businessEg')} value={f.business_name}
        onChange={(e) => setF({ ...f, business_name: e.target.value, wanted_name: named ? f.wanted_name : suggest(e.target.value) })} required /></label>
      <label className="field">{t('su.branch')}<input className="input" maxLength={120} placeholder={t('su.pv.branch')} value={f.branch_name} onChange={set('branch_name')} /></label>
      <label className="field">{t('su.address')}<input className="input" dir="ltr" maxLength={40} pattern="[a-zA-Z0-9][a-zA-Z0-9\-]{1,38}[a-zA-Z0-9]" placeholder="my-shop" value={f.wanted_name} onChange={(e) => { setNamed(true); set('wanted_name')(e) }} />
        <span className="cap">{t('su.addressHelp')}</span></label>
      <div className="notice info"><Icon name="bank" />{t('su.currency')}</div>
      <ErrorText error={err} />
      {foot(<button className="btn primary">{t('su.next')}</button>, () => to(0))}
    </form>
    : step === 2 ? <form onSubmit={next(3)}>
      {head(t('su.toolsTitle'), t('su.toolsSub'))}
      <div className="su-tools">{(act?.tools ?? []).map((x) => <label key={x}><Icon name={TOOL_ICON[x]} /><span><b>{t(`su.tool.${x}`)}</b><small>{t(`su.toolHelp.${x}`)}</small></span>
        <input type="checkbox" role="switch" checked={!f.tools_off.includes(x)} onChange={(e) => setF({ ...f, tools_off: e.target.checked ? f.tools_off.filter((y) => y !== x) : [...f.tools_off, x] })} /></label>)}</div>
      <div className="small muted">{t(act?.business_type === 'retail' ? 'su.alwaysShop' : 'su.alwaysSalon')}</div>
      {foot(<button className="btn primary">{t('su.next')}</button>, () => to(1))}
    </form>
    : step === 3 ? <form onSubmit={start}>
      {head(t('su.accountTitle'), t('su.sub', { n: info.data.trial_days }))}
      <label className="field">{t('su.name')}<input className="input" autoComplete="name" maxLength={120} value={f.full_name} onChange={set('full_name')} required /></label>
      <label className="field">{t('su.phone')}<input className="input" type="tel" dir="ltr" autoComplete="tel-national" inputMode="tel" placeholder="5xxxxxxx" maxLength={20} value={f.phone} onChange={set('phone')} required />
        <span className="cap">{t('su.phoneHelp')}</span></label>
      <label className="field">{t('su.email')}<input className="input" type="email" dir="ltr" autoComplete="email" value={f.email} onChange={set('email')} /></label>
      <input name="website" value={website} onChange={(e) => setWebsite(e.target.value)} tabIndex={-1} autoComplete="off" aria-hidden="true" style={{ position: 'absolute', width: 1, height: 1, opacity: 0, pointerEvents: 'none' }} />
      <label className="row small" style={{ alignItems: 'flex-start', flexWrap: 'nowrap' }}><input type="checkbox" checked={agreed} onChange={(e) => setAgreed(e.target.checked)} required />
        <span>{t('su.agree')} <a href={en ? '/en/trial-terms' : '/ar/trial-terms'} target="_blank" rel="noreferrer">{t('su.terms')}</a> {t('su.and')} <a href="/privacy" target="_blank" rel="noreferrer">{t('su.privacy')}</a></span></label>
      {info.data.check && <BotCheck key={tries} siteKey={info.data.check} lang={en ? 'en' : 'ar'} onToken={setCheck} />}
      <ErrorText error={err} />
      {foot(<button className="btn primary" disabled={busy || (!!info.data.check && !check)}><Icon name="whatsapp" />{t('su.send')}</button>, () => to(2))}
    </form>
    : step === 4 ? <form onSubmit={verify}>
      {head(t('su.codeTitle'), <>{t('su.codeSub')} <bdi dir="ltr">{draft!.phone}</bdi></>)}
      {hint && <div className="notice">{t('auth.testCode', { code: hint })}</div>}
      <label className="field">{t('auth.mfaCode')}<input className="input su-code" inputMode="numeric" dir="ltr" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} value={code} onChange={(e) => setCode(e.target.value)} required /></label>
      <ErrorText error={err} />
      <div><button type="button" className="btn sm" disabled={busy || wait > 0} onClick={() => resend()}>{wait > 0 ? t('su.resendIn', { n: wait }) : t('auth.resend')}</button></div>
      {foot(<button className="btn primary" disabled={busy}>{t('auth.verify')}</button>, () => go(null), t('su.changePhone'))}
    </form>
    : <form onSubmit={finish}>
      {head(t('su.pwTitle'), t('su.pwSub'))}
      <input type="text" name="username" autoComplete="username" value={draft!.phone} readOnly hidden />
      <label className="field">{t('auth.password')}<input className="input" type={show ? 'text' : 'password'} dir="ltr" autoComplete="new-password" minLength={10} maxLength={128} value={pw} onChange={(e) => setPw(e.target.value)} required /></label>
      <label className="row small"><input type="checkbox" checked={show} onChange={(e) => setShow(e.target.checked)} />{t('su.pwShow')}</label>
      <div className="notice info"><Icon name="info" />{t('su.training')}</div>
      <ErrorText error={err} />
      {foot(<button className="btn primary" disabled={busy}>{t('su.open')}</button>)}
    </form>
  const preview = <Preview form={f} type={act?.business_type ?? (shown === 'salons' ? 'women' : '')} activity={act ? nameOf(act) : ''} tools={act?.tools ?? []} />
  return <div className="su">
    <header><a href={en ? '/en' : '/'} aria-label="KUW1"><Kuw1Logo /></a><div className="row"><LangToggle className="btn sm" /><a className="btn sm" href="/login">{t('auth.submit')}</a></div></header>
    {plain ? <main className="su-one"><div className="card">{body}</div></main> : <main>
      <div className="su-steps"><div className="row sb"><b>{t('su.title')}</b><span className="small">{t('su.step', { n: step + 1, of: NAMES.length })} · {t(`su.at.${NAMES[step]}`)}</span></div>
        <div className="bar" role="progressbar" aria-valuemin={1} aria-valuemax={NAMES.length} aria-valuenow={step + 1} aria-label={t('su.title')}>{NAMES.map((n, i) => <i key={n} className={i <= step ? 'on' : ''} />)}</div></div>
      <div className="su-two"><div className="card">{body}</div>
        <div className="su-side">{preview}</div>
        <details className="su-peek"><summary><Icon name="eye" />{t('su.pv.open')}</summary>{preview}</details></div>
    </main>}
  </div>
}
