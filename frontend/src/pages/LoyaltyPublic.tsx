import { useEffect, useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { api, ApiError } from '../api/client'
import { here, link } from '../base'
import { ErrorText, LangToggle } from '../components/ErrorText'
import { Logo } from '../components/ui'
import { setShopWords } from '../i18n/words'

type Rules = { points_per_kd?: number | null; stamps_target?: number | null; reward_points?: number | null; reward?: string | null }
type Info = { merchant: string; retail?: boolean; kind: string; name_ar: string; name_en: string; rules_public: Rules }
type Card = { merchant: string; retail?: boolean; program: string; name_en: string; kind: string; rules_public: Rules; number: string; status: string; points_balance: number; stamps_balance: number
  recent: { type: string; points: number; stamps: number; at: string }[] }

const Shell = ({ merchant, sub, children }: { merchant?: string; sub?: string; children: React.ReactNode }) => {
  const { t } = useTranslation()
  return <div className="login"><div className="card"><div className="row sb"><Logo biz="kids" title={merchant || t('app.name')} sub={sub || ''} /><LangToggle className="btn sm" /></div>{children}</div></div>
}

/** What a visitor reads when the page cannot go on: they cannot fix the salon's WhatsApp, and a missing page is a stopped program. */
function Problem({ error }: { error: unknown }) {
  const { t } = useTranslation()
  if (!(error instanceof ApiError)) return null
  if (error.status === 404) return <p className="err" role="alert">{t('loyPub.gone')}</p>
  if (error.code.startsWith('whatsapp') || error.code === 'training_no_messages') return <p className="err" role="alert">{t('loyPub.noWa')}</p>
  return <ErrorText error={error} />
}

function Terms({ kind, r }: { kind: string; r: Rules }) {
  const { t } = useTranslation()
  return <div className="notice"><div>
    {kind === 'stamp' && r.stamps_target ? <div>{t('loyPub.stampRule', { n: r.stamps_target })}</div> : null}
    {kind === 'points' && r.points_per_kd ? <div>{t('loyPub.pointsRule', { n: r.points_per_kd })}</div> : null}
    {kind === 'points' && r.reward_points ? <div>{t('loyPub.rewardAt', { n: r.reward_points })}</div> : null}
    {r.reward && <b>🎁 {r.reward}</b>}</div></div>
}

/** /loyalty/join/<salon>/<program>: name and phone, then the WhatsApp code, then the customer's card. */
export function LoyaltyJoin() {
  const { t, i18n } = useTranslation()
  const lang = i18n.language === 'en' ? 'en' : 'ar'
  const [, , , salon = '', program = ''] = here().split('/')
  const path = `/public/loyalty/${encodeURIComponent(salon)}/${encodeURIComponent(program)}`
  const [info, setInfo] = useState<Info | null>(null)
  const [f, setF] = useState({ full_name: '', phone: '', code: '', accept_terms: false, marketing_opt_in: false })
  const [sent, setSent] = useState('')   // the phone the code went to
  const [err, setErr] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)
  useEffect(() => { api<Info>(path).then(setInfo, setErr) }, [path])
  const run = async (fn: () => Promise<void>) => { setBusy(true); setErr(null); try { await fn() } catch (x) { setErr(x) } finally { setBusy(false) } }
  const askCode = () => run(async () => {
    const r = await api<{ debug_code?: string }>(`${path}/code`, { method: 'POST', body: { phone: f.phone, lang } })
    setSent(f.phone); setF((v) => ({ ...v, code: r.debug_code ?? '' }))
  })
  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (!sent) { askCode(); return }
    run(async () => { const r = await api<{ token: string }>(`${path}/join`, { method: 'POST', body: f }); window.location.assign(link(`/loyalty/card/${r.token}`)) })
  }
  if (!info) return <Shell>{err ? <Problem error={err} /> : <p className="muted">{t('common.loading')}</p>}</Shell>
  setShopWords(!!info.retail)
  const name = lang === 'en' && info.name_en ? info.name_en : info.name_ar
  return <Shell merchant={info.merchant} sub={name}>
    <h1>{t('loyPub.title')}</h1>
    <Terms kind={info.kind} r={info.rules_public} />
    <form onSubmit={submit}>
      {!sent ? <>
        <label className="field">{t('common.name')}<input className="input" required maxLength={120} autoComplete="name" value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} /></label>
        <label className="field">{t('loyPub.phone')}<input className="input" dir="ltr" required type="tel" inputMode="tel" autoComplete="tel" placeholder="5xxxxxxx" value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} /></label>
        <label className="row small" style={{ flexWrap: 'nowrap', alignItems: 'flex-start', marginTop: 8 }}><input type="checkbox" required checked={f.accept_terms} onChange={(e) => setF({ ...f, accept_terms: e.target.checked })} /><span>{t('loyPub.accept')} <a href="/privacy" target="_blank" rel="noreferrer">{t('loyPub.privacy')}</a></span></label>
        <label className="row small" style={{ flexWrap: 'nowrap', alignItems: 'flex-start', marginTop: 8 }}><input type="checkbox" checked={f.marketing_opt_in} onChange={(e) => setF({ ...f, marketing_opt_in: e.target.checked })} /><span>{t('loyPub.offers')}</span></label>
      </> : <>
        <p className="small">{t('loyPub.sent')} <bdi>{sent}</bdi></p>
        <label className="field">{t('loyPub.code')}<input className="input" dir="ltr" required inputMode="numeric" autoComplete="one-time-code" maxLength={6} autoFocus value={f.code} onChange={(e) => setF({ ...f, code: e.target.value.replace(/\D/g, '') })} /></label>
      </>}
      <Problem error={err} />
      <button className="btn primary lg" style={{ width: '100%', marginTop: 12 }} disabled={busy}>{t(sent ? 'loyPub.open' : 'loyPub.next')}</button>
      {sent && <div className="row sb" style={{ marginTop: 10 }}><button type="button" className="btn ghost sm" disabled={busy} onClick={() => { setSent(''); setErr(null) }}>{t('loyPub.otherPhone')}</button>
        <button type="button" className="btn ghost sm" disabled={busy} onClick={askCode}>{t('loyPub.resend')}</button></div>}
    </form>
  </Shell>
}

