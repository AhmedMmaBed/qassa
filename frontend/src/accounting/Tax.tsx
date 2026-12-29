/** Sales tax: the return of a period, returns filed and paid, registration and rates. Prices include the tax. */
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import { useAuth } from '../auth'
import { BankPick } from '../components/BankPick'
import { ErrorText } from '../components/ErrorText'
import { useSave } from '../components/hooks'
import { Dialog, Head, Icon, nameOf, Stat, useToast } from '../components/ui'
import { formatKWD } from '../money'
import { today, useEntity, type Named } from './common'

type Rate = Named & { id: number; code: string; kind: 'standard' | 'zero' | 'exempt'; percent: string; valid_from: string; current: boolean; future: boolean }
type Return = { from: string; to: string; sales: (Named & { code: string; percent: string; sales: string; returns: string; net: string; tax: string })[]; purchases: { net: string; tax: string }; manual_input: string; manual_output: string; output: string; input: string; due: string }
type Filing = { id: number; from: string; to: string; output: string; input: string; due: string; reference: string; cancelled: boolean; paid_on: string | null; paid_reference: string; can_cancel: boolean; figures: Return }
type State = { setup: { number: string; starts_on: string; ends_on: string | null; default_code: string } | null; rates: Rate[]; filings: Filing[]; next_from: string | null; latest_to: string }
type Reg = { number: string; starts_on: string; ends_on: string; default_code: string; percent: string }
type NewRate = { code: string; name_ar: string; name_en: string; kind: string; percent: string; valid_from: string }

