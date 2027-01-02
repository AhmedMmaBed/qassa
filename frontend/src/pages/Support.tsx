import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { ErrorText } from '../components/ErrorText'
import { useSave } from '../components/hooks'
import { Dialog, Head, Icon, useToast } from '../components/ui'
import { MyTickets } from '../support/MyTickets'
import type { Ticket } from './PlatformConsole'

/** The salon's support tickets with the platform team. */
export default function Support() {
  const { t } = useTranslation()
  const toast = useToast()
  const [form, setForm] = useState<{ subject: string; body: string; priority: string } | null>(null)
  const s = useSave<Ticket>([['mytickets']], () => { setForm(null); toast(t('pc.ticketSent')) })
  return (
    <>
      <Head title={t('nav.support')} sub={t('pc.mySupportSub')}>
        <button className="btn primary" onClick={() => { s.reset(); setForm({ subject: '', body: '', priority: 'mid' }) }}><Icon name="plus" />{t('pc.newTicket')}</button>
      </Head>
      <MyTickets />
      <Dialog open={!!form} title={t('pc.newTicket')} onClose={() => setForm(null)} busy={s.busy} onSubmit={() => s.save({ path: '/support/tickets', body: form })}>
        {form && <>
          <label className="field">{t('pc.subject')}<input className="input" value={form.subject} onChange={(e) => setForm({ ...form, subject: e.target.value })} required /></label>
          <label className="field">{t('pc.details')}<textarea className="input" rows={5} value={form.body} onChange={(e) => setForm({ ...form, body: e.target.value })} required /></label>
          <label className="field">{t('pc.priority')}<select className="input" value={form.priority} onChange={(e) => setForm({ ...form, priority: e.target.value })}>
            {['low', 'mid', 'high'].map((x) => <option key={x} value={x}>{t(`pc.pr.${x}`)}</option>)}</select></label>
          <ErrorText error={s.error} />
        </>}
      </Dialog>
    </>
  )
}
