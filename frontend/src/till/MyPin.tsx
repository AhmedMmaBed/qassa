/** A manager's own PIN, asked for together with their card. Chosen here, or on the till tablet; nobody else can choose it for them. */
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useAuth } from '../auth'
import { ErrorText } from '../components/ErrorText'
import { useSave } from '../components/hooks'
import { Dialog, Icon, useToast } from '../components/ui'

export function MyPin() {
  const { t } = useTranslation()
  const { me, membership, can } = useAuth()
  const toast = useToast()
  const [open, setOpen] = useState(false)
  const [pin, setPin] = useState('')
  const [again, setAgain] = useState('')
  const [current, setCurrent] = useState('')
  const s = useSave<unknown>([['manager-cards']], () => { setOpen(false); toast(t('mypin.saved')) })
  if (!membership || membership.support || me?.mfa_required || !can('pos.return')) return null
  const start = () => { s.reset(); setPin(''); setAgain(''); setCurrent(''); setOpen(true) }
  const ready = /^\d{4,6}$/.test(pin) && pin === again && !!current, differs = again.length >= pin.length && pin.length >= 4 && pin !== again
  const box = (label: string, value: string, set: (v: string) => void) => <label className="field">{label}<input className="input" dir="ltr" type="password" inputMode="numeric" autoComplete="off" maxLength={6}
    value={value} onChange={(e) => set(e.target.value.replace(/\D/g, ''))} /></label>
  return <><button type="button" className="btn sm" onClick={start} title={t('mypin.title')} aria-label={t('mypin.title')}><Icon name="shield" />{t('mypin.short')}</button>
    {open && <Dialog open title={t('mypin.title')} onClose={() => setOpen(false)} onSubmit={() => { if (ready) s.save({ path: '/auth/pin', body: { pin, current } }) }} busy={s.busy || !ready}>
      <p className="small muted">{t('mypin.help')}</p>
      <label className="field">{t('mypin.current')}<input className="input" dir="ltr" type="password" autoComplete="current-password" autoFocus value={current} onChange={(e) => setCurrent(e.target.value)} /></label>
      {box(t('mypin.new'), pin, setPin)}{box(t('mypin.again'), again, setAgain)}
      {differs && <div className="notice bad">{t('mypin.differs')}</div>}
      <ErrorText error={s.error} /></Dialog>}</>
}