export default function Tax() {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { can } = useAuth()
  const toast = useToast()
  const { e, q } = useEntity()
  const r = useQuery({ enabled: !!e, queryKey: ['tax', q], queryFn: () => api<State>(`/accounting/tax${q}`) })
  const [tab, setTab] = useState<'return' | 'filings' | 'setup'>('return')
  const [reg, setReg] = useState<Reg | null>(null)
  const [rate, setRate] = useState<NewRate | null>(null)
  const [file, setFile] = useState<{ date_to: string; reference: string } | null>(null)
  const [pay, setPay] = useState<{ f: Filing; paid_on: string; reference: string; bank_id?: number | null } | null>(null)
  const [undo, setUndo] = useState<{ f: Filing; reason: string } | null>(null)
  const [view, setView] = useState<Filing | null>(null)
  const s = useSave<State>([['tax'], ['tax-return'], ['tax-codes']], () => { setReg(null); setRate(null); setFile(null); setPay(null); setUndo(null); toast(t('common.saved')) })
  const d = r.data, set = d?.setup, edit = can('accounting.setup')
  const openReg = () => { s.reset(); setReg({ number: set?.number ?? '', starts_on: set?.starts_on ?? today(), ends_on: set?.ends_on ?? '', default_code: set?.default_code ?? '', percent: '' }) }
  const saveReg = () => s.save({ path: `/accounting/tax${q}`, body: { number: reg!.number, starts_on: reg!.starts_on, ends_on: reg!.ends_on || null, default_code: reg!.default_code, new_rate: set ? null : { code: 'VAT', name_ar: 'ضريبة القيمة المضافة', name_en: 'VAT', kind: 'standard', percent: reg!.percent } } })
  return <>
    <Head title={t('tax.title')} sub={t('tax.sub')} /><ErrorText error={r.error} />
    <div className="notice"><Icon name="alert" />{t('tax.review')}</div>
    {d && !set && <div className="card"><h2>{t('tax.off')}</h2><p className="muted">{t('tax.offHelp')}</p>{edit && <button className="btn primary" onClick={openReg}>{t('tax.register')}</button>}</div>}
    {d && set && <><div className="tabs">{(['return', 'filings', 'setup'] as const).map((x) => <button key={x} className={tab === x ? 'on' : ''} onClick={() => setTab(x)}>{t(`tax.tab.${x}`)}</button>)}</div>
      {tab === 'return' && <Period q={q} from={d.next_from ?? set.starts_on} />}
      {tab === 'filings' && <><div className="row" style={{ marginBottom: 12 }}><span className="grow small muted">{t('tax.nextFrom', { d: d.next_from })}</span>
        {can('accounting.journal.post') && <button className="btn primary" disabled={!d.next_from || d.next_from > d.latest_to} onClick={() => { s.reset(); setFile({ date_to: d.latest_to, reference: '' }) }}>{t('tax.file')}</button>}</div>
        <div className="tw"><table><thead><tr><th>{t('tax.period')}</th><th className="n">{t('tax.output')}</th><th className="n">{t('tax.input')}</th><th className="n">{t('tax.due')}</th><th>{t('org.status')}</th><th /></tr></thead>
          <tbody>{d.filings.map((f) => <tr key={f.id} className="click" onClick={() => setView(f)}><td><bdi>{f.from} – {f.to}</bdi>{f.reference && <div className="cap muted"><bdi>{f.reference}</bdi></div>}</td>{[f.output, f.input, f.due].map((v, i) => <td key={i} className="n money">{formatKWD(v, lang)}</td>)}
            <td><span className={`pill ${f.cancelled ? 'mute' : f.paid_on || Number(f.due) === 0 ? 'good' : 'warn'}`}>{f.cancelled ? t('acr.cancelled') : f.paid_on ? t('tax.paid', { d: f.paid_on }) : Number(f.due) === 0 ? t('tax.nil') : t(Number(f.due) < 0 ? 'tax.toReceive' : 'tax.unpaid')}</span></td>
            <td onClick={(ev) => ev.stopPropagation()}>{!f.cancelled && !f.paid_on && Number(f.due) !== 0 && can('accounting.journal.post') && <button className="btn sm" onClick={() => { s.reset(); setPay({ f, paid_on: today(), reference: '' }) }}>{t(Number(f.due) < 0 ? 'tax.received' : 'inv2.pay')}</button>}
              {f.can_cancel && can('accounting.journal.reverse') && <button className="btn ghost sm" onClick={() => { s.reset(); setUndo({ f, reason: '' }) }}>{t('acr.undo')}</button>}</td></tr>)}
            {!d.filings.length && <tr><td colSpan={6} className="empty">{t('common.empty')}</td></tr>}</tbody></table></div></>}
      {tab === 'setup' && <><div className="card"><div className="row sb"><div><b>{t('tax.number')} <bdi>{set.number}</bdi></b><div className="small muted">{t('tax.since', { d: set.starts_on })}{set.ends_on && ` · ${t('tax.until', { d: set.ends_on })}`} · {t('tax.default')} <bdi>{set.default_code}</bdi></div></div>{edit && <button className="btn" onClick={openReg}>{t('common.edit')}</button>}</div></div>
        <div className="row sb" style={{ margin: '14px 0 8px' }}><h2>{t('tax.rates')}</h2>{edit && <button className="btn" onClick={() => { s.reset(); setRate({ code: '', name_ar: '', name_en: '', kind: 'standard', percent: '', valid_from: today() }) }}><Icon name="plus" />{t('tax.addRate')}</button>}</div>
        <div className="tw"><table><thead><tr><th>{t('acr.code')}</th><th>{t('acr.name')}</th><th className="n">%</th><th>{t('tax.from')}</th><th /></tr></thead><tbody>{d.rates.map((x) => <tr key={x.id}><td><bdi>{x.code}</bdi></td><td>{nameOf(x, lang)}<div className="cap muted">{t(`tax.kind.${x.kind}`)}</div></td><td className="n num">{Number(x.percent)}</td><td className="num">{x.valid_from}</td>
          <td>{x.current ? <span className="pill good">{t('tax.current')}</span> : x.future ? <><span className="pill info">{t('tax.soon')}</span>{edit && <button className="btn ghost sm" disabled={s.busy} onClick={() => s.save({ path: `/accounting/tax/rates/${x.id}${q}`, method: 'DELETE' })}>{t('common.delete')}</button>}</> : <span className="pill mute">{t('tax.old')}</span>}</td></tr>)}</tbody></table></div>
        <p className="small muted">{t('tax.ratesHelp')}</p>{!rate && !reg && <ErrorText error={s.error} />}</>}</>}
    <Dialog open={!!reg} title={t(set ? 'tax.registration' : 'tax.register')} onClose={() => setReg(null)} busy={s.busy} onSubmit={saveReg}>
      {reg && <>{!set && <div className="notice"><Icon name="alert" />{t('tax.registerWarn')}</div>}
        <label className="field">{t('tax.number')}<input className="input" dir="ltr" required maxLength={40} value={reg.number} onChange={(ev) => setReg({ ...reg, number: ev.target.value })} /></label>
        <div className="two"><label className="field">{t('tax.starts')}<input className="input" type="date" required disabled={!!set && set.starts_on <= today()} min={set ? undefined : today()} value={reg.starts_on} onChange={(ev) => setReg({ ...reg, starts_on: ev.target.value })} /></label>
          {set ? <label className="field">{t('tax.default')}<select className="input" value={reg.default_code} onChange={(ev) => setReg({ ...reg, default_code: ev.target.value })}>{[...new Set(d!.rates.filter((x) => x.valid_from <= set.starts_on || x.code === set.default_code).map((x) => x.code))].map((c) => <option key={c}>{c}</option>)}</select></label>
            : <label className="field">{t('tax.percent')}<input className="input" dir="ltr" inputMode="decimal" required value={reg.percent} onChange={(ev) => setReg({ ...reg, percent: ev.target.value })} /></label>}</div>
        {set && <label className="field">{t('tax.ends')}<input className="input" type="date" min={today()} value={reg.ends_on} onChange={(ev) => setReg({ ...reg, ends_on: ev.target.value })} /></label>}<ErrorText error={s.error} /></>}</Dialog>
    <Dialog open={!!rate} title={t('tax.addRate')} onClose={() => setRate(null)} busy={s.busy} onSubmit={() => s.save({ path: `/accounting/tax/rates${q}`, body: { ...rate, percent: rate!.kind === 'standard' ? rate!.percent : '0' } })}>
      {rate && <><div className="two"><label className="field">{t('acr.code')}<input className="input" dir="ltr" required maxLength={12} pattern="[A-Za-z0-9_\-]+" list="tax-codes" value={rate.code} onChange={(ev) => setRate({ ...rate, code: ev.target.value.toUpperCase() })} /><datalist id="tax-codes">{[...new Set(d?.rates.map((x) => x.code))].map((c) => <option key={c} value={c} />)}</datalist></label>
        <label className="field">{t('acr.type')}<select className="input" value={rate.kind} onChange={(ev) => setRate({ ...rate, kind: ev.target.value })}>{['standard', 'zero', 'exempt'].map((k) => <option key={k} value={k}>{t(`tax.kind.${k}`)}</option>)}</select></label></div>
        <div className="two"><label className="field">{t('acr.nameAr')}<input className="input" required maxLength={60} value={rate.name_ar} onChange={(ev) => setRate({ ...rate, name_ar: ev.target.value })} /></label><label className="field">{t('acr.nameEn')}<input className="input" dir="ltr" maxLength={60} value={rate.name_en} onChange={(ev) => setRate({ ...rate, name_en: ev.target.value })} /></label></div>
        <div className="two">{rate.kind === 'standard' && <label className="field">{t('tax.percent')}<input className="input" dir="ltr" inputMode="decimal" required value={rate.percent} onChange={(ev) => setRate({ ...rate, percent: ev.target.value })} /></label>}<label className="field">{t('tax.from')}<input className="input" type="date" required min={today()} value={rate.valid_from} onChange={(ev) => setRate({ ...rate, valid_from: ev.target.value })} /></label></div>
        <p className="small muted">{t('tax.rateHelp')}</p><ErrorText error={s.error} /></>}</Dialog>
    <Dialog open={!!file} title={t('tax.file')} onClose={() => setFile(null)} busy={s.busy} submitLabel={t('tax.file')} onSubmit={() => s.save({ path: `/accounting/tax/filings${q}`, body: file })}>
      {file && d && <><p className="small muted">{t('tax.fileHelp')}</p><div className="two"><label className="field">{t('acc.from')}<input className="input" type="date" disabled value={d.next_from ?? ''} readOnly /></label>
        <label className="field">{t('acc.to')}<input className="input" type="date" required min={d.next_from ?? undefined} max={d.latest_to} value={file.date_to} onChange={(ev) => setFile({ ...file, date_to: ev.target.value })} /></label></div>
        <label className="field">{t('fin.reference')}<input className="input" dir="ltr" maxLength={80} value={file.reference} onChange={(ev) => setFile({ ...file, reference: ev.target.value })} /></label><ErrorText error={s.error} /></>}</Dialog>
    <Dialog open={!!pay} title={pay ? t(Number(pay.f.due) < 0 ? 'tax.received' : 'inv2.pay') : ''} onClose={() => setPay(null)} busy={s.busy} onSubmit={() => s.save({ path: `/accounting/tax/filings/${pay!.f.id}/pay${q}`, body: { paid_on: pay!.paid_on, reference: pay!.reference, bank_id: pay!.bank_id } })}>
      {pay && <><div className="tot big"><span>{t('tax.due')}</span><span className="money">{formatKWD(pay.f.due, lang)}</span></div><div className="two"><label className="field">{t('acc.date')}<input className="input" type="date" required min={pay.f.to} value={pay.paid_on} onChange={(ev) => setPay({ ...pay, paid_on: ev.target.value })} /></label>
        <label className="field">{t('pos.transferRef')}<input className="input" dir="ltr" required maxLength={80} value={pay.reference} onChange={(ev) => setPay({ ...pay, reference: ev.target.value })} /></label></div><BankPick entity={e?.id} value={pay.bank_id} onChange={(bank_id) => setPay({ ...pay, bank_id })} /><ErrorText error={s.error} /></>}</Dialog>
    <Dialog open={!!undo} title={t('acr.undo')} onClose={() => setUndo(null)} busy={s.busy} submitLabel={t('acr.undo')} onSubmit={() => s.save({ path: `/accounting/tax/filings/${undo!.f.id}/cancel${q}`, body: { reason: undo!.reason } })}>
      {undo && <><p className="small muted">{t('acr.undoHelp')}</p><label className="field">{t('book.reason')}<input className="input" required value={undo.reason} onChange={(ev) => setUndo({ ...undo, reason: ev.target.value })} /></label><ErrorText error={s.error} /></>}</Dialog>
    <Dialog open={!!view} wide title={view ? `${view.from} – ${view.to}` : ''} onClose={() => setView(null)}>{view && <Figures d={view.figures} />}</Dialog>
  </>
}

