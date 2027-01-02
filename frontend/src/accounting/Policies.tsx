/** The accounting policy sheet: what the company chose and from which day, what the system fixes, and its approval by the company's accountant.
 *  The texts of the sheet come from the server, because an approval keeps them word for word. */
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import { useAuth } from '../auth'
import { ErrorText } from '../components/ErrorText'
import { useSave } from '../components/hooks'
import { PrintSheet } from '../components/PrintSheet'
import { Dialog, Head, Icon, useToast } from '../components/ui'
import { useFeatures } from '../features'
import { useEntity } from './common'
import { Estimates, type EstimateState } from './Estimates'

type Text = [string, string]
type Choice = { code: string; name: Text; help: Text; values: Record<string, Text>; value: string; since: string | null; next: [string, string][] }
type Sheet = { version: string; statement: Text; choices: Choice[]; facts: { code: string; text: Text }[] }
type Remark = { code: string; agree: boolean; note: string }
type Approval = { id: number; name: string; capacity: Capacity; licence: string; with_remarks: boolean; remarks: Remark[]; created_at: string; by: string }
type Full = Approval & { sheet: Sheet; sha256: string; intact: boolean }
type Capacity = 'company' | 'licensed' | 'owner'
export type PolicyState = 'never' | 'approved' | 'remarks' | 'changed'
type State = { sheet: Sheet; seen: string; state: PolicyState; changes: { code: string; was: Text | null; now: Text | null }[]; today: string; year: { start: string; next_start: string }
  stock_method: { name: Text; values: Record<string, Text>; rules: Record<string, Text[]>; value: string; locked: boolean; may: boolean } | null
  estimates: EstimateState
  approvals: Approval[]; may: { estimate: boolean; choose: boolean; approve: boolean; as_owner: boolean }
  history: { id: number; key: string; value: string; valid_from: string; reason: string; withdraws: number | null; by: string; created_at: string; can_withdraw: boolean }[] }

