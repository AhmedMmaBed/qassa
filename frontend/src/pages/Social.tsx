import { useQuery } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useSearchParams } from 'react-router-dom'
import { api, upload } from '../api/client'
import { useAuth } from '../auth'
import { ErrorText } from '../components/ErrorText'
import { useSave } from '../components/hooks'
import { Dialog, Head, Icon, useToast } from '../components/ui'

type Account = { id: string; platform: string; name: string; username: string; needs_reconnect: boolean }
type Target = { platform: string; account_id: string; status: string; url: string; error: string }
type Post = { id: string; text: string; status: string; scheduled_for: string; created_at: string; media: string[]; targets: Target[] }
type Info = { state: 'new' } | { state: 'unavailable' } | { state: 'on'; limits: Record<'accounts' | 'posts' | 'ai', number>; used: Record<'posts' | 'ai', number>; platforms: string[]; accounts: Account[]; posts: Post[] }
type Draft = { idea: string; tone: string; language: string; text: string; accounts: string[]; media: { id: number; url: string }[]; when: 'now' | 'later'; at: string }

const EMPTY: Draft = { idea: '', tone: 'friendly', language: 'ar', text: '', accounts: [], media: [], when: 'now', at: '' }
const GAP = { display: 'grid', gap: 14 }
const TONE: Record<string, string> = { published: 'good', scheduled: 'info', failed: 'bad', partial: 'bad' }
const safe = (u: string) => (/^https:\/\//.test(u) ? u : '')

export default function Social() {
  const { t, i18n } = useTranslation()
  const { can } = useAuth()
  const toast = useToast()
  const owner = can('org.manage')
  // Back from the platform: only this browser was given the new account's number, and the account works once it is confirmed here.
  const [params, setParams] = useSearchParams()
  const [fresh] = useState(() => (params.get('accountId') ? { account_id: params.get('accountId'), once: params.get('once') ?? '' } : null))
  const [refused] = useState(() => !!params.get('error'))
  const confirm = useSave<Account>([], () => toast(t('soc.connected')))
  const asked = useRef(false)
  const [settled, setSettled] = useState(!fresh)
  const { save: sendConfirm, busy: confirming } = confirm
  useEffect(() => {
    if (asked.current || !(fresh || refused)) return
    asked.current = true
    if (fresh) sendConfirm({ path: '/social/accounts/confirm', body: fresh }, { onSettled: () => setSettled(true) })
    else toast(t('soc.notConnected'))
    setParams({}, { replace: true })
  }, [fresh, refused, sendConfirm, setParams, toast, t])
  // The service serves one person at a time, so a busy answer is asked again shortly.
  const q = useQuery({ queryKey: ['social'], queryFn: () => api<Info>('/social'), enabled: settled && !confirming, retry: 3, retryDelay: 1500, refetchOnWindowFocus: false })
  const [d, setD] = useState<Draft>(EMPTY)
  const set = (x: Partial<Draft>) => setD((o) => ({ ...o, ...x }))
  const [agree, setAgree] = useState(false)
  const [sure, setSure] = useState(false)
  const [drop, setDrop] = useState<{ path: string; text: string } | null>(null)
  const [up, setUp] = useState<{ busy: boolean; error: unknown }>({ busy: false, error: null })
  const start = useSave([['social']])
  const connect = useSave<{ url: string }>([], (r) => { if (safe(r.url)) window.location.assign(r.url) })
  const write = useSave<{ text: string }>([['social']], (r) => set({ text: r.text }))
  const send = useSave<Post>([['social']], () => { toast(t(d.when === 'now' ? 'soc.sent' : 'soc.planned')); setSure(false); setD(EMPTY) })
  const remove = useSave([['social']], () => { toast(t('common.saved')); setDrop(null) })
  const pf = (p: string) => t(`soc.pf.${p}`, { defaultValue: p })
  const when = (iso: string) => { const at = new Date(/(Z|[+-]\d\d:?\d\d)$/.test(iso) ? iso : iso + 'Z'); return iso && !isNaN(+at) ? at.toLocaleString(i18n.language === 'ar' ? 'ar-KW-u-nu-latn' : 'en-GB', { timeZone: 'Asia/Kuwait', dateStyle: 'medium', timeStyle: 'short' }) : '' }
  const addPicture = async (f?: File) => {
    if (!f) return
    setUp({ busy: true, error: null })
    try {
      const body = new FormData(); body.append('file', f)
      const m = await upload<{ id: number; url: string }>('/social/media', body)
      setD((o) => ({ ...o, media: [...o.media, m] })); setUp({ busy: false, error: null })
    } catch (error) { setUp({ busy: false, error }) }
  }
  const x = q.data
  const head = <Head title={t('soc.title')} sub={t('soc.sub')} />
  if (!x) return <>{head}{q.error ? <><ErrorText error={q.error} /><button className="btn" onClick={() => q.refetch()}>{t('soc.again')}</button></> : <div className="empty">{t('common.loading')}</div>}</>
  if (x.state === 'unavailable') return <>{head}<div className="empty">{t('soc.unavailable')}</div></>
  if (x.state === 'new') return <>{head}
    <div className="card" style={{ ...GAP, maxWidth: 560 }}>
      <p style={{ margin: 0 }}>{t('soc.intro')}</p>
      <p className="small muted" style={{ margin: 0 }}>{t('soc.data')}</p>
      {owner ? <>
        <label className="chk"><span>{t('soc.agree')}</span><input type="checkbox" className="sw" checked={agree} onChange={(e) => setAgree(e.target.checked)} /></label>
        <ErrorText error={start.error} />
        <button className="btn primary" style={{ justifySelf: 'start' }} disabled={!agree || start.busy} onClick={() => start.save({ path: '/social/start' })}>{t('soc.start')}</button>
      </> : <div className="notice"><Icon name="info" />{t('soc.ownerOnly')}</div>}
    </div></>

  const free = x.accounts.filter((a) => !a.needs_reconnect)
  const picked = d.accounts.filter((id) => free.some((a) => a.id === id))
  const ready = d.text.trim() && picked.length && (d.when === 'now' || d.at) && !up.busy
  return (
    <div style={GAP}>
      <div>{head}</div>
      <div className="card">
        <div className="row sb"><h3 style={{ margin: 0 }}>{t('soc.accounts')}</h3><span className="small muted">{t('soc.of', { n: x.accounts.length, max: x.limits.accounts })}</span></div>
        {x.accounts.map((a) => <div className="row sb" key={a.id} style={{ marginTop: 8 }}>
          <span><b>{pf(a.platform)}</b> <bdi>{a.name}</bdi> {a.needs_reconnect && <span className="pill bad">{t('soc.reconnect')}</span>}</span>
          {owner && <button className="btn sm ghost" onClick={() => { remove.reset(); setDrop({ path: `/social/accounts/${a.id}`, text: t('soc.dropAccount', { name: a.name }) }) }}>{t('soc.disconnect')}</button>}
        </div>)}
        {!x.accounts.length && <p className="muted">{t('soc.noAccounts')}</p>}
        {owner && <><div className="row" style={{ marginTop: 12, flexWrap: 'wrap', gap: 8 }}>{x.platforms.map((p) => <button key={p} className="btn sm" disabled={connect.busy} onClick={() => connect.save({ path: '/social/accounts', body: { platform: p } })}><Icon name="plus" />{pf(p)}</button>)}</div>
          <ErrorText error={connect.error} />{!!confirm.error && <><ErrorText error={confirm.error} />{fresh && <button className="btn sm" disabled={confirming} onClick={() => sendConfirm({ path: '/social/accounts/confirm', body: fresh }, { onSettled: () => q.refetch() })}>{t('soc.again')}</button>}</>}</>}
      </div>

      {free.length > 0 && <div className="card" style={GAP}>
        <div className="row sb"><h3 style={{ margin: 0 }}>{t('soc.newPost')}</h3><span className="small muted">{t('soc.used', { n: x.used.posts, max: x.limits.posts })}</span></div>
        <label className="field">{t('soc.idea')}<textarea className="input" rows={2} maxLength={1000} placeholder={t('soc.ideaHint')} value={d.idea} onChange={(e) => set({ idea: e.target.value })} /></label>
        <div className="two">
          <label className="field">{t('soc.tone')}<select className="input" value={d.tone} onChange={(e) => set({ tone: e.target.value })}>{['friendly', 'formal', 'short'].map((k) => <option key={k} value={k}>{t(`soc.tones.${k}`)}</option>)}</select></label>
          <label className="field">{t('soc.language')}<select className="input" value={d.language} onChange={(e) => set({ language: e.target.value })}><option value="ar">العربية</option><option value="en">English</option></select></label>
        </div>
        <ErrorText error={write.error} />
        <div className="row" style={{ gap: 10 }}><button className="btn" disabled={!d.idea.trim() || write.busy} onClick={() => write.save({ path: '/social/write', body: { idea: d.idea, tone: d.tone, language: d.language } })}><Icon name="sparkle" />{t(write.busy ? 'soc.writing' : 'soc.write')}</button>
          <span className="small muted">{t('soc.used', { n: x.used.ai, max: x.limits.ai })}</span></div>
        <label className="field">{t('soc.text')}<textarea className="input" rows={6} dir="auto" maxLength={5000} value={d.text} onChange={(e) => set({ text: e.target.value })} /></label>
        <div className="row" style={{ flexWrap: 'wrap', gap: 8 }}>
          {d.media.map((m) => <span key={m.id} style={{ position: 'relative' }}><img src={safe(m.url)} alt="" style={{ width: 84, height: 84, objectFit: 'cover', borderRadius: 10 }} />
            <button className="btn sm" style={{ position: 'absolute', insetInlineEnd: 0, top: 0 }} aria-label={t('common.delete')} onClick={() => set({ media: d.media.filter((y) => y.id !== m.id) })}><Icon name="close" /></button></span>)}
          {d.media.length < 10 && <label className="btn sm"><Icon name="plus" />{t(up.busy ? 'soc.uploading' : 'soc.picture')}<input type="file" accept="image/jpeg,image/png,image/webp" hidden disabled={up.busy} onChange={(e) => { addPicture(e.target.files?.[0]); e.target.value = '' }} /></label>}
        </div>
        <ErrorText error={up.error} />
        <div><h4 style={{ margin: 0 }}>{t('soc.where')}</h4>
        {free.map((a) => <label className="chk" key={a.id}><span>{pf(a.platform)} <bdi>{a.name}</bdi></span><input type="checkbox" className="sw" checked={picked.includes(a.id)} onChange={(e) => set({ accounts: e.target.checked ? [...picked, a.id] : picked.filter((y) => y !== a.id) })} /></label>)}</div>
        <div className="two">
          <label className="field">{t('soc.when')}<select className="input" value={d.when} onChange={(e) => set({ when: e.target.value as Draft['when'] })}><option value="now">{t('soc.now')}</option><option value="later">{t('soc.later')}</option></select></label>
          {d.when === 'later' && <label className="field">{t('soc.at')}<input className="input" type="datetime-local" value={d.at} onChange={(e) => set({ at: e.target.value })} /></label>}
        </div>
        {d.when === 'later' && <span className="small muted">{t('soc.stops')}</span>}
        <button className="btn primary" style={{ justifySelf: 'start' }} disabled={!ready} onClick={() => { send.reset(); setSure(true) }}>{t(d.when === 'now' ? 'soc.publish' : 'soc.schedule')}</button>
      </div>}

      <div className="card">
        <h3 style={{ marginTop: 0, marginBottom: 10 }}>{t('soc.posts')}</h3>
        {x.posts.map((p) => <div key={p.id} style={{ borderTop: '1px solid var(--line)', padding: '10px 0' }}>
          <div className="row sb"><span className={`pill ${TONE[p.status] ?? 'mute'}`}>{t(`soc.st.${p.status}`, { defaultValue: p.status })}</span><span className="small muted">{when(p.scheduled_for || p.created_at)}</span></div>
          <p dir="auto" style={{ whiteSpace: 'pre-wrap', margin: '6px 0' }}>{p.text}</p>
          <div className="small">{p.targets.map((y) => <span key={y.account_id} style={{ marginInlineEnd: 12 }}>{safe(y.url) ? <a href={y.url} target="_blank" rel="noreferrer">{pf(y.platform)}</a> : pf(y.platform)}{y.error && <span className="muted"> · <bdi>{y.error}</bdi></span>}</span>)}</div>
          {['scheduled', 'failed'].includes(p.status) && <button className="btn sm ghost" onClick={() => { remove.reset(); setDrop({ path: `/social/posts/${p.id}`, text: t('soc.dropPost') }) }}>{t('common.delete')}</button>}
        </div>)}
        {!x.posts.length && <div className="empty">{t('soc.noPosts')}</div>}
      </div>

      <Dialog open={sure} title={t(d.when === 'now' ? 'soc.publish' : 'soc.schedule')} submitLabel={t(d.when === 'now' ? 'soc.publish' : 'soc.schedule')} busy={send.busy} onClose={() => setSure(false)}
        onSubmit={() => send.save({ path: '/social/posts', body: { text: d.text, account_ids: picked, media_ids: d.media.map((m) => m.id), at: d.when === 'later' ? `${d.at}:00+03:00` : null } })}>
        <p>{t(d.when === 'now' ? 'soc.sureNow' : 'soc.sureLater', { at: d.at && when(`${d.at}:00+03:00`) })}</p>
        <p><b>{free.filter((a) => picked.includes(a.id)).map((a) => `${pf(a.platform)} ${a.name}`).join('، ')}</b></p>
        <p dir="auto" style={{ whiteSpace: 'pre-wrap' }}>{d.text}</p>
        <ErrorText error={send.error} />
      </Dialog>
      <Dialog open={!!drop} title={t('common.delete')} submitLabel={t('common.delete')} busy={remove.busy} onClose={() => setDrop(null)} onSubmit={() => remove.save({ path: drop!.path, method: 'DELETE' })}>
        <p>{drop?.text}</p><ErrorText error={remove.error} />
      </Dialog>
    </div>
  )
}
