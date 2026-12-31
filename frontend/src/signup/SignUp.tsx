import { useQuery } from '@tanstack/react-query'
import { useEffect, useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { api, ApiError, type LoginResult } from '../api/client'
import { ErrorText, LangToggle } from '../components/ErrorText'
import { Icon, useBizTheme } from '../components/ui'
import { Kuw1Logo } from '../falcon'
import { BotCheck } from './BotCheck'
import { load, save, suggest, type Draft } from './steps'

type Act = { code: string; name_ar: string; name_en: string; group_ar: string; group_en: string }
type Info = { open: boolean; trial_days: number; check: string; activities: Act[] }
type Sent = { token?: string; resend_after: number; expires_in: number; debug_code?: string }

/** An owner opens a trial company alone: details, a WhatsApp code, a password. Everything that matters is decided by the server. */
export default function SignUp() {
  const { t, i18n } = useTranslation()
  useBizTheme('retail')
  const en = i18n.language === 'en'
  const info = useQuery({ queryKey: ['signup'], queryFn: () => api<Info>('/public/signup') })
  const [draft, setDraft] = useState<Draft | null>(load)
  const [f, setF] = useState({ full_name: '', business_name: '', phone: '', activity: '', email: '', wanted_name: '', website: '', accept_terms: false })
  const [named, setNamed] = useState(false)      // they typed the address themselves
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
  useEffect(() => { document.title = `${t('su.title')} · KUW1` }, [t])

  const go = (d: Draft | null) => { save(d); setDraft(d); setErr(null) }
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
    const r = await api<Sent>('/public/signup/start', { method: 'POST', body: { ...f, check, language: en ? 'en' : 'ar' } }).catch((x) => { setTries(tries + 1); throw x })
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
    save(null)
    // signed in like any day after this one; if that does not work, the sign-in page takes over
    await api<LoginResult>('/auth/login', { method: 'POST', body: { email: draft!.phone, password: pw } }).then((r) => window.location.assign('mfa' in r ? '/login' : '/'), () => window.location.assign('/login'))
  })
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value })
  const groups = [...new Set((info.data?.activities ?? []).map((a) => (en ? a.group_en : a.group_ar)))]
  const step = !draft ? 1 : draft.step === 'code' ? 2 : 3
  const form = { display: 'flex', flexDirection: 'column', gap: 14 } as const
  return (
    <div className="login stage"><a href={en ? '/en' : '/'} aria-label="KUW1"><Kuw1Logo /></a><main className="card" style={{ width: 'min(460px, 100%)' }}>
      <div className="row sb"><span className="small muted">{info.data?.open && !known && t('su.step', { n: step })}</span><LangToggle className="btn sm" /></div>
      {info.isPending ? <div className="muted">{t('common.loading')}</div>
        : info.isError ? <><ErrorText error={info.error} /><button className="btn" onClick={() => info.refetch()}>{t('common.retry')}</button></>
        : !info.data.open ? <><h1>{t('su.closedTitle')}</h1><p className="muted">{t('su.closed')}</p><a className="btn primary lg" href={en ? '/en/demo' : '/ar/demo'}>{t('su.ask')}</a></>
        : known ? <><h1>{t('su.knownTitle')}</h1><p className="muted">{t('su.known')}</p><a className="btn primary lg" href="/login">{t('auth.submit')}</a>
          <button className="btn ghost" onClick={() => { setKnown(false); go(null) }}>{t('su.otherPhone')}</button></>
        : step === 1 ? <form onSubmit={start} style={form}>
          <div><h1>{t('su.title')}</h1><div className="small muted">{t('su.sub', { n: info.data.trial_days })}</div></div>
          <label className="field">{t('su.name')}<input className="input" autoComplete="name" maxLength={120} value={f.full_name} onChange={set('full_name')} required /></label>
          <label className="field">{t('su.business')}<input className="input" autoComplete="organization" maxLength={120} value={f.business_name}
            onChange={(e) => setF({ ...f, business_name: e.target.value, wanted_name: named ? f.wanted_name : suggest(e.target.value) })} required /></label>
          <label className="field">{t('su.activity')}<select className="input" value={f.activity} onChange={set('activity')} required>
            <option value="">{t('su.pick')}</option>
            {groups.map((g) => <optgroup key={g} label={g}>{info.data.activities.filter((a) => (en ? a.group_en : a.group_ar) === g).map((a) => <option key={a.code} value={a.code}>{en ? a.name_en : a.name_ar}</option>)}</optgroup>)}
          </select></label>
          <label className="field">{t('su.phone')}<input className="input" type="tel" dir="ltr" autoComplete="tel-national" inputMode="tel" placeholder="5xxxxxxx" maxLength={20} value={f.phone} onChange={set('phone')} required /></label>
          <div className="cap muted">{t('su.phoneHelp')}</div>
          <label className="field">{t('su.email')}<input className="input" type="email" dir="ltr" autoComplete="email" value={f.email} onChange={set('email')} /></label>
          <label className="field">{t('su.address')}<input className="input" dir="ltr" maxLength={40} pattern="[a-zA-Z0-9][a-zA-Z0-9\-]{1,38}[a-zA-Z0-9]" placeholder="my-shop" value={f.wanted_name} onChange={(e) => { setNamed(true); set('wanted_name')(e) }} /></label>
          <div className="cap muted">{t('su.addressHelp')}</div>
          <input name="website" value={f.website} onChange={set('website')} tabIndex={-1} autoComplete="off" aria-hidden="true" style={{ position: 'absolute', width: 1, height: 1, opacity: 0, pointerEvents: 'none' }} />
          <label className="row small" style={{ alignItems: 'flex-start', flexWrap: 'nowrap' }}><input type="checkbox" checked={f.accept_terms} onChange={(e) => setF({ ...f, accept_terms: e.target.checked })} required />
            <span>{t('su.agree')} <a href={en ? '/en/trial-terms' : '/ar/trial-terms'} target="_blank" rel="noreferrer">{t('su.terms')}</a> {t('su.and')} <a href="/privacy" target="_blank" rel="noreferrer">{t('su.privacy')}</a></span></label>
          {info.data.check && <BotCheck key={tries} siteKey={info.data.check} lang={en ? 'en' : 'ar'} onToken={setCheck} />}
          <ErrorText error={err} />
          <button className="btn primary lg" disabled={busy || (!!info.data.check && !check)}>{t('su.send')}</button>
          <div className="small muted" style={{ textAlign: 'center' }}>{t('su.have')} <a href="/login">{t('auth.submit')}</a></div>
        </form>
        : step === 2 ? <form onSubmit={verify} style={form}>
          <div><h1>{t('su.codeTitle')}</h1><div className="small muted">{t('su.codeSub')} <bdi dir="ltr">{draft!.phone}</bdi></div></div>
          {hint && <div className="notice">{t('auth.testCode', { code: hint })}</div>}
          <label className="field">{t('auth.mfaCode')}<input className="input" inputMode="numeric" dir="ltr" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} value={code} onChange={(e) => setCode(e.target.value)} required autoFocus /></label>
          <ErrorText error={err} />
          <button className="btn primary lg" disabled={busy}>{t('auth.verify')}</button>
          <div className="row sb"><button type="button" className="btn sm" disabled={busy || wait > 0} onClick={() => resend()}>{wait > 0 ? t('su.resendIn', { n: wait }) : t('auth.resend')}</button>
            <button type="button" className="btn sm ghost" onClick={() => go(null)}>{t('su.changePhone')}</button></div>
        </form>
        : <form onSubmit={finish} style={form}>
          <div><h1>{t('su.pwTitle')}</h1><div className="small muted">{t('su.pwSub')}</div></div>
          <input type="text" name="username" autoComplete="username" value={draft!.phone} readOnly hidden />
          <label className="field">{t('auth.password')}<input className="input" type="password" dir="ltr" autoComplete="new-password" minLength={10} maxLength={128} value={pw} onChange={(e) => setPw(e.target.value)} required autoFocus /></label>
          <div className="notice info"><Icon name="info" />{t('su.training')}</div>
          <ErrorText error={err} />
          <button className="btn primary lg" disabled={busy}>{t('su.open')}</button>
        </form>}
    </main></div>
  )
}
