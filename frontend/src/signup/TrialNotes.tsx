import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useLocation, useNavigate } from 'react-router-dom'
import { api } from '../api/client'
import { useAuth } from '../auth'
import { Icon } from '../components/ui'
import { kwToday } from '../reportRange'
import { dayText, daysLeft } from './steps'

/** For a company its owner opened on the site: that it is waiting for our team, when the trial ends, and where to begin. */
export function TrialNotes() {
  const { t, i18n } = useTranslation()
  const { membership: m, can } = useAuth()
  const { pathname } = useLocation()
  const left = m?.trial_ends ? daysLeft(m.trial_ends, kwToday()) : null
  const over = left !== null && m!.tenant_status === 'read_only', soon = left !== null && m!.tenant_status === 'trial' && left <= 7
  const site = useQuery({ queryKey: ['site'], queryFn: () => api<{ whatsapp: string }>('/public/site'), enabled: over || soon })
  if (!m || (left === null && !m.in_review)) return null
  const wa = site.data?.whatsapp.replace(/\D/g, '')
  const box = { margin: '12px 16px 0' }
  return <>
    {(over || soon) && <div className={`notice${over ? ' bad' : ''}`} style={box}><Icon name="alert" />
      <span className="grow">{over ? t('trial.over') : t('trial.ends', { date: dayText(m.trial_ends!, i18n.language) })}</span>
      {wa && can('org.manage') && <a className="btn sm" href={`https://wa.me/${wa}`} target="_blank" rel="noreferrer"><Icon name="whatsapp" />{t('trial.subscribe')}</a>}</div>}
    {m.in_review && <div className="notice info" style={box}><Icon name="info" /><span className="grow">{t('trial.review')}</span></div>}
    {m.training && !over && m.role === 'owner' && (pathname === '/home' || pathname === '/company') && <FirstSteps key={m.tenant_id} tenant={m.tenant_id} salon={m.tenant_business_type !== 'retail'} />}
  </>
}

function FirstSteps({ tenant, salon }: { tenant: number; salon: boolean }) {
  const { t } = useTranslation()
  const nav = useNavigate()
  const key = `kuw1.steps.${tenant}`
  const [done, setDone] = useState<string[]>(() => { try { return JSON.parse(localStorage.getItem(key) ?? '[]') } catch { return [] } })
  const steps: [string, string][] = [salon ? ['services', '/services'] : ['products', '/products'], ...(salon ? [['staff', '/staff'] as [string, string]] : []), ['cash', '/cash'], ['sale', '/pos'], ['live', '/settings']]
  if (done.includes('hidden')) return null
  const mark = (x: string) => { const next = done.includes(x) ? done : [...done, x]; setDone(next); try { localStorage.setItem(key, JSON.stringify(next)) } catch { /* private mode */ } }
  return <section className="card" style={{ margin: '12px 16px 0' }} aria-label={t('trial.steps')}>
    <div className="row sb"><h2>{t('trial.steps')}</h2><button className="btn sm ghost" onClick={() => mark('hidden')}>{t('trial.hide')}</button></div>
    <div className="list">{steps.map(([k, path], i) => <div className="li" key={k}><span className="av">{done.includes(k) ? '✓' : i + 1}</span>
      <div className="grow"><b className="small">{t(`trial.${k}`)}</b><div className="cap muted">{t(`trial.${k}Help`)}</div></div>
      <button className="btn sm" onClick={() => { mark(k); nav(path) }}>{t('trial.go')}</button></div>)}</div>
  </section>
}
