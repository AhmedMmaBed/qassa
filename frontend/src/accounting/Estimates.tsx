/** Year-end estimates: for each, the entry that carries it or why there is none. The server works out no amount. */
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { ErrorText } from '../components/ErrorText'
import { useSave } from '../components/hooks'
import { Dialog, Icon, useToast } from '../components/ui'
import { formatKWD } from '../money'

type Answer = { entry: string; reversed: boolean; note: string; by: string; created_at: string
  lines: { code: string; name_ar: string; name_en: string; debit: string; credit: string }[] }
type Row = { key: string; asked: boolean; balance: string | null; answer: Answer | null }
type Year = { id: number; name: string; opens: string; open: boolean; closed: boolean; rows: Row[] }
export type EstimateState = { years: Year[]; missing_accounts: Record<string, [string, string][]>; accounts: Record<string, [string, string]> }

/** What a line says: nothing to answer, still waiting (also when its entry was reversed), or done. */
export const stand = (r: Row): 'notAsked' | 'waiting' | 'reversed' | 'done' => !r.asked ? 'notAsked' : !r.answer ? 'waiting' : r.answer.reversed ? 'reversed' : 'done'

export function Estimates({ x, q, names, may }: { x: EstimateState; q: string; names: Record<string, string>; may: { estimate: boolean; choose: boolean } }) {
  const { t, i18n } = useTranslation()
  const l = i18n.language === 'ar' ? 0 : 1
  const toast = useToast()
  const [form, setForm] = useState<{ year: Year; key: string; has: boolean; entry: string; note: string } | null>(null)
  const [add, setAdd] = useState<string | null>(null)
  const s = useSave<unknown>([['policies'], ['checklist'], ['closing'], ['accounts'], ['tb']], () => { setForm(null); setAdd(null); toast(t('common.saved')) })
  return <><h2>{t('pol.estimates.title')}</h2><p className="small muted">{t('pol.estimates.help')}</p>
    {x.years.map((y) => <div className="card" key={y.id} style={{ marginBottom: 14 }}><div className="row sb"><b>{t('pol.estimates.year', { n: y.name })}</b>
      {y.closed ? <span className="pill mute">{t('fin.ps.closed')}</span> : !y.open && <span className="cap muted">{t('pol.estimates.opens', { d: y.opens })}</span>}</div>
      {(y.open || y.rows.some((r) => r.answer)) && <div className="list">{y.rows.map((r) => { const at = stand(r), a = r.answer; return <div className="li" key={r.key}><div className="grow small"><b>{names[r.key]}</b>
        <div>{at === 'notAsked' ? <span className="muted">{t('pol.estimates.notAsked')}</span> : at === 'waiting' ? <span className={`pill ${y.open ? 'warn' : 'mute'}`}>{t('pol.estimates.waiting')}</span>
          : at === 'reversed' ? <span className="pill warn">{t('pol.estimates.reversed', { n: a!.entry })}</span>
            : <span className="pill good">{a!.entry ? t('pol.estimates.entry', { n: a!.entry }) : t('pol.estimates.noEntry')}</span>}</div>
        {at !== 'notAsked' && a?.lines.map((v, i) => <div className="cap muted" key={i}><bdi>{v.code}</bdi> {l ? v.name_en : v.name_ar} · {t(Number(v.debit) ? 'acc.debit' : 'acc.credit')} <bdi>{formatKWD(Number(v.debit) ? v.debit : v.credit, i18n.language as 'ar' | 'en')}</bdi></div>)}
        {at !== 'notAsked' && r.balance !== null && <div className="cap muted">{t('pol.estimates.balance', { a: x.accounts[r.key][l], v: formatKWD(r.balance, i18n.language as 'ar' | 'en') })}</div>}
        {at !== 'notAsked' && a && <div className="cap muted">{[a.note, a.by].filter(Boolean).join(' · ')}</div>}</div>
        {y.open && at !== 'done' && r.asked && may.choose && x.missing_accounts[r.key]?.length > 0 && <button className="btn ghost sm" onClick={() => { s.reset(); setAdd(r.key) }}>{t('pol.estimates.addAccounts')}</button>}
        {y.open && r.asked && may.estimate && <button className="btn sm" onClick={() => { s.reset(); setForm({ year: y, key: r.key, has: true, entry: '', note: '' }) }}>{t(at === 'done' ? 'pol.estimates.again' : 'pol.estimates.answer')}</button>}
      </div> })}</div>}</div>)}
    <Dialog open={!!form} title={form ? names[form.key] : ''} onClose={() => setForm(null)} busy={s.busy}
      onSubmit={() => s.save({ path: `/accounting/policies/estimates${q}`, body: { year: form!.year.id, key: form!.key, entry: form!.has ? form!.entry : '', note: form!.note } })}>
      {form && <><p className="small muted">{t('pol.estimates.year', { n: form.year.name })}</p>
        <label className="field">{t('pol.estimates.how')}<select className="input" value={form.has ? 'yes' : 'no'} onChange={(ev) => setForm({ ...form, has: ev.target.value === 'yes' })}>
          <option value="yes">{t('pol.estimates.withEntry')}</option><option value="no">{t('pol.estimates.without')}</option></select></label>
        {form.has && <label className="field">{t('pol.estimates.number')}<input className="input" dir="ltr" required maxLength={30} placeholder={`JE-${form.year.name}-000001`} value={form.entry} onChange={(ev) => setForm({ ...form, entry: ev.target.value })} />
          <span className="cap muted">{t('pol.estimates.numberHelp')}</span></label>}
        <label className="field">{t(form.has ? 'pol.estimates.note' : 'pol.estimates.why')}<input className="input" required={!form.has} minLength={form.has ? undefined : 3} maxLength={500} value={form.note} onChange={(ev) => setForm({ ...form, note: ev.target.value })} /></label>
        <ErrorText error={s.error} /></>}</Dialog>
    <Dialog open={!!add} title={t('pol.estimates.addAccounts')} onClose={() => setAdd(null)} busy={s.busy} submitLabel={t('pol.estimates.addAccounts')} onSubmit={() => s.save({ path: `/accounting/policies/estimates/accounts${q}`, body: { key: add } })}>
      {add && <><p className="small">{t('pol.estimates.accountsHelp')}</p><div className="list">{x.missing_accounts[add].map((n) => <div className="li small" key={n[1]}><Icon name="plus" />{n[l]}</div>)}</div><ErrorText error={s.error} /></>}</Dialog>
  </>
}
