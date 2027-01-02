/** Till settings: one switch for every addition to the till (docs/DECISIONS.md, D-018), for the whole company and for each branch (D-022).
 *  Saved as soon as it is pressed. */
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import { useAuth } from '../auth'
import { ErrorText } from '../components/ErrorText'
import { useSave } from '../components/hooks'
import { Head, Icon, nameOf, useToast } from '../components/ui'
import { useFeatures } from '../features'
import { useBranch } from '../branch'
import { Approvals } from './Approvals'
import { ManagerCards } from './ManagerCard'
import { branchValue, inForce, type BranchTill, type Switches, type TillChoice } from './branchTill'
import { formatKWD } from '../money'
import type { TillSwitch } from '../pages/Settings'

const CHOICES: Record<TillChoice, string[]> = { till_shift_end: ['', 'day', '6', '8', '12'], till_variance_limit: ['0.000', '0.100', '0.250', '0.500', '1.000', '2.000', '5.000'] }

export default function TillSettings() {
  const { t, i18n } = useTranslation()
  const { can, membership } = useAuth()
  const { branch, company } = useBranch()
  const toast = useToast()
  const q = useQuery({ queryKey: ['till-settings'], queryFn: () => api<{ company: Switches; branches: BranchTill[] }>('/till-settings') })
  const s = useSave<unknown>([['till-settings'], ['salon-settings']], () => toast(t('common.saved')))
  const all = !!membership?.all_branches, manage = can('org.manage') && all
  const [picked, setPicked] = useState<number | null>(company ? null : branch?.id ?? null)      // null: every branch
  const branches = q.data?.branches ?? [], several = branches.length > 1 || !all
  const at = several ? branches.find((b) => b.id === picked) ?? (all ? undefined : branches[0]) : undefined
  const { has } = useFeatures(at?.id ?? (several ? undefined : branch?.id))
  const shop = membership?.tenant_business_type === 'retail'
  const rows: TillSwitch[] = shop ? ['till_quick_cash', 'till_one_press', 'till_together', 'till_card', 'till_card_void', 'till_card_close', 'till_card_pin']
    : ['till_keep_cart', 'till_quick_cash', 'till_one_press', 'till_auto_print', 'till_card', 'till_card_close', 'till_card_pin']
  const closing: (TillSwitch | TillChoice)[] = ['till_shift_end', 'till_blind_count', 'till_variance_limit']
  const now = q.data && inForce(q.data.company, at)
  const set = (k: TillSwitch | TillChoice, on: boolean | string) => s.save(at ? { path: `/till-settings/${at.id}`, method: 'PATCH', body: { [k]: branchValue(q.data!.company, k, on) } } : { path: '/salon-settings', method: 'PATCH', body: { [k]: on } })
  const go = (id: number | null) => { s.reset(); setPicked(id) }
  const own = (b: BranchTill) => [...rows, ...closing].filter((k) => k in b.own).length
  const pill = (k: TillSwitch | TillChoice) => at && k in at.own && <span className="pill warn">{t('tset.ownPill')}</span>
  const toggle = (k: TillSwitch) => { const waits = k === 'till_auto_print' && !has('hardware'), under = k.startsWith('till_card_') && !now?.[k] && !now?.till_card; return <label className="chk" key={k}><span>{t(`tset.${k}`)} {pill(k)}<small>{t(`tset.${k}Help`)}{waits && ` ${t('tset.needsHardware')}`}</small></span>
    <input type="checkbox" className="sw" disabled={!manage || s.busy || (waits && !now?.[k]) || under} checked={!!now?.[k]} onChange={(e) => set(k, e.target.checked)} /></label> }
  const said = (k: TillChoice, v: string) => (k === 'till_shift_end' ? t(`tset.end.${v || 'none'}`) : v === '0.000' ? t('tset.everyDiff') : formatKWD(v, i18n.language as 'ar' | 'en'))
  const choice = (k: TillChoice) => { const v = now?.[k] ?? CHOICES[k][0]; return <label className="chk" key={k}><span>{t(`tset.${k}`)} {pill(k)}<small>{t(`tset.${k}Help`)}</small></span>
    <select className="input" style={{ width: 'auto', maxWidth: '50%' }} disabled={!manage || s.busy} value={v} onChange={(e) => set(k, e.target.value)}>
      {[...new Set([...CHOICES[k], v])].map((x) => <option key={x} value={x}>{said(k, x)}</option>)}</select></label> }
  return <>
    <Head title={t('tset.title')} sub={t('tset.sub')} />
    {several && <div className="tabs" aria-label={t('tset.where')}>{all && <button type="button" className={at ? '' : 'on'} onClick={() => go(null)}>{t('tset.company')}</button>}
      {branches.map((b) => <button type="button" key={b.id} className={at?.id === b.id ? 'on' : ''} onClick={() => go(b.id)}>{nameOf(b, i18n.language)}</button>)}</div>}
    <ErrorText error={q.error || s.error} />
    {now && <div className="card" style={{ maxWidth: 620 }}>
      {several && <p className="small muted" style={{ marginBottom: 8 }}>{at ? t('tset.branchHelp', { name: nameOf(at, i18n.language) }) : t('tset.companyHelp')}</p>}
      {rows.map(toggle)}
      <h3 style={{ margin: '14px 0 4px' }}>{t('tset.closing')}</h3>
      {closing.map((k) => (k in CHOICES ? choice(k as TillChoice) : toggle(k as TillSwitch)))}
      {at && manage && own(at) > 0 && <button type="button" className="btn sm" style={{ margin: '10px 0' }} disabled={s.busy} onClick={() => s.save({ path: `/till-settings/${at.id}`, method: 'PATCH', body: Object.fromEntries([...rows, ...closing].map((k) => [k, null])) })}><Icon name="undo" />{t('tset.reset')}</button>}
      <div className="notice info"><Icon name="info" />{manage ? t('tset.soon') : t('tset.locked')}</div>
    </div>}
    {several && !at && q.data && <div className="card" style={{ maxWidth: 620, marginTop: 14 }}><h3>{t('tset.branches')}</h3>
      <div className="list">{branches.map((b) => <div className="li" key={b.id}><Icon name="store" /><b className="grow">{nameOf(b, i18n.language)}</b>
        {own(b) > 0 ? <span className="pill warn">{t('tset.own', { n: own(b) })}</span> : <span className="small muted">{t('tset.same')}</span>}
        <button type="button" className="btn sm" onClick={() => go(b.id)}>{t('tset.edit')}</button></div>)}</div></div>}
    {now && can('org.manage') && (now.till_card || (!at && branches.some((b) => b.own.till_card))) && <><ManagerCards pin={!!now.till_card_pin} branchId={at?.id} />
      <Approvals branchId={at?.id} branchName={(id) => { const b = several && branches.find((x) => x.id === id); return b ? nameOf(b, i18n.language) : '' }} /></>}
  </>
}
