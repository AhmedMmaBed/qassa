/** The help button every page has: check this page, send a problem, my requests. */
import { useQuery } from '@tanstack/react-query'
import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router-dom'
import { api, upload } from '../api/client'
import { useAuth } from '../auth'
import { here } from '../base'
import { useBranch } from '../branch'
import { ErrorText } from '../components/ErrorText'
import { useSave } from '../components/hooks'
import { Dialog, Icon, useToast } from '../components/ui'
import { useHardware } from '../hardware/hardware'
import { useOffline } from '../offline/OfflineProvider'
import type { Ticket } from '../pages/PlatformConsole'
import { useFeatures } from '../features'
import { useEntity } from '../accounting/common'
import { useRegister } from '../register'
import { finished, takePicture } from './capture'
import { detailsOf, look, worstFirst, type Check } from './checks'
import { plain, seenOn, type SeenError } from './errorLog'
import { MyTickets } from './MyTickets'
import { lookPage } from './pages'
import { ShotEditor, type Picture } from './Shot'
import { CheckRow, useErrorWords } from './TicketDetails'

const Ctx = createContext<{ open: () => void; waiting: boolean } | null>(null)

/** Around the company's pages. Our own team's read-only visit has no button: it cannot write. */
export function HelpProvider({ children }: { children: ReactNode }) {
  const { membership } = useAuth()
  const on = !!membership && !membership.support
  const [page, setPage] = useState('')      // the page it was opened on; "" = closed
  const answered = useQuery({ queryKey: ['mytickets', 'pending'], enabled: on, refetchInterval: 300_000, staleTime: 60_000, retry: false, queryFn: () => api<Ticket[]>('/support/tickets?status=pending') })
  return <Ctx.Provider value={on ? { open: () => setPage(plain(here())), waiting: !!answered.data?.length } : null}>
    {children}{on && <Panel page={page} waiting={!!answered.data?.length} close={() => setPage('')} />}</Ctx.Provider>
}

export function HelpButton({ className = 'btn' }: { className?: string }) {
  const { t } = useTranslation()
  const help = useContext(Ctx)
  if (!help) return null
  const name = t(help.waiting ? 'help.buttonNew' : 'help.button')
  return <button type="button" className={`${className} helpbtn`} aria-label={name} title={name} onClick={help.open}><Icon name="support" /><span className="wide">{t('help.button')}</span>{help.waiting && <i className="dot" />}</button>
}

type View = 'menu' | 'check' | 'send' | 'mine'

function Panel({ page, waiting, close }: { page: string; waiting: boolean; close: () => void }) {
  const { t } = useTranslation()
  const [view, setView] = useState<View>('menu')
  const [shot, setShot] = useState<Picture>({ state: 'none', covers: [] })
  const turn = useRef(0)      // a picture that comes after the panel was closed belongs to nobody
  useEffect(() => { turn.current++; setShot({ state: 'none', covers: [] }); if (page) setView('menu') }, [page])
  const toast = useToast()
  const { branch, company } = useBranch()
  const { checks, errors, run, soFar } = useCheck(page)
  const [body, setBody] = useState('')
  const take = () => {
    const mine = ++turn.current
    const show = (p: Picture) => { if (mine === turn.current) setShot(p) }
    setShot({ state: 'taking', covers: [] })
    takePicture().then((canvas) => show({ state: 'ready', canvas, covers: [] }), () => show({ state: 'failed', covers: [] }))
  }
  // the request goes first: a picture that fails must not hold it back
  const addShot = async (k: Ticket) => {
    if (shot.state !== 'ready' || !shot.canvas) return true
    try {
      const blob = await finished(shot.canvas, shot.covers)
      if (!blob) return false
      const form = new FormData()
      form.append('file', blob, 'page.jpg')
      await upload(`/support/tickets/${k.id}/shot`, form)
      return true
    } catch { return false }
  }
  const [adding, setAdding] = useState(false)
  const s = useSave<Ticket>([['mytickets']], async (k) => {
    setAdding(true)
    const whole = await addShot(k)
    setAdding(false); setBody(''); close(); toast(t(whole ? 'pc.ticketSent' : 'help.shotNotSent'))
  })
  const go = (v: View) => { s.reset(); if (v === 'check' || (v === 'send' && !checks)) void run(); if (v === 'send' && shot.state === 'none') take(); setView(v) }
  const send = () => {
    const text = body.trim()
    s.save({ path: '/support/tickets', body: { subject: [...text.split('\n')[0]].slice(0, 80).join(''), body: text, ...(branch && !company ? { branch_id: branch.id } : {}), details: detailsOf(page, checks ?? soFar.current, errors) } })
  }
  const option = (v: View, icon: string, dot = false) => <button type="button" className="helpopt" onClick={() => go(v)}><span className="ic"><Icon name={icon} /></span>
    <span><b>{t(`help.${v}`)}</b><span className="small muted">{t(dot ? 'help.mineNew' : `help.${v}Sub`)}</span></span>{dot && <i className="dot" />}</button>
  return <Dialog open={!!page} wide={view === 'mine'} title={t(view === 'menu' ? 'help.title' : `help.${view}`)} onClose={close} busy={s.busy || adding || shot.state === 'taking' || !body.trim()} submitLabel={t('help.sendNow')} onSubmit={view === 'send' ? send : undefined}>
    {view === 'menu' && <>{option('check', 'shield')}{option('send', 'send')}{option('mine', 'message', waiting)}</>}
    {view === 'check' && <><Results checks={checks} errors={errors} close={close} />
      <button type="button" className="btn primary" onClick={() => go('send')}><Icon name="send" />{t('help.still')}</button>
      <div className="cap muted">{t('help.readsOnly')}</div></>}
    {view === 'send' && <><label className="field">{t('help.what')}<textarea className="input" rows={4} maxLength={5000} autoFocus value={body} onChange={(e) => setBody(e.target.value)} placeholder={t('help.whatHint')} required /></label>
      <ShotEditor p={shot} change={setShot} take={take} />
      <div className="cap muted">{t('help.goesAlong')}</div><ErrorText error={s.error} /></>}
    {view === 'mine' && <MyTickets />}
    {view !== 'menu' && <button type="button" className="btn ghost sm" style={{ alignSelf: 'flex-start' }} onClick={() => go('menu')}>{t('common.back')}</button>}
  </Dialog>
}