/** /loyalty/card/<token>: the customer's card. Balances only, no name or phone. */
export function LoyaltyCard() {
  const { t, i18n } = useTranslation()
  const token = here().split('/')[3] || ''
  const [c, setC] = useState<Card | null>(null)
  const [err, setErr] = useState<unknown>(null)
  useEffect(() => {
    const load = () => { api<Card>(`/public/loyalty/card/${encodeURIComponent(token)}`).then((x) => { setC(x); setErr(null) }, setErr) }
    const seen = () => { if (document.visibilityState === 'visible') load() }   // the customer reopens the page after a visit
    load()
    document.addEventListener('visibilitychange', seen)
    return () => document.removeEventListener('visibilitychange', seen)
  }, [token])
  if (!c) return <Shell>{err ? <Problem error={err} /> : <p className="muted">{t('common.loading')}</p>}</Shell>
  setShopWords(!!c.retail)
  const target = c.rules_public.stamps_target ?? 0
  const need = c.kind === 'stamp' ? target : c.rules_public.reward_points ?? 0
  const bal = c.kind === 'stamp' ? c.stamps_balance : c.points_balance
  return <Shell merchant={c.merchant} sub={i18n.language === 'en' && c.name_en ? c.name_en : c.program}>
    <div style={{ textAlign: 'center' }}><div style={{ fontSize: 44, fontWeight: 800, lineHeight: 1.2 }}><bdi>{bal}{c.kind === 'stamp' && target > 0 && ` / ${target}`}</bdi></div>
      <div className="small muted">{t(c.kind === 'stamp' ? 'loy2.stamps' : 'loy2.points')}</div></div>
    {c.kind === 'stamp' && target > 0 && <div className="row" style={{ flexWrap: 'wrap', justifyContent: 'center', gap: 6 }} aria-hidden="true">
      {Array.from({ length: target }, (_, i) => <span key={i} style={{ width: 36, height: 36, borderRadius: '50%', display: 'grid', placeItems: 'center', border: '2px dashed var(--line)', ...(i < bal ? { background: 'var(--brand)', borderStyle: 'solid', borderColor: 'var(--brand)' } : {}) }}>{i < bal ? '✂️' : ''}</span>)}</div>}
    {need > 0 && bal >= need && <div className="notice"><b>{t('loyPub.ready')}</b></div>}
    <Terms kind={c.kind} r={c.rules_public} />
    <p className="small muted" style={{ textAlign: 'center' }}>{t('loyPub.showCard')}<br /><bdi style={{ fontFamily: 'monospace', fontSize: 16 }}>{c.number}</bdi></p>
    {c.recent.length > 0 && <div className="list">{c.recent.map((e, i) => { const v = c.kind === 'stamp' ? e.stamps : e.points; return <div className="li" key={i}>
      <span className="grow small">{t(`loy2.mv.${e.type}`, { defaultValue: '' })} <span className="cap muted">{new Date(e.at).toLocaleDateString(i18n.language === 'en' ? 'en-GB' : 'ar-KW', { day: 'numeric', month: 'long', timeZone: 'Asia/Kuwait' })}</span></span>
      <b><bdi>{v > 0 ? '+' : ''}{v}</bdi></b></div> })}</div>}
    <p className="cap muted" style={{ textAlign: 'center' }}>{t('loyPub.keep')}</p>
  </Shell>
}
