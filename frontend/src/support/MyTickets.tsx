import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import { ErrorText } from '../components/ErrorText'
import { TicketThread, type Ticket } from '../pages/PlatformConsole'

/** The tickets this person may see, and the conversation of the one opened. */
export function MyTickets() {
  const { t, i18n } = useTranslation()
  const q = useQuery({ queryKey: ['mytickets'], queryFn: () => api<Ticket[]>('/support/tickets') })
  const [open, setOpen] = useState<Ticket | null>(null)
  return <>
    <ErrorText error={q.error} />
    <div className="tw"><table><thead><tr><th>#</th><th>{t('pc.subject')}</th><th>{t('pc.updated')}</th><th>{t('org.status')}</th></tr></thead>
      <tbody>{q.data?.map((k) => <tr key={k.id} className="click" onClick={() => setOpen(k)}>
        <td className="num">#{k.id}</td><td><b>{k.subject}</b><div className="cap muted">{k.messages.length} {t('pc.messages')}</div></td>
        <td className="small">{new Date(k.updated_at).toLocaleString(i18n.language === 'ar' ? 'ar-KW' : 'en-GB', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Kuwait' })}</td>
        <td><span className={`pill ${k.status === 'pending' ? 'warn' : k.status === 'closed' ? 'good' : 'info'}`}>{t(`pc.my.${k.status}`)}</span></td></tr>)}
        {q.data?.length === 0 && <tr><td colSpan={4} className="empty">{t('pc.noTickets')}</td></tr>}</tbody></table></div>
    <TicketThread ticket={open} platform={false} replyPath={open ? `/support/tickets/${open.id}/reply` : ''} onClose={() => setOpen(null)} />
  </>
}