const PILL: Record<PolicyState, string> = { never: 'warn', approved: 'good', remarks: 'info', changed: 'warn' }
const when = (at: string, lang: string) => new Date(at).toLocaleString(lang === 'ar' ? 'ar-KW' : 'en-GB', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Kuwait' })

export type OnSheet = { policies?: { state: PolicyState; name: string; capacity: string; on: string | null; by: string }; policy_choices?: { name: Text; value: Text }[] }

/** Under a statement: the company's choices that shape its figures, and whether its accountant approved the policies. */
export function PolicyLine({ x }: { x: OnSheet }) {
  const { t, i18n } = useTranslation()
  const p = x.policies, l = i18n.language === 'ar' ? 0 : 1
  return <>{x.policy_choices?.map((c) => <div className="cap muted" key={c.name[1]}>{c.name[l]}: {c.value[l]}</div>)}
    {p && <div className="cap muted">{t(`pol.line.${p.state}`, { name: p.name, as: p.capacity && t(`pol.as.${p.capacity}`), on: p.on, by: p.by || t('pol.aUser') })}</div>}</>
}

/** For the accounting screens: the sheet waits for the accountant. Shows nothing once it is approved, or when the company does not use it. */
export function PolicyNotice() {
  const { t } = useTranslation()
  const { can } = useAuth()
  const { has } = useFeatures()
  const { e, q } = useEntity()
  const r = useQuery({ enabled: !!e && has('accounting_policies') && can('accounting.view'), retry: false, queryKey: ['policies', q], queryFn: () => api<State>(`/accounting/policies${q}`) })
  if (r.data?.state !== 'never' && r.data?.state !== 'changed') return null
  return <div className="notice"><Icon name="alert" /><span className="grow">{t(`pol.notice.${r.data.state}`)}</span><Link className="btn sm" to="/accounting/policies">{t('pol.open')}</Link></div>
}

export default function Policies() {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const say = (x: Text) => x[lang === 'ar' ? 0 : 1]
  const toast = useToast()
  const { q, e } = useEntity()
  const r = useQuery({ enabled: !!e, queryKey: ['policies', q], queryFn: () => api<State>(`/accounting/policies${q}`) })
  const [pick, setPick] = useState<{ c: Choice; value: string; valid_from: string; reason: string } | null>(null)
  const [method, setMethod] = useState<{ value: string; accountant: string; agreed: boolean } | null>(null)
  const [undo, setUndo] = useState<{ id: number; reason: string } | null>(null)
  const [sign, setSign] = useState<{ seen: string; sheet: Sheet; name: string; capacity: Capacity; licence: string; remarks: Record<string, Remark> } | null>(null)
  const [view, setView] = useState<number | null>(null)
  const old = useQuery({ enabled: view !== null, queryKey: ['policy-approval', view], queryFn: () => api<Full>(`/accounting/policies/approvals/${view}${q}`) })
  const s = useSave<State>([['policies'], ['is'], ['bs'], ['checklist'], ['closing'], ['xbrl'], ['xbrlmap'], ['buying-settings']], () => { setPick(null); setMethod(null); setUndo(null); setSign(null); toast(t('common.saved')) })
  const d = r.data
  const last = d?.approvals[0]
  const lines = d ? [...d.sheet.choices.map((c) => [c.code, say(c.name)]), ...d.sheet.facts.map((f) => [f.code, say(f.text)])] : []
  const nameOfLine = (code: string) => code === 'statement' ? t('pol.statement') : lines.find(([c]) => c === code)?.[1] ?? code
  const openPick = (c: Choice) => { s.reset(); setPick({ c, value: Object.keys(c.values).find((v) => v !== c.value)!, valid_from: d!.year.next_start, reason: '' }) }
  const openSign = () => { s.reset(); setSign({ seen: d!.seen, sheet: d!.sheet, name: '', capacity: 'company', licence: '', remarks: {} }) }
  const mark = (code: string, x: Partial<Remark>) => setSign((v) => v && { ...v, remarks: { ...v.remarks, [code]: { ...(v.remarks[code] ?? { code, agree: true, note: '' }), ...x } } })

  return <>
    <Head title={t('pol.title')} sub={t('pol.sub')}>{d && last && d.state !== 'changed' && <Printed id={last.id} q={q} />}</Head>
    <ErrorText error={r.error} />
    {d && <>
      <div className="card" style={{ marginBottom: 14 }}><div className="row sb"><div className="grow"><span className={`pill ${PILL[d.state]}`}>{t(`pol.state.${d.state}`)}</span>
        <div className="small muted" style={{ marginTop: 6 }}>{last ? t('pol.by', { name: last.name, as: t(`pol.as.${last.capacity}`), at: when(last.created_at, lang) }) : t('pol.neverHelp')}</div></div>
        {d.may.approve && d.state !== 'approved' && <button className="btn primary" onClick={openSign}><Icon name="check" />{t('pol.approve')}</button>}</div>
        {d.changes.length > 0 && <><b className="small">{t('pol.changes')}</b><div className="list">{d.changes.map((c) => <div className="li" key={c.code}><div className="grow small"><b>{nameOfLine(c.code)}</b>
          {c.was && <div className="muted">{t('pol.was')}: {say(c.was)}</div>}<div>{t('pol.now')}: {c.now ? say(c.now) : t('pol.gone')}</div></div></div>)}</div></>}</div>
      <h2>{t('pol.choices')}</h2>
      <div className="grid" style={{ gap: 10, margin: '8px 0 18px' }}>{d.sheet.choices.map((c) => <div className="card" key={c.code}><div className="row sb" style={{ flexWrap: 'nowrap' }}><div className="grow"><b>{say(c.name)}</b>
        <div style={{ margin: '6px 0' }}><span className="pill info">{say(c.values[c.value])}</span> <span className="cap muted">{c.since ? t('pol.since', { d: c.since }) : t('pol.default')}</span></div>
        {c.next.map(([on, v]) => <div className="small" key={on + v}>{t('pol.from', { d: on })}: {say(c.values[v])}</div>)}
        <div className="small muted">{say(c.help)}</div></div>
        {d.may.choose && <button className="btn" onClick={() => openPick(c)}>{t('acr.change')}</button>}</div></div>)}</div>
      {d.stock_method && <div className="card" style={{ marginBottom: 18 }}><div className="row sb" style={{ flexWrap: 'nowrap' }}><div className="grow"><b>{say(d.stock_method.name)}</b>
        <div style={{ margin: '6px 0' }}><span className="pill info">{say(d.stock_method.values[d.stock_method.value])}</span></div><div className="small muted">{t(d.stock_method.locked ? 'pol.method.locked' : 'pol.method.help')}</div></div>
        {d.stock_method.may && <button className="btn" onClick={() => { s.reset(); setMethod({ value: Object.keys(d.stock_method!.values).find((v) => v !== d.stock_method!.value)!, accountant: '', agreed: false }) }}>{t('acr.change')}</button>}</div></div>}
      <Estimates x={d.estimates} q={q} names={Object.fromEntries(d.sheet.choices.map((c) => [c.code, say(c.name)]))} may={d.may} />
      <h2>{t('pol.facts')}</h2><p className="small muted">{t('pol.factsHelp')}</p>
      <div className="list" style={{ marginBottom: 18 }}>{d.sheet.facts.map((f) => <div className="li" key={f.code}><span className="grow small">{say(f.text)}</span></div>)}</div>
      {d.history.length > 0 && <><h2>{t('pol.history')}</h2><div className="tw" style={{ margin: '8px 0 18px' }}><table><thead><tr><th>{t('pol.policy')}</th><th>{t('pol.choice')}</th><th>{t('pol.start')}</th><th>{t('book.reason')}</th><th>{t('pol.who')}</th><th /></tr></thead>
        <tbody>{d.history.map((h) => { const c = d.sheet.choices.find((x) => x.code === h.key); return <tr key={h.id}><td className="small">{c ? say(c.name) : h.key}</td><td className="small">{c?.values[h.value] ? say(c.values[h.value]) : h.value}</td>
          <td className="num">{h.valid_from}{h.withdraws && <div><span className="pill mute">{t('pol.withdrawal')}</span></div>}</td><td className="small">{h.reason}</td><td className="small">{h.by}<div className="cap muted">{when(h.created_at, lang)}</div></td>
          <td>{h.can_withdraw && d.may.choose && <button className="btn ghost sm" onClick={() => { s.reset(); setUndo({ id: h.id, reason: '' }) }}>{t('pol.withdraw')}</button>}</td></tr> })}</tbody></table></div></>}
      {d.approvals.length > 0 && <><h2>{t('pol.approvals')}</h2><div className="tw" style={{ marginTop: 8 }}><table><thead><tr><th>{t('acr.name')}</th><th>{t('pol.capacity')}</th><th>{t('acc.date')}</th><th>{t('org.status')}</th></tr></thead>
        <tbody>{d.approvals.map((a) => <tr key={a.id} className="click" onClick={() => setView(a.id)}><td>{a.name}<div className="cap muted">{a.by}</div></td><td className="small">{t(`pol.as.${a.capacity}`)}{a.licence && <> · <bdi>{a.licence}</bdi></>}</td>
          <td className="small">{when(a.created_at, lang)}</td><td><span className={`pill ${a.with_remarks ? 'info' : 'good'}`}>{t(a.with_remarks ? 'pol.state.remarks' : 'pol.state.approved')}</span></td></tr>)}</tbody></table></div></>}
    </>}

    <Dialog open={!!pick} title={pick ? say(pick.c.name) : ''} onClose={() => setPick(null)} busy={s.busy} onSubmit={() => s.save({ path: `/accounting/policies${q}`, body: { key: pick!.c.code, value: pick!.value, valid_from: pick!.valid_from, reason: pick!.reason } })}>
      {pick && d && <><p className="small muted">{say(pick.c.help)}</p>
        <label className="field">{t('pol.choice')}<select className="input" value={pick.value} onChange={(ev) => setPick({ ...pick, value: ev.target.value })}>{Object.entries(pick.c.values).map(([v, x]) => <option key={v} value={v}>{say(x)}</option>)}</select></label>
        <label className="field">{t('pol.start')}<input className="input" type="date" required min={d.today} value={pick.valid_from} onChange={(ev) => setPick({ ...pick, valid_from: ev.target.value })} /></label>
        {midYear(pick.valid_from, d.year) && <div className="notice"><Icon name="alert" />{t('pol.midYear', { d: d.year.next_start })}</div>}
        <label className="field">{t('book.reason')}<input className="input" required maxLength={300} value={pick.reason} onChange={(ev) => setPick({ ...pick, reason: ev.target.value })} /></label><ErrorText error={s.error} /></>}</Dialog>
    <Dialog open={!!method} title={d?.stock_method ? say(d.stock_method.name) : ''} onClose={() => setMethod(null)} busy={s.busy || !method?.agreed}
      onSubmit={() => s.save({ path: `/accounting/policies/stock-method${q}`, body: { method: method!.value, accountant: method!.accountant, agreed: method!.agreed } })}>
      {method && d?.stock_method && <><p>{t('pol.method.to')}: <b>{say(d.stock_method.values[method.value])}</b></p>
        {d.stock_method.rules[method.value] && <><b className="small">{t('pol.method.rules')}</b><ul className="small" style={{ margin: 0, paddingInlineStart: 18 }}>{d.stock_method.rules[method.value].map((x) => <li key={x[1]} style={{ marginBottom: 4 }}>{say(x)}</li>)}</ul></>}
        <div className="notice"><Icon name="alert" />{t('pol.method.once')}</div><p className="small muted">{t('pol.method.before')}</p>
        <label className="field">{t('pol.method.accountant')}<input className="input" required maxLength={120} value={method.accountant} onChange={(ev) => setMethod({ ...method, accountant: ev.target.value })} /></label>
        <label className="chk">{t('pol.method.agreed')}<input type="checkbox" className="sw" checked={method.agreed} onChange={(ev) => setMethod({ ...method, agreed: ev.target.checked })} /></label><ErrorText error={s.error} /></>}</Dialog>
    <Dialog open={!!undo} title={t('pol.withdraw')} onClose={() => setUndo(null)} busy={s.busy} submitLabel={t('pol.withdraw')} onSubmit={() => s.save({ path: `/accounting/policies/${undo!.id}/withdraw${q}`, body: { reason: undo!.reason } })}>
      {undo && <><label className="field">{t('book.reason')}<input className="input" required maxLength={300} value={undo.reason} onChange={(ev) => setUndo({ ...undo, reason: ev.target.value })} /></label><ErrorText error={s.error} /></>}</Dialog>
    <Dialog open={!!sign} wide title={t('pol.approve')} onClose={() => setSign(null)} busy={s.busy} submitLabel={t('pol.approve')}
      onSubmit={() => s.save({ path: `/accounting/policies/approvals${q}`, body: { seen: sign!.seen, name: sign!.name, capacity: sign!.capacity, licence: sign!.licence, remarks: Object.values(sign!.remarks) } })}>
      {sign && d && <><p>{say(sign.sheet.statement)}</p>
        <div className="list">{[...sign.sheet.choices.map((c) => ({ code: c.code, text: `${say(c.name)}: ${inWords(c, say, (on) => t('pol.from', { d: on }))}` })), ...sign.sheet.facts.map((f) => ({ code: f.code, text: say(f.text) }))].map((x) => {
          const m = sign.remarks[x.code]
          return <div className="li" key={x.code}><div className="grow small">{x.text}{m && <input className="input" style={{ marginTop: 6 }} placeholder={t('pol.note')} aria-label={t('pol.note')} required={!m.agree} maxLength={500} value={m.note} onChange={(ev) => mark(x.code, { note: ev.target.value })} />}</div>
            <select className="input" style={{ width: 130 }} aria-label={x.text} value={m && !m.agree ? 'no' : 'yes'} onChange={(ev) => mark(x.code, { agree: ev.target.value === 'yes' })}><option value="yes">{t('pol.agree')}</option><option value="no">{t('pol.disagree')}</option></select></div> })}</div>
        <div className="two"><label className="field">{t('pol.name')}<input className="input" required maxLength={120} value={sign.name} onChange={(ev) => setSign({ ...sign, name: ev.target.value })} /></label>
          <label className="field">{t('pol.capacity')}<select className="input" value={sign.capacity} onChange={(ev) => setSign({ ...sign, capacity: ev.target.value as Capacity })}>
            {(['company', 'licensed', ...(d.may.as_owner ? ['owner'] : [])] as Capacity[]).map((c) => <option key={c} value={c}>{t(`pol.as.${c}`)}</option>)}</select></label></div>
        {sign.capacity === 'licensed' && <label className="field">{t('pol.licence')}<input className="input" dir="ltr" required maxLength={60} value={sign.licence} onChange={(ev) => setSign({ ...sign, licence: ev.target.value })} /></label>}
        <ErrorText error={s.error} /></>}</Dialog>
    <Dialog open={view !== null} wide title={t('pol.approvedSheet')} onClose={() => setView(null)}><ErrorText error={old.error} />
      {old.data && <><div className="row sb"><span className={`pill ${old.data.intact ? 'good' : 'bad'}`}>{t(old.data.intact ? 'fin.intact' : 'fin.tampered')}</span><Printed id={old.data.id} q={q} /></div><Paper a={old.data} /></>}</Dialog>
  </>
}

/** A change inside a financial year may need the year's earlier figures restated; the first day of a year does not. */
export const midYear = (day: string, year: { start: string; next_start: string }) => day > year.start && day !== year.next_start && day.slice(5) !== year.start.slice(5)
export const inWords = (c: Pick<Choice, 'value' | 'values' | 'next'>, say: (x: Text) => string, from: (on: string) => string) =>
  [say(c.values[c.value]), ...c.next.map(([on, v]) => `${from(on)}: ${say(c.values[v])}`)].join(' · ')

function Printed({ id, q }: { id: number; q: string }) {
  const { t, i18n } = useTranslation()
  const r = useQuery({ queryKey: ['policy-approval', id], queryFn: () => api<Full>(`/accounting/policies/approvals/${id}${q}`) })
  return r.data ? <PrintSheet title={t('pol.title')} period={when(r.data.created_at, i18n.language)} note={`\u2066${r.data.sha256}\u2069`}><Paper a={r.data} signature /></PrintSheet> : null
}

/** The approved sheet, in Arabic whatever the language of the screen: it is signed and filed. */
function Paper({ a, signature }: { a: Full; signature?: boolean }) {
  const { i18n } = useTranslation()
  const t = i18n.getFixedT('ar')
  const say = (x: Text) => x[0]
  const said = (code: string) => { const m = a.remarks.find((x) => x.code === code); return m ? `${t(m.agree ? 'pol.agree' : 'pol.disagree')}: ${m.note}` : t('pol.agree') }
  return <div dir="rtl" lang="ar"><p>{say(a.sheet.statement)}</p>
    <div className="tw"><table><thead><tr><th>{t('pol.policy')}</th><th>{t('pol.opinion')}</th></tr></thead><tbody>
      {a.sheet.choices.map((c) => <tr key={c.code}><td className="small"><b>{say(c.name)}</b><div>{inWords(c, say, (on) => t('pol.from', { d: on }))}</div></td><td className="small">{said(c.code)}</td></tr>)}
      {a.sheet.facts.map((f) => <tr key={f.code}><td className="small">{say(f.text)}</td><td className="small">{said(f.code)}</td></tr>)}</tbody></table></div>
    <p>{t('pol.name')}: <b>{a.name}</b> · {t(`pol.as.${a.capacity}`)}{a.licence && <> · {t('pol.licence')}: <bdi>{a.licence}</bdi></>}</p>
    <p className="small">{t('pol.entered', { by: a.by, at: when(a.created_at, 'ar') })}</p>
    {signature && <p style={{ marginTop: 40 }}>{t('pol.signature')}: ........................................</p>}</div>
}
