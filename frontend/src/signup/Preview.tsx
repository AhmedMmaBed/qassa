import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Icon } from '../components/ui'
import { formatKWD } from '../money'
import { TOOL_ICON, type Form, type Tool } from './steps'

const MENU: { key: string; icon: string; tool?: Tool; only?: 'shop' | 'salon' }[] = [
  { key: 'pos', icon: 'cart' }, { key: 'bookings', icon: 'calendar', tool: 'booking' }, { key: 'products', icon: 'box', only: 'shop' }, { key: 'services', icon: 'sparkle', only: 'salon' },
  { key: 'stores', icon: 'store', tool: 'stores' }, { key: 'packages', icon: 'layers', tool: 'packages' }, { key: 'customers', icon: 'users' }, { key: 'loyalty', icon: 'star', tool: 'loyalty' },
  { key: 'offers', icon: 'percent', tool: 'offers' }, { key: 'installments', icon: 'wallet', tool: 'installments' }, { key: 'commissions', icon: 'award', tool: 'commissions' },
  { key: 'accounting', icon: 'chart' },
]

/** How the company will look with what was chosen so far: a drawing, with example figures. The colours are the ones the system gives this trade. */
export function Preview({ form, type, activity, tools }: { form: Form; type: string; activity: string; tools: Tool[] }) {
  const { t, i18n } = useTranslation()
  const kwd = (v: string) => formatKWD(v, i18n.language === 'en' ? 'en' : 'ar')
  const [phone, setPhone] = useState(false)
  const salon = !!type && type !== 'retail'
  const on = (x: Tool) => tools.includes(x) && !form.tools_off.includes(x)
  const menu = MENU.filter((m) => (m.tool ? on(m.tool) : !m.only || (m.only === 'salon') === salon))
  const extra = (['variants', 'expiry', 'serials'] as Tool[]).filter(on)
  const name = form.business_name.trim() || t('su.pv.name')
  return <section className="su-pv" aria-label={t('su.pv.title')}>
    <div className="row sb"><div><b>{t('su.pv.title')}</b><div className="cap muted">{t('su.pv.sample')}</div></div>
      <div className="seg">{[false, true].map((p) => <button key={String(p)} type="button" className={phone === p ? 'on' : ''} aria-pressed={phone === p} onClick={() => setPhone(p)}>{t(p ? 'su.pv.phone' : 'su.pv.desktop')}</button>)}</div></div>
    <div className={`su-dev ${phone ? 'phone' : ''}`} data-type={type || 'retail'} aria-hidden="true">
      <div className="top"><span className="mark">{[...name][0]}</span><div className="who"><b>{name}</b><span>{activity || t('su.pv.activity')}</span></div>
        <span className="br"><Icon name="map" />{form.branch_name.trim() || t('su.pv.branch')}</span></div>
      <div className="in">
        <nav><span className="on"><Icon name="home" />{t('nav.home')}</span>{menu.map((m) => <span key={m.key}><Icon name={m.icon} />{t(`su.pv.m.${m.key}`)}</span>)}</nav>
        <div className="page">
          <div className="kpis"><div><small>{t('su.pv.sales')}</small><b>{kwd('148.500')}</b></div>
            <div><small>{t(salon && on('booking') ? 'su.pv.bookings' : 'su.pv.receipts')}</small><b>24</b></div></div>
          <div className="week">{[43, 71, 55, 88, 62, 91, 77].map((h, i) => <i key={i} style={{ height: `${h}%` }} />)}</div>
          <div className="bill">{[1, 2].map((n) => <div key={n}><span>{t(`su.pv.${salon ? 'service' : 'product'}${n}`)}{!salon && n === 1 && extra[0] && <em><Icon name={TOOL_ICON[extra[0]]} />{t(`su.pv.x.${extra[0]}`)}</em>}</span><b>{kwd(n === 1 ? '4.500' : '1.250')}</b></div>)}
            <div className="sum"><span>{t('su.pv.total')}</span><b>{kwd('5.750')}</b></div></div>
        </div>
      </div>
      <div className="low">{[{ key: 'home', icon: 'home' }, ...menu.slice(0, 4)].map((m, i) => <span key={m.key} className={i ? '' : 'on'}><Icon name={m.icon} />{i ? t(`su.pv.m.${m.key}`) : t('nav.home')}</span>)}</div>
    </div>
  </section>
}