function useCheck(page: string) {
  const { membership, can } = useAuth()
  const { branch, company } = useBranch()
  const off = useOffline()
  const reg = useRegister()
  const { receipt, label } = useHardware()
  const { has } = useFeatures()
  const { e: entity } = useEntity()
  const [found, setFound] = useState<{ checks: Check[] | null; errors: SeenError[] }>({ checks: null, errors: [] })
  const soFar = useRef<Check[]>([])      // what a request sent before the end takes with it
  const asked = useRef(page)      // the books can take a while: an answer about a page that was left is dropped
  useEffect(() => { asked.current = page; setFound({ checks: null, errors: [] }) }, [page])
  const run = async () => {
    setFound({ checks: null, errors: seenOn(page) })
    soFar.current = []
    const general = look({ tenant: membership!.tenant_id, manager: can('org.manage'), waiting: off.pendingCount, refused: off.lastSync ? off.lastSync.review + off.lastSync.conflict + off.lastSync.rejected : 0,
      till: page === '/pos' && branch && !company ? { branch: branch.id, register: reg.id, pickRegister: reg.on && reg.rows.length > 0 && !reg.id, maySeeShift: can('cash.session.open'), printer: receipt } : undefined })
    const own = lookPage({ page, branch: branch?.id, entity: entity?.id, can, has, allBranches: !!membership!.all_branches, receipt, label })
    const all = await general
    if (asked.current === page) soFar.current = all
    const checks = worstFirst([...all, ...await own])
    if (asked.current === page) setFound((f) => ({ ...f, checks }))
  }
  return { ...found, run, soFar }
}

function Results({ checks, errors, close }: { checks: Check[] | null; errors: SeenError[]; close: () => void }) {
  const { t, i18n } = useTranslation()
  const nav = useNavigate()
  const words = useErrorWords()
  if (!checks) return <div className="muted" role="status">{t('help.checking')}</div>
  const wrong = checks.filter((c) => c.level !== 'ok')
  const fix = (c: Check) => { const k = `help.c.${c.id}.${c.level}Do`; return i18n.exists(k) ? t(k, { n: c.n }) : '' }
  return <>
    <div className={`notice ${wrong.length || errors.length ? '' : 'good'}`} role="status" style={{ margin: 0 }}><Icon name={wrong.length || errors.length ? 'alert' : 'circle-check'} /><b>{t(wrong.length || errors.length ? 'help.found' : 'help.fine')}</b></div>
    <div>
      {wrong.map((c) => <CheckRow key={c.id} level={c.level} title={t(`help.c.${c.id}.${c.level}`, { n: c.n })}>{fix(c)}
        {c.to && <> <button type="button" className="btn sm" onClick={() => { close(); nav(c.to!) }}>{t('help.open')}</button></>}</CheckRow>)}
      {errors.slice(0, 3).map((e) => <CheckRow key={e.at + e.path} level={e.status >= 500 || e.code === 'screen_broken' ? 'bad' : 'warn'} title={words(e.code)}>{t('help.at', { time: new Date(e.at).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Kuwait' }) })}</CheckRow>)}
      {checks.filter((c) => c.level === 'ok').map((c) => <CheckRow key={c.id} level="ok" title={t(`help.c.${c.id}.ok`)} />)}
    </div>
  </>
}
