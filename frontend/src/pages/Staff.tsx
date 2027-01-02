import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, type Service, type Staff as StaffT } from '../api/client'
import { useAuth } from '../auth'
import { ErrorText } from '../components/ErrorText'
import { useSave } from '../components/hooks'
import { Dialog, Head, Icon, nameOf, useToast } from '../components/ui'
import StaffSchedule from './StaffSchedule'
import { useOrg } from './Org'
import { useBranch } from '../branch'
import { useSales } from './Reports'
import { formatKWD } from '../money'

type Form = { id?: number; full_name_ar: string; full_name_en: string; phone: string; commission_percent: string; pay_type: StaffT['pay_type']; salary: string; is_active: boolean; branch_ids: number[]; service_ids: number[] }

export default function Staff() {
  const { t, i18n } = useTranslation()
  const { can } = useAuth()
  const { branch, company } = useBranch()
  const here = company ? undefined : branch?.id   // working inside one branch: only its people, and what they did there
  const toast = useToast()
  const org = useOrg()
  const staff = useQuery({ queryKey: ['staff'], queryFn: () => api<StaffT[]>('/staff') })
  const services = useQuery({ queryKey: ['services'], queryFn: () => api<Service[]>('/catalog/services'), enabled: can('catalog.view') })
  const [form, setForm] = useState<Form | null>(null)
  const [sched, setSched] = useState<StaffT | null>(null)
  const { save, busy, error, reset } = useSave<StaffT>([['staff'], ['subscription']], () => { setForm(null); toast(t('common.saved')) })
  const lang = i18n.language
  const branchName = (id: number) => { const b = org.data?.branches.find((x) => x.id === id); return b ? nameOf(b, lang) : '' }
  const toggle = (k: 'branch_ids' | 'service_ids', id: number) =>
    setForm({ ...form!, [k]: form![k].includes(id) ? form![k].filter((x) => x !== id) : [...form![k], id] })
  // someone without a branch or a service never shows at the till, so a new person starts in every branch and saving says what is missing
  const [missing, setMissing] = useState<string | null>(null)
  const open = (s?: StaffT) => { reset(); setMissing(null); setForm(s ? { ...s, salary: Number(s.salary) ? s.salary! : '' } : { full_name_ar: '', full_name_en: '', phone: '', commission_percent: '0', pay_type: 'commission', salary: '', is_active: true, branch_ids: org.data?.branches.filter((b) => b.is_active).map((b) => b.id) ?? [], service_ids: [] }) }
  const submit = () => {
    const { id, ...rest } = form!
    const body = { ...rest, ...(rest.pay_type === 'salary' && { commission_percent: '0' }), ...(rest.pay_type === 'commission' && { salary: '0' }) }
    if (body.is_active && body.branch_ids.length === 0) { setMissing(t('staff.needBranch')); return }
    setMissing(null)
    save({ path: id ? `/staff/${id}` : '/staff', method: id ? 'PATCH' : 'POST', body })
  }

  if (staff.isError) return <ErrorText error={staff.error} />
  // month performance (reference v-staff): services done and sales from issued invoices; commission due from the ledger
  const month = useSales('month', here)
  const coms = useQuery({ enabled: can('commission.view.all'), queryKey: ['commissions', here ?? 'all'], queryFn: () => api<{ staff_id: number; balance: string; month: string }[]>(`/commissions${here ? `?branch_id=${here}` : ''}`) })
  const people = staff.data?.filter((s) => !here || s.branch_ids.includes(here))
  const perf = (id: number) => month.data?.staff.find((x) => x.staff_id === id)
  const com = (id: number, k: 'balance' | 'month') => { const v = coms.data?.find((x) => x.staff_id === id)?.[k]; return v && Number(v) !== 0 ? formatKWD(v, lang as 'ar' | 'en') : '—' }
  return (
    <>
      <Head title={t('nav.staff')} sub={t('staff.sub')}>
        {can('staff.manage') && <button className="btn primary" onClick={() => open()}><Icon name="plus" />{t('staff.add')}</button>}
      </Head>
      <div className="tw"><table><thead><tr><th>{t('staff.name')}</th><th>{t('acc.branch')}</th><th>{t('staff.skills')}</th><th>{t('org.phone')}</th><th className="n">{t('staff.pay')}</th><th className="n">{t('staff.monthCount')}</th><th className="n">{t('staff.monthSales')}</th><th className="n">{t('staff.monthCom')}</th><th className="n">{t('staff.due')}</th><th>{t('org.status')}</th><th></th></tr></thead>
        <tbody>{people?.map((s) => <tr key={s.id}>
          <td><b>{lang === 'en' && s.full_name_en ? s.full_name_en : s.full_name_ar}</b></td>
          <td>{s.branch_ids.map(branchName).join('، ') || '—'}</td>
          <td><bdi>{s.service_ids.length}</bdi> {t('staff.servicesCount')}</td>
          <td className="num">{s.phone || '—'}</td>
          <td className="n">{s.pay_type !== 'commission' && <div>{t('staff.payType.salary')}{s.salary && <div className="money">{formatKWD(s.salary, lang as 'ar' | 'en')}</div>}</div>}{s.pay_type !== 'salary' && <><bdi>{Number(s.commission_percent)}%</bdi> {t('staff.payType.commission')}</>}</td>
          <td className="n"><bdi>{perf(s.id)?.count ?? '—'}</bdi></td>
          <td className="n money">{perf(s.id) ? formatKWD(perf(s.id)!.total, lang as 'ar' | 'en') : '—'}</td>
          <td className="n money">{com(s.id, 'month')}</td>
          <td className="n money"><b>{com(s.id, 'balance')}</b></td>
          <td>{s.is_active ? <span className="pill good">{t('common.active')}</span> : <span className="pill mute">{t('common.inactive')}</span>}</td>
          <td className="row" style={{ flexWrap: 'nowrap' }}><button className="btn sm" onClick={() => setSched(s)}><Icon name="clock" />{t('sched.title')}</button>
            {can('staff.manage') && <button className="btn sm" onClick={() => open(s)}>{t('common.edit')}</button>}</td></tr>)}
          {people?.length === 0 && <tr><td colSpan={11} className="empty">{t('common.empty')}</td></tr>}
          {staff.isPending && <tr><td colSpan={11} className="empty">{t('common.loading')}</td></tr>}</tbody></table></div>
      {can('commission.view.all') && <div className="cap muted">{t('staff.dueHelp')}</div>}

      <Dialog open={!!form} wide title={form?.id ? t('staff.edit') : t('staff.add')} onClose={() => setForm(null)} onSubmit={submit} busy={busy}>
        {form && <>
          <div className="two">
            <label className="field">{t('common.nameAr')}<input className="input" value={form.full_name_ar} onChange={(e) => setForm({ ...form, full_name_ar: e.target.value })} required /></label>
            <label className="field">{t('common.nameEn')}<input className="input" dir="ltr" value={form.full_name_en} onChange={(e) => setForm({ ...form, full_name_en: e.target.value })} /></label>
          </div>
          <div className="field">{t('staff.pay')}<div className="seg">{(['commission', 'salary', 'both'] as const).map((p) => <button key={p} type="button" aria-pressed={form.pay_type === p} className={form.pay_type === p ? 'on' : ''} onClick={() => setForm({ ...form, pay_type: p })}>{t(`staff.payType.${p}`)}</button>)}</div></div>
          <div className="two">
            <label className="field">{t('org.phone')}<input className="input" dir="ltr" inputMode="tel" value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} /></label>
            {form.pay_type !== 'salary' && <label className="field">{t('com.rate')} %<input className="input" type="number" min={form.pay_type === 'both' ? 0.5 : 0} max={100} step="0.5" value={form.commission_percent} onChange={(e) => setForm({ ...form, commission_percent: e.target.value })} /></label>}
            {form.pay_type !== 'commission' && <label className="field">{t('staff.salary')}<input className="input" dir="ltr" inputMode="decimal" required pattern="\d+([.]\d{1,3})?" value={form.salary} onChange={(e) => setForm({ ...form, salary: e.target.value })} /></label>}
          </div>
          {form.pay_type !== 'commission' && <div className="small muted">{form.pay_type === 'salary' && t('staff.salaryOnlyHelp')} {t('staff.salaryHelp')}</div>}
          <div className="field">{t('staff.branches')}<div className="chips">
            {org.data?.branches.map((b) => <label key={b.id}><input type="checkbox" checked={form.branch_ids.includes(b.id)} onChange={() => toggle('branch_ids', b.id)} />{nameOf(b, lang)}</label>)}</div></div>
          <div className="field">{t('staff.skills')}<div className="chips">
            {services.data?.filter((s) => s.is_active).map((s) => <label key={s.id}><input type="checkbox" checked={form.service_ids.includes(s.id)} onChange={() => toggle('service_ids', s.id)} />{nameOf(s, lang)}</label>)}
            {services.data?.length === 0 && <span className="small muted">{t('staff.noServices')}</span>}</div>
            {!!services.data?.length && form.service_ids.length === 0 && <span className="small muted">{t('staff.noSkillsHint')}</span>}</div>
          {form.id && <label className="chk">{t('common.active')}<input type="checkbox" className="sw" checked={form.is_active} onChange={(e) => setForm({ ...form, is_active: e.target.checked })} /></label>}
          {missing && <div className="notice bad" role="alert">{missing}</div>}
          <ErrorText error={error} />
        </>}
      </Dialog>
      <StaffSchedule staff={sched} onClose={() => setSched(null)} />
    </>
  )
}
