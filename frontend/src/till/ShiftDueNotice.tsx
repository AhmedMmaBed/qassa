/** "Time to close the shift" (docs/DECISIONS.md, D-025): a reminder at the till. Nothing stops selling. */
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import type { CashSession } from '../api/client'
import { Icon } from '../components/ui'
import { isDue } from './shiftDue'

export function ShiftDueNotice({ shift, link = true }: { shift?: CashSession | null; link?: boolean }) {
  const { t, i18n } = useTranslation()
  const [now, setNow] = useState(Date.now)
  useEffect(() => { const id = setInterval(() => setNow(Date.now()), 30000); return () => clearInterval(id) }, [])
  if (!isDue(shift?.close_due_at, now)) return null
  const at = new Date(shift!.close_due_at!).toLocaleString(i18n.language === 'ar' ? 'ar-KW' : 'en-GB', { weekday: 'long', hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Kuwait' })
  return <div className="notice" role="status" style={{ marginBottom: 10 }}><Icon name="alert" /><span className="grow">{t('cash.dueNow', { at })}</span>{link && <Link className="btn sm" to="/cash">{t('cash.goClose')}</Link>}</div>
}
