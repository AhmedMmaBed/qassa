import { link } from '../base'
import { useEffect, useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import { useAuth } from '../auth'
import { ErrorText, LangToggle } from '../components/ErrorText'
import { useBizTheme } from '../components/ui'
import { Kuw1Logo } from '../falcon'
import Login from './Login'

type JoinInfo = { company: string; email: string; role_name: { ar: string; en: string }; needs: 'signin' | 'password' | 'other' }

export default function SetPassword() {
  const join = new URLSearchParams(window.location.search).get('join')
  return join ? <JoinCompany token={join} /> : <ChoosePassword />
}

/** Someone who already has an account accepts another company's invitation, and chooses a password nobody else knows. */
function JoinCompany({ token }: { token: string }) {
  const { t, i18n } = useTranslation()
  const { me, logout } = useAuth()
  useBizTheme('retail')
  const [info, setInfo] = useState<JoinInfo | null>(null)
  const [signIn, setSignIn] = useState(false)
  const [f, setF] = useState({ current: '', password: '', again: '', phone: '' })
  const [err, setErr] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)
  const [done, setDone] = useState(false)
  useEffect(() => { api<JoinInfo>('/auth/join/info', { method: 'POST', body: { token } }).then(setInfo).catch(setErr) }, [token])
  const account = info?.needs === 'signin'
  const mine = !!me && me.email === info?.email
  if (account && signIn && !me) return <Login />
  const submit = async (e: FormEvent) => {
    e.preventDefault(); setErr(null)
    if (f.password !== f.again) { setErr({ code: 'password_mismatch' }); return }
    setBusy(true)
    try { await api('/auth/join', { method: 'POST', body: { token, current: f.current, password: f.password, phone: f.phone } }); setDone(true) }
    catch (x) { setErr(x) } finally { setBusy(false) }
  }
  const field = (key: keyof typeof f, label: string, more: object) => <label className="field">{label}<input className="input" dir="ltr" value={f[key]} onChange={(e) => setF({ ...f, [key]: e.target.value })} {...more} /></label>
  return (
    <div className="login stage"><Kuw1Logo /><div className="card">
      <div style={{ alignSelf: 'flex-end' }}><LangToggle className="btn sm" /></div>
      {done ? <><h1>{t('pw.joinDone', { company: info?.company })}</h1><div className="small muted">{t('pw.doneSub')}</div>
        <a className="btn primary lg" href={link('/login')}>{t('auth.submit')}</a></>
        : !info ? <ErrorText error={err} /> : <>
          <div><h1>{t('pw.joinTitle', { company: info.company })}</h1>
            <div className="small muted">{t('pw.joinSub', { role: i18n.language === 'en' ? info.role_name.en : info.role_name.ar })} <bdi dir="ltr">{info.email}</bdi></div></div>
          {info.needs === 'other' ? <div className="notice">{t('errors.join_other_first')}</div>
            : account && !me ? <><div className="notice info">{t('pw.joinSignIn')}</div><button className="btn primary lg" onClick={() => setSignIn(true)}>{t('auth.submit')}</button></>
            : account && !mine ? <><div className="notice">{t('pw.joinOther', { email: me!.email })}</div><button className="btn lg" onClick={logout}>{t('common.logout')}</button></>
            : <form onSubmit={submit} style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
              <div className="notice info">{t('pw.joinWhy')}</div>
              {account && field('current', t('pw.current'), { type: 'password', autoComplete: 'current-password', required: true })}
              {field('password', t('pw.resetTitle'), { type: 'password', autoComplete: 'new-password', minLength: 10, required: true })}
              {field('again', t('pw.repeat'), { type: 'password', autoComplete: 'new-password', required: true })}
              {field('phone', t('pw.phone'), { inputMode: 'tel', placeholder: '5xxxxxxx' })}
              <small className="muted">{t('pw.phoneHelp')}</small>
              {(err as { code?: string } | null)?.code === 'password_mismatch' ? <div className="notice bad">{t('pw.mismatch')}</div> : <ErrorText error={err} />}
              <button className="btn primary lg" disabled={busy}>{t('pw.joinAccept')}</button>
            </form>}
        </>}
    </div></div>
  )
}

/** Invitation acceptance / password reset, opened from the link (uid + token). */
function ChoosePassword() {
  const { t } = useTranslation()
  useBizTheme('retail')
  const p = new URLSearchParams(window.location.search)
  const [pw, setPw] = useState('')
  const [pw2, setPw2] = useState('')
  const [err, setErr] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)
  const [done, setDone] = useState(false)
  const submit = async (e: FormEvent) => {
    e.preventDefault(); setErr(null)
    if (pw !== pw2) { setErr({ code: 'password_mismatch' }); return }
    setBusy(true)
    try { await api('/auth/password/set', { method: 'POST', body: { uid: p.get('uid'), token: p.get('token'), password: pw } }); setDone(true) }
    catch (x) { setErr(x) } finally { setBusy(false) }
  }
  return (
    <div className="login stage"><Kuw1Logo /><div className="card">
      <div style={{ alignSelf: 'flex-end' }}><LangToggle className="btn sm" /></div>
      {done ? <>
        <h1>{t('pw.doneTitle')}</h1><div className="small muted">{t('pw.doneSub')}</div>
        <a className="btn primary lg" href={link('/login')}>{t('auth.submit')}</a>
      </> : <form onSubmit={submit} style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
        <div><h1>{t(p.get('p') === 'reset' ? 'pw.resetTitle' : 'pw.inviteTitle')}</h1><div className="small muted">{t('pw.rules')}</div></div>
        <label className="field">{t('pw.new')}<input className="input" type="password" dir="ltr" autoComplete="new-password" minLength={10} value={pw} onChange={(e) => setPw(e.target.value)} required /></label>
        <label className="field">{t('pw.repeat')}<input className="input" type="password" dir="ltr" autoComplete="new-password" value={pw2} onChange={(e) => setPw2(e.target.value)} required /></label>
        {err && (err as { code?: string }).code === 'password_mismatch' ? <div className="notice bad">{t('pw.mismatch')}</div> : <ErrorText error={err} />}
        <button className="btn primary lg" disabled={busy}>{t('common.save')}</button>
      </form>}
    </div></div>
  )
}
