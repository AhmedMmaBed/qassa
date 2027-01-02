import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, type Branch } from '../api/client'
import { useAuth } from '../auth'
import { useBranch } from '../branch'
import { useBanks, type Bank } from '../components/BankPick'
import { ErrorText } from '../components/ErrorText'
import { useSave } from '../components/hooks'
import { Dialog, Head, Icon, nameOf, Stat, useToast } from '../components/ui'
import { formatKWD, fromFils, toFils } from '../money'
import { useRegister } from '../register'

type Kind = 'drawer' | 'safe' | 'petty' | 'bank' | 'owner'
type Place = { kind: Kind; branch: number | null; register?: number | null; name?: string; bank?: number | null; name_ar?: string; name_en?: string; amount: string | null }
type Transfer = { id: number; from_kind: Kind; from_branch: number | null; from_register: number | null; from_bank: number | null; to_kind: Kind; to_branch: number | null; to_register: number | null; to_bank: number | null; amount: string; moved_on: string
  status: 'pending' | 'in_transit' | 'done' | 'cancelled'; reference: string; note: string; confirmed_on: string | null; created_by_name: string
  approved_by_name: string; opening_session: number | null; cancel_reason: string }

const today = () => new Date().toLocaleDateString('en-CA', { timeZone: 'Asia/Kuwait' })
const REFRESH = [['treasury'], ['session']]
// a place in a select: "kind", "kind:branch" or "drawer:branch:register" (0: the branch's single drawer); a safe without a branch is the main safe;
// "bank:id" one bank of several
const split = (v: string) => { const [kind, b, r] = v.split(':'); const n = b ? Number(b) : null; return { kind, branch: kind === 'bank' ? null : n, bank: kind === 'bank' ? n : null, register: r ? Number(r) : null } }
const usePlaces = (entity?: number) => useQuery({ enabled: !!entity, queryKey: ['treasury', entity], queryFn: () => api<{ places: Place[]; transfers: Transfer[] }>(`/accounting/treasury?legal_entity_id=${entity}`) })

function usePlaceName(places?: Place[], banks: Bank[] = []) {
  const { t, i18n } = useTranslation()
  const { branches } = useBranch()
  return (kind: Kind, branch: number | null, register?: number | null, bank?: number | null) => {
    const at = kind === 'bank' && banks.length > 1 ? banks.find((x) => x.id === bank) ?? (bank ? undefined : banks[0]) : undefined
    if (at) return nameOf(at, i18n.language as 'ar' | 'en')
    const b = branches.find((x) => x.id === branch)
    const till = kind === 'drawer' && register ? places?.find((p) => p.register === register)?.name : ''
    if (till) return b && branches.length > 1 ? `${till} — ${nameOf(b, i18n.language as 'ar' | 'en')}` : till
    return kind === 'safe' && !branch ? t('trs.mainSafe') : b && branches.length > 1 ? `${t(`trs.k.${kind}`)} — ${nameOf(b, i18n.language as 'ar' | 'en')}` : t(`trs.k.${kind}`)
  }
}

