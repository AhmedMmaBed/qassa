import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import { useAuth } from '../auth'
import { link } from '../base'
import { ErrorText } from '../components/ErrorText'
import { useSave } from '../components/hooks'
import { Dialog, Head, Icon } from '../components/ui'
import { type Invite, InviteResult } from './Platform'

type Person = { id: number; full_name: string; email: string; phone: string; ready: boolean }
type Company = { id: number; name: string; slug: string; status: string; business_type: string; training: boolean }
type Access = { id: number; who: string; company: string; reason: string; started_at: string; ended_at: string | null }
type Data = { can_enter: boolean; can_appoint: boolean; minutes: number; accountants: Person[]; companies: Company[]; accesses: Access[] }
const NEW = { full_name: '', email: '', phone: '' }

/** The platform company's finance department: platform staff appoint its accountants; an accountant opens a customer's books. */
export function PlatformBooks() {
  const { t, i18n } = useTranslation()
  const { chooseTenant } = useAuth()
  const q = useQuery({ queryKey: ['pbooks'], queryFn: () => api<Data>('/platform/books') })
  const [find, setFind] = useState('')
  const [into, setInto] = useState<Company | null>(null)
  const [reason, setReason] = useState('')
  const [add, setAdd] = useState<typeof NEW | null>(null)
  const [drop, setDrop] = useState<Person | null>(null)
  const [invite, setInvite] = useState<Invite | null>(null)
  const enter = useSave<unknown>([], () => { chooseTenant(into!.id); window.location.assign(link('/')) })
  const save = useSave<{ invite: Invite | null }>([['pbooks']], (r) => { setAdd(null); setInvite(r.invite) })
  const send = useSave<Invite>([], setInvite)
  const remove = useSave<unknown>([['pbooks']], () => setDrop(null))
  const at = (x: string) => new Date(x).toLocaleString(i18n.language === 'ar' ? 'ar-KW' : 'en-GB', { dateStyle: 'short', timeStyle: 'short', timeZone: 'Asia/Kuwait' })
  const d = q.data
  const rows = (d?.companies ?? []).filter((x) => !find || `${x.name} ${x.slug}`.toLowerCase().includes(find.toLowerCase()))
  return <div className="grid" style={{ gap: 14 }}>
    <Head title={t('pbk.title')} sub={t('pbk.sub')}>
      {d?.can_enter && <input className="input" style={{ width: 220 }} placeholder={t('platform.search')} value={find} onChange={(e) => setFind(e.target.value)} />}
      {d?.can_appoint && <button className="btn primary" onClick={() => { save.reset(); setAdd(NEW) }}><Icon name="user-plus" />{t('pbk.add')}</button>}
    </Head>
    <ErrorText error={q.error || send.error} />
    {q.isPending && <div className="card empty">{t('common.loading')}</div>}
    {invite && <InviteResult r={invite} />}
    {d?.can_appoint && <section className="card"><h2>{t('pbk.accountants')}</h2>
      {!d.accountants.length ? <p className="small muted">{t('pbk.noAccountants')}</p> : <div className="list">{d.accountants.map((p) => <div className="li" key={p.id}>
        <div className="grow"><b>{p.full_name || p.email}</b><div className="cap muted" dir="ltr" style={{ textAlign: 'start' }}>{p.email}</div></div>
        {!p.ready && <span className="pill warn">{t('pbk.waiting')}</span>}
        <button className="btn sm" disabled={send.busy} onClick={() => send.save({ path: `/platform/books/accountants/${p.id}` })}><Icon name="key" />{t('pbk.sendLink')}</button>
        <button className="btn sm ghost" onClick={() => { remove.reset(); setDrop(p) }}>{t('pbk.remove')}</button></div>)}</div>}</section>}
    {d?.can_enter && <div className="tw"><table><thead><tr><th>{t('platform.company')}</th><th>{t('org.type')}</th><th>{t('platform.status')}</th><th></th></tr></thead>
      <tbody>{rows.map((x) => <tr key={x.id}><td><b>{x.name}</b><div className="cap muted code">{x.slug}</div></td><td><span className="pill info">{t(`biz.${x.business_type}`)}</span></td>
        <td><span className="pill mute">{t(`platform.st.${x.status}`)}</span></td>
        <td><button className="btn sm" onClick={() => { enter.reset(); setReason(''); setInto(x) }}><Icon name="book" />{t('pbk.enter')}</button></td></tr>)}
        {!rows.length && <tr><td colSpan={4} className="empty">{t('pbk.noCompanies')}</td></tr>}</tbody></table></div>}
    {d && <section className="card"><h2>{t('pbk.log')}</h2>{!d.accesses.length ? <p className="small muted">{t('pbk.noLog')}</p> : <div className="tw"><table>
      <thead><tr><th>{t('platform.company')}</th><th>{t('pbk.who')}</th><th>{t('book.reason')}</th><th>{t('pbk.from')}</th><th>{t('pbk.to')}</th></tr></thead>
      <tbody>{d.accesses.map((a) => <tr key={a.id}><td>{a.company}</td><td>{a.who}</td><td>{a.reason}</td><td>{at(a.started_at)}</td><td>{a.ended_at ? at(a.ended_at) : <span className="pill good">{t('pbk.now')}</span>}</td></tr>)}</tbody></table></div>}</section>}
    <Dialog open={!!into} title={into ? `${t('pbk.enter')}: ${into.name}` : ''} onClose={() => setInto(null)} busy={enter.busy} submitLabel={t('pc.startSupport')}
      onSubmit={() => enter.save({ path: `/platform/tenants/${into!.id}/books`, body: { reason } })}>
      <div className="notice"><Icon name="shield" />{t('pbk.rules', { minutes: d?.minutes ?? 0 })}</div>
      <label className="field">{t('book.reason')}<textarea className="input" rows={3} minLength={10} maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} required /></label>
      <ErrorText error={enter.error} />
    </Dialog>
    <Dialog open={!!add} title={t('pbk.add')} onClose={() => setAdd(null)} busy={save.busy} submitLabel={t('pbk.add')} onSubmit={() => save.save({ path: '/platform/books/accountants', body: add })}>
      <div className="notice"><Icon name="info" />{t('pbk.addHelp')}</div>
      {add && (['full_name', 'email', 'phone'] as const).map((k) => <label className="field" key={k}>{t(`pbk.${k}`)}
        <input className="input" dir={k === 'full_name' ? undefined : 'ltr'} type={k === 'email' ? 'email' : 'text'} required={k !== 'phone'} value={add[k]} onChange={(e) => setAdd({ ...add, [k]: e.target.value })} /></label>)}
      <ErrorText error={save.error} />
    </Dialog>
    <Dialog open={!!drop} title={t('pbk.remove')} onClose={() => setDrop(null)} busy={remove.busy} submitLabel={t('pbk.remove')} onSubmit={() => remove.save({ path: `/platform/books/accountants/${drop!.id}`, method: 'DELETE' })}>
      <p>{t('pbk.removeAsk', { name: drop?.full_name || drop?.email })}</p><ErrorText error={remove.error} />
    </Dialog>
  </div>
}