function Period({ q, from }: { q: string; from: string }) {
  const { t } = useTranslation()
  const [f, setF] = useState(() => ({ from: from > today() ? today() : from, to: today() }))
  const r = useQuery({ queryKey: ['tax-return', q, f], queryFn: () => api<Return>(`/accounting/tax/return${q}&from=${f.from}&to=${f.to}`) })
  return <><div className="row" style={{ marginBottom: 14 }}><label className="field">{t('acc.from')}<input className="input" type="date" max={f.to} value={f.from} onChange={(e) => setF({ ...f, from: e.target.value || f.from })} /></label>
    <label className="field">{t('acc.to')}<input className="input" type="date" min={f.from} value={f.to} onChange={(e) => setF({ ...f, to: e.target.value || f.to })} /></label></div><ErrorText error={r.error} />{r.data && <Figures d={r.data} />}</>
}

function Figures({ d }: { d: Return }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const m = (v: string) => formatKWD(v, lang)
  return <><div className="grid stats"><Stat label={t('tax.output')} value={m(d.output)} /><Stat label={t('tax.input')} value={m(d.input)} /><Stat label={t(Number(d.due) < 0 ? 'tax.toReceive' : 'tax.due')} value={m(d.due.replace('-', ''))} /></div>
    <div className="tw" style={{ marginTop: 12 }}><table><thead><tr><th>{t('tax.rate')}</th><th className="n">{t('tax.sales')}</th><th className="n">{t('tax.returns')}</th><th className="n">{t('tax.net')}</th><th className="n">{t('tax.tax')}</th></tr></thead>
      <tbody>{d.sales.map((x) => <tr key={x.code + x.percent}><td>{nameOf(x, lang)} <bdi>{Number(x.percent)}%</bdi></td>{[x.sales, x.returns, x.net, x.tax].map((v, i) => <td key={i} className="n money">{m(v)}</td>)}</tr>)}
        <tr><td>{t('tax.purchases')}</td><td /><td /><td className="n money">{m(d.purchases.net)}</td><td className="n money">{m(d.purchases.tax)}</td></tr>
        {Number(d.manual_input) !== 0 && <tr><td>{t('tax.manual')}</td><td /><td /><td /><td className="n money">{m(d.manual_input)}</td></tr>}</tbody></table></div>
    <p className="cap muted">{t('tax.netHelp')}</p></>
}