/** Move the company's own cash between a drawer, a safe, petty cash, the bank and the owner. */
export function MoveCash({ branch, from = 'drawer', onClose }: { branch: Branch; from?: Kind; onClose: () => void }) {
  const { t } = useTranslation()
  const { branches } = useBranch()
  const toast = useToast()
  const known = usePlaces(branch.legal_entity).data?.places ?? []
  const all = useBanks(branch.legal_entity)
  const banks = all.data?.banks ?? []
  const name = usePlaceName(known, banks)
  const reg = useRegister()
  const [f, setF] = useState({ from: from === 'drawer' ? `drawer:${branch.id}:${reg.id ?? 0}` : `${from}:${branch.id}`, to: `safe:${branch.id}`, amount: '', note: '', reference: '', slip: false, on: today() })
  const s = useSave<Transfer>(REFRESH, (r) => { toast(t(`trs.st.${r.status}`)); onClose() })
  const mine = branches.filter((b) => b.legal_entity === branch.legal_entity)
  const tills = (b: number) => { const all = known.filter((p) => p.kind === 'drawer' && p.branch === b).map((p) => `drawer:${b}:${p.register ?? 0}`); return all.length ? all : [`drawer:${b}:0`] }
  const places = [...new Set([f.from, ...mine.flatMap((b) => [...tills(b.id), `safe:${b.id}`, `petty:${b.id}`]), 'safe', ...(banks.length > 1 ? banks.map((x) => `bank:${x.id}`) : ['bank']), 'owner'])]
  const select = (side: 'from' | 'to') => <label className="field">{t(`trs.${side}`)}<select className="input" value={f[side]} onChange={(e) => setF({ ...f, [side]: e.target.value })}>
    {places.map((p) => { const x = split(p); return <option key={p} value={p}>{name(x.kind as Kind, x.branch, x.register, x.bank)}</option> })}</select></label>
  const a = split(f.from), b = split(f.to), toBank = b.kind === 'bank', fromBank = a.kind === 'bank', slip = toBank && f.slip
  return <Dialog open title={t('trs.move')} onClose={onClose} busy={s.busy}
    onSubmit={() => s.save({ path: '/accounting/transfers', body: { legal_entity_id: branch.legal_entity, from_kind: a.kind, from_branch_id: a.branch, from_register: a.register, from_bank_id: a.bank, to_bank_id: b.bank, to_kind: b.kind, to_branch_id: b.branch, to_register: b.register,
      amount: f.amount, note: f.note, reference: slip || fromBank ? f.reference : '', confirmed_on: slip ? f.on : null } })}>
    <div className="cap muted">{t('trs.help')}</div>
    <div className="two">{select('from')}{select('to')}</div>
    <label className="field">{t('inv.amount')} (KWD)<input className="input" dir="ltr" inputMode="decimal" value={f.amount} onChange={(e) => setF({ ...f, amount: e.target.value })} required /></label>
    {toBank && <label className="chk">{t('trs.haveSlip')}<input type="checkbox" className="sw" checked={f.slip} onChange={(e) => setF({ ...f, slip: e.target.checked })} /></label>}
    {slip && <div className="two">
      <label className="field">{t('trs.slip')}<input className="input" dir="ltr" value={f.reference} onChange={(e) => setF({ ...f, reference: e.target.value })} required /></label>
      <label className="field">{t('trs.slipDate')}<input className="input" type="date" value={f.on} onChange={(e) => setF({ ...f, on: e.target.value })} required /></label></div>}
    {fromBank && !slip && <label className="field">{t('fin.reference')}<input className="input" dir="ltr" value={f.reference} onChange={(e) => setF({ ...f, reference: e.target.value })} /></label>}
    <label className="field">{t('trs.note')}<input className="input" maxLength={200} value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} /></label>
    <ErrorText error={all.error || s.error} />
  </Dialog>
}

const PILL = { pending: 'warn', in_transit: 'info', done: 'good', cancelled: 'bad' }

