import { useEffect, useState, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { useTranslation } from 'react-i18next'
import { useAuth } from '../auth'
import { inApp } from '../print'
import { useOrg } from '../pages/Org'
import '../styles/sheet.css'
import { Icon } from './ui'

/** Prints what `children` shows on an A4 sheet with the company, the title and the period; the browser's dialog also saves it as PDF.
 *  The till app only drives a receipt printer, so there is no button there. */
export function PrintSheet({ title, period, note, children }: { title: string; period: string; note: string; children: ReactNode }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { me } = useAuth()
  const e = useOrg().data?.legal_entities[0]
  const [at, setAt] = useState<Date | null>(null)
  const company = (lang === 'en' && e?.name_en) || e?.name_ar || ''
  const file = `${title} ${period} ${company}`.replace(/[\u2066-\u2069]/g, '').replace(/[\\/:*?"<>|]+/g, '-').trim()     // the name the browser offers for the PDF
  useEffect(() => {
    if (!at) return
    const old = document.title
    const done = () => setAt(null)
    document.title = file
    document.body.classList.add('sheet-on')
    window.addEventListener('afterprint', done, { once: true })
    window.print()
    return () => { window.removeEventListener('afterprint', done); document.body.classList.remove('sheet-on'); document.title = old }
  // eslint-disable-next-line react-hooks/exhaustive-deps -- one print per press
  }, [at])
  if (inApp()) return null
  return <>
    <button type="button" className="btn" disabled={!e} onClick={() => setAt(new Date())}><Icon name="printer" />{t('sheet.print')}</button>
    {at && createPortal(<div className="sheet">
      <header><b>{company}</b>{e?.commercial_registration && <div>{t('sheet.cr')}: <bdi>{e.commercial_registration}</bdi></div>}
        <h1>{title}</h1><div>{period}</div><div>{t('sheet.currency')}</div></header>
      {children}
      <footer><div>{note}</div><div>{t('sheet.printed', { by: me?.full_name ?? '', at: at.toLocaleString(lang === 'ar' ? 'ar-KW' : 'en-GB', { dateStyle: 'short', timeStyle: 'short', timeZone: 'Asia/Kuwait' }) })}</div></footer>
    </div>, document.body)}
  </>
}