export default function Treasury() {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { can } = useAuth()
  const { branch } = useBranch()
  const toast = useToast()
  const entity = branch?.legal_entity
  const q = usePlaces(entity)
  const banks = useBanks(entity).data?.banks
  const name = usePlaceName(q.data?.places, banks)
  const [moving, setMoving] = useState(false)
  const [ask, setAsk] = useState<{ x: Transfer; action: 'confirm' | 'cancel'; reference: string; on: string; reason: string } | null>(null)
  const act = useSave<Transfer>(REFRESH, () => { setAsk(null); toast(t('common.saved')) })
  const manager = can('cash.variance.approve')
  const rows = q.data?.transfers ?? []
  const transit = fromFils(rows.filter((x) => x.status === 'in_transit').reduce((a, x) => a + toFils(x.amount), 0n))
  const path = (x: Transfer, action: string) => `/accounting/transfers/${x.id}/${action}`
  const open = (x: Transfer, action: 'confirm' | 'cancel') => { act.reset(); setAsk({ x, action, reference: x.reference, on: today(), reason: '' }) }
  return <>
    <Head title={t('nav.treasury')} sub={t('trs.sub')}>
      {branch && (manager || can('cash.session.open') || can('accounting.journal.post')) && <button className="btn primary" onClick={() => setMoving(true)}><Icon name="plus" />{t('trs.move')}</button>}
    </Head>
    <ErrorText error={q.error || (!ask && act.error)} />
    <div className="grid stats" style={{ marginBottom: 14 }}>
      {q.data?.places.filter((p) => p.kind !== 'petty' || p.amount !== '0.000').map((p) => <Stat key={`${p.kind}:${p.branch}:${p.register}:${p.bank}`} label={p.kind === 'bank' ? (banks?.length ?? 0) > 1 ? t('trs.oneBank', { a: nameOf({ name_ar: p.name_ar ?? '', name_en: p.name_en ?? '' }, lang) }) : t('trs.bankBooks') : name(p.kind, p.branch, p.register)} value={p.amount === null ? t('cash.hidden') : formatKWD(p.amount, lang)} />)}
      {transit !== '0.000' && <Stat label={t('trs.transit')} value={formatKWD(transit, lang)} />}
    </div>
    <h2 style={{ margin: '18px 0 10px' }}>{t('trs.log')}</h2>
    <div className="tw"><table><thead><tr><th>{t('acc.date')}</th><th>{t('trs.from')}</th><th>{t('trs.to')}</th><th className="n">{t('inv.amount')}</th><th>{t('trs.by')}</th><th>{t('org.status')}</th><th /></tr></thead>
      <tbody>{rows.map((x) => <tr key={x.id}>
        <td className="num">{x.moved_on}</td><td>{name(x.from_kind, x.from_branch, x.from_register, x.from_bank)}</td><td>{name(x.to_kind, x.to_branch, x.to_register, x.to_bank)}</td>
        <td className="n money">{formatKWD(x.amount, lang)}</td>
        <td>{x.created_by_name}{x.approved_by_name && <div className="cap muted">{t('trs.okBy')}: {x.approved_by_name}</div>}
          {(x.reference || x.note) && <div className="cap muted">{[x.reference, x.note].filter(Boolean).join(' · ')}</div>}
          {x.opening_session && <div className="cap muted">{t('trs.opening')}</div>}</td>
        <td><span className={`pill ${PILL[x.status]}`}>{t(`trs.st.${x.status}`)}</span>{x.cancel_reason && <div className="cap muted">{x.cancel_reason}</div>}</td>
        <td><span className="row">
          {x.status === 'pending' && manager && <button className="btn sm" disabled={act.busy} onClick={() => act.save({ path: path(x, 'approve'), body: {} })}>{t('trs.approve')}</button>}
          {x.status === 'in_transit' && (manager || can('accounting.journal.post')) && <button className="btn sm" onClick={() => open(x, 'confirm')}>{t('trs.confirm')}</button>}
          {x.status !== 'cancelled' && !x.opening_session && (manager || can('accounting.journal.reverse') || x.status === 'pending') && <button className="btn sm ghost" onClick={() => open(x, 'cancel')}>{t('fin.cancelDoc')}</button>}</span></td></tr>)}
        {rows.length === 0 && <tr><td colSpan={7} className="empty">{t('common.empty')}</td></tr>}</tbody></table></div>
    {moving && branch && <MoveCash branch={branch} onClose={() => setMoving(false)} />}
    <Dialog open={!!ask} title={ask ? t(ask.action === 'confirm' ? 'trs.confirm' : 'fin.cancelQ') : ''} onClose={() => setAsk(null)} busy={act.busy}
      onSubmit={() => act.save({ path: path(ask!.x, ask!.action), body: ask!.action === 'confirm' ? { confirmed_on: ask!.on, reference: ask!.reference } : { reason: ask!.reason } })}>
      {ask && <>
        <div className="small"><b>{name(ask.x.from_kind, ask.x.from_branch, ask.x.from_register, ask.x.from_bank)} {lang === 'ar' ? '←' : '→'} {name(ask.x.to_kind, ask.x.to_branch, ask.x.to_register, ask.x.to_bank)} · {formatKWD(ask.x.amount, lang)}</b></div>
        {ask.action === 'confirm' ? <div className="two">
          <label className="field">{t('trs.slip')}<input className="input" dir="ltr" value={ask.reference} onChange={(e) => setAsk({ ...ask, reference: e.target.value })} required /></label>
          <label className="field">{t('trs.slipDate')}<input className="input" type="date" value={ask.on} onChange={(e) => setAsk({ ...ask, on: e.target.value })} required /></label></div>
          : <>{ask.x.status !== 'pending' && <div className="small muted">{t('trs.cancelHelp')}</div>}
            <label className="field">{t('book.reason')}<input className="input" value={ask.reason} onChange={(e) => setAsk({ ...ask, reason: e.target.value })} minLength={3} required /></label></>}
        <ErrorText error={act.error} />
      </>}
    </Dialog>
  </>
}
