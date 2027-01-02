import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import { useAuth } from '../auth'
import { useBranch } from '../branch'
import { BankPick } from '../components/BankPick'
import { ErrorText } from '../components/ErrorText'
import { useSave } from '../components/hooks'
import { Dialog, Head, Icon, useToast } from '../components/ui'
import { formatKWD } from '../money'

type Tip = { staff_id: number; name_ar: string; name_en: string; owed: string }
type Entry = { id: number; cancelled: boolean; reason: string; kind: string; amount: string; base: string; reference: string; method: string; created_at: string }
type Row = { staff_id: number; name_ar: string; name_en: string; rate: string; pay_type: string; balance: string; month: string; payments: Entry[]; earned: Entry[] }

export default function Commissions() {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const { can } = useAuth()
  const { branch, branches } = useBranch()
  const toast = useToast()
  const q = useQuery({ queryKey: ['commissions'], queryFn: () => api<Row[]>('/commissions') })
  const [open, setOpen] = useState<Row | null>(null)
  const [pay, setPay] = useState<{ row: Row; amount: string; method: string; reference: string; key: string; bank_id?: number | null } | null>(null)
  const { save, busy, error, reset } = useSave<unknown>([['commissions']], () => { toast(t('common.saved')); setPay(null) })
  const [undo, setUndo] = useState<{ row: Row; entry: Entry; reason: string; key: string } | null>(null)
  const rec = (u: { entry: Entry } | null) => u?.entry.kind === 'recovery'
  const uSave = useSave<unknown>([['commissions']], () => { toast(t('common.saved')); setUndo(null) })
  const [back, setBack] = useState<{ row: Row; amount: string; method: string; reference: string; reason: string; branch: number | undefined; key: string; bank_id?: number | null } | null>(null)
  const bSave = useSave<unknown>([['commissions']], () => { toast(t('common.saved')); setBack(null) })
  const tips = useQuery({ queryKey: ['tips'], queryFn: () => api<Tip[]>('/staff/tips') })
  const [tip, setTip] = useState<{ row: Tip; amount: string; method: string; reference: string; key: string; bank_id?: number | null } | null>(null)
  const tSave = useSave<unknown>([['tips']], () => { toast(t('common.saved')); setTip(null) })
  const owing = tips.data?.filter((r) => Number(r.owed) > 0) ?? []
  const name = (r: { name_ar: string; name_en: string }) => (lang === 'en' && r.name_en) || r.name_ar
  return (
    <>
      <Head title={t('nav.commissions')} sub={t('com.sub')} />
      <ErrorText error={q.error} />
      <div className="notice info"><Icon name="info" />{t('com.rule')}</div>
      <div className="tw"><table><thead><tr><th>{t('staff.name')}</th><th className="n">{t('com.rate')}</th><th className="n">{t('staff.monthCom')}</th><th className="n">{t('com.balance')}</th><th /></tr></thead>
        <tbody>{q.data?.map((r) => <tr key={r.staff_id} className="click" onClick={() => setOpen(r)}>
          <td><b>{name(r)}</b></td><td className="n">{r.pay_type === 'salary' ? t('staff.payType.salary') : <bdi>{Number(r.rate)}%</bdi>}</td>
          <td className="n money">{formatKWD(r.month, lang)}</td><td className="n money"><b>{formatKWD(r.balance, lang)}</b></td>
          <td>{can('commission.pay') && Number(r.balance) > 0 && <button className="btn sm" onClick={(e) => { e.stopPropagation(); reset(); setPay({ row: r, amount: r.balance, method: 'cash', reference: '', key: crypto.randomUUID() }) }}>{t('com.pay')}</button>}
            {can('commission.pay') && Number(r.balance) < 0 && <button className="btn sm" onClick={(e) => { e.stopPropagation(); bSave.reset(); setBack({ row: r, amount: r.balance.replace('-', ''), method: 'cash', reference: '', reason: '', branch: branch?.id, key: crypto.randomUUID() }) }}>{t('com.recover')}</button>}</td></tr>)}
          {q.data?.length === 0 && <tr><td colSpan={5} className="empty">{t('common.empty')}</td></tr>}</tbody></table></div>

      <h2 style={{ marginTop: 22 }}>{t('tips.title')}</h2>
      <div className="small muted">{t('tips.sub')}</div>
      <ErrorText error={tips.error} />
      <div className="tw"><table><thead><tr><th>{t('staff.name')}</th><th className="n">{t('tips.owed')}</th><th /></tr></thead>
        <tbody>{owing.map((r) => <tr key={r.staff_id}><td><b>{name(r)}</b></td><td className="n money">{formatKWD(r.owed, lang)}</td>
          <td>{can('commission.pay') && <button className="btn sm" onClick={() => { tSave.reset(); setTip({ row: r, amount: r.owed, method: 'cash', reference: '', key: crypto.randomUUID() }) }}>{t('tips.pay')}</button>}</td></tr>)}
          {tips.data && owing.length === 0 && <tr><td colSpan={3} className="empty">{t('tips.none')}</td></tr>}</tbody></table></div>

      <Dialog open={!!tip} title={tip ? `${t('tips.pay')}: ${name(tip.row)}` : ''} onClose={() => setTip(null)} busy={tSave.busy}
        onSubmit={() => tSave.save({ path: `/staff/${tip!.row.staff_id}/tips/payout`, idempotencyKey: tip!.key, body: { amount: tip!.amount, method: tip!.method, reference: tip!.reference, bank_id: tip!.bank_id, branch_id: branch?.id } })}>
        {tip && <>
          <div className="two">
            <label className="field">{t('inv.amount')}<input className="input" dir="ltr" inputMode="decimal" value={tip.amount} onChange={(e) => setTip({ ...tip, amount: e.target.value })} required /></label>
            <label className="field">{t('tips.method')}<select className="input" value={tip.method} onChange={(e) => setTip({ ...tip, method: e.target.value })}>
              {['cash', 'bank', 'payroll'].map((m) => <option key={m} value={m}>{t(`tips.m.${m}`)}</option>)}</select></label>
          </div>
          {tip.method !== 'cash' && <label className="field">{t('pos.transferRef')}<input className="input" dir="ltr" value={tip.reference} onChange={(e) => setTip({ ...tip, reference: e.target.value })} required={tip.method === 'bank'} /></label>}
          {tip.method === 'bank' && <BankPick entity={branch?.legal_entity} value={tip.bank_id} onChange={(bank_id) => setTip({ ...tip, bank_id })} />}
          <div className="cap muted">{t(`tips.h.${tip.method}`)}</div>
          <ErrorText error={tSave.error} />
        </>}
      </Dialog>

      <Dialog open={!!open} title={open ? name(open) : ''} onClose={() => setOpen(null)}>
        {open && [open.payments, open.earned].map((list, n) => list.length > 0 && <div key={n}><b className="small">{t(n ? 'com.earned' : 'com.payments')}</b>
          <div className="list">{list.map((e) => <div className="li" key={e.id}>
            <span className={`pill ${e.kind === 'payout' ? 'info' : e.kind === 'reversal' ? 'warn' : 'good'}`}>{t(`com.k.${e.kind}`)}</span>
            <div className="grow small">{e.reference && <span className="code">{e.reference}</span>}{!n && <span className="muted"> {t(`${e.kind === 'recovery' || e.method === 'waived' ? 'com.r' : 'tips.m'}.${e.method || 'bank'}`)}</span>}{e.reason && <span className="muted"> · {e.reason}</span>}{Number(e.base) > 0 && <span className="muted"> · {t('com.on', { v: formatKWD(e.base, lang) })}</span>}</div>
            <b className="money">{formatKWD(e.amount, lang)}</b>
            {(e.kind === 'payout' || e.kind === 'recovery') && (e.cancelled ? <span className="pill">{t('com.cancelled')}</span>
              : can('commission.correct') && <button className="btn sm ghost" onClick={() => { uSave.reset(); setUndo({ row: open, entry: e, reason: '', key: crypto.randomUUID() }); setOpen(null) }}>{t(rec({ entry: e }) ? 'com.cancelRec' : 'com.cancel')}</button>)}</div>)}</div></div>)}
        {open && open.payments.length + open.earned.length === 0 && <div className="empty">{t('common.empty')}</div>}
      </Dialog>

      <Dialog open={!!undo} title={undo ? `${t(rec(undo) ? 'com.cancelRec' : 'com.cancel')}: ${name(undo.row)}` : ''} onClose={() => setUndo(null)} busy={uSave.busy} submitLabel={t(rec(undo) ? 'com.cancelRecYes' : 'com.cancelYes')}
        onSubmit={() => uSave.save({ path: `/staff/${undo!.row.staff_id}/commission-entries/${undo!.entry.id}/cancel`, idempotencyKey: undo!.key, body: { reason: undo!.reason } })}>
        {undo && <>
          <div>{t(rec(undo) ? 'com.cancelRecWhat' : 'com.cancelWhat', { v: formatKWD(undo.entry.amount.replace('-', ''), lang) })}</div>
          <div className="cap muted">{t(`com.${rec(undo) ? 'cr' : 'c'}.${undo.entry.method || 'bank'}`)}</div>
          <label className="field">{t('com.reason')}<input className="input" maxLength={300} value={undo.reason} onChange={(e) => setUndo({ ...undo, reason: e.target.value })} required /></label>
          <ErrorText error={uSave.error} />
        </>}
      </Dialog>

      <Dialog open={!!back} title={back ? `${t('com.recover')}: ${name(back.row)}` : ''} onClose={() => setBack(null)} busy={bSave.busy}
        onSubmit={() => bSave.save({ path: `/staff/${back!.row.staff_id}/commission-recovery`, idempotencyKey: back!.key, body: { amount: back!.amount, method: back!.method, reference: back!.reference, reason: back!.reason, bank_id: back!.bank_id, branch_id: back!.branch } })}>
        {back && <>
          <div className="small muted">{t('com.recoverHelp', { v: formatKWD(back.row.balance.replace('-', ''), lang) })}</div>
          <div className="two">
            <label className="field">{t('inv.amount')}<input className="input" dir="ltr" inputMode="decimal" value={back.amount} onChange={(e) => setBack({ ...back, amount: e.target.value })} required /></label>
            <label className="field">{t('com.how')}<select className="input" value={back.method} onChange={(e) => setBack({ ...back, method: e.target.value })}>
              {['cash', 'bank', 'payroll', ...(can('commission.correct') ? ['waived'] : [])].map((m) => <option key={m} value={m}>{t(`com.r.${m}`)}</option>)}</select></label>
          </div>
          {branches.length > 1 && <label className="field">{t('com.branch')}<select className="input" value={back.branch} onChange={(e) => setBack({ ...back, branch: Number(e.target.value), bank_id: null })}>
            {branches.map((b) => <option key={b.id} value={b.id}>{(lang === 'en' && b.name_en) || b.name_ar}</option>)}</select></label>}
          {back.method === 'bank' && <label className="field">{t('pos.transferRef')}<input className="input" dir="ltr" value={back.reference} onChange={(e) => setBack({ ...back, reference: e.target.value })} required /></label>}
          {back.method === 'bank' && <BankPick entity={branches.find((b) => b.id === back.branch)?.legal_entity} value={back.bank_id} onChange={(bank_id) => setBack({ ...back, bank_id })} />}
          {back.method !== 'bank' && <label className="field">{t('com.reason')}<input className="input" maxLength={300} value={back.reason} onChange={(e) => setBack({ ...back, reason: e.target.value })} required={back.method === 'waived'} /></label>}
          <div className="cap muted">{t(`com.rh.${back.method}`)}</div>
          <ErrorText error={bSave.error} />
        </>}
      </Dialog>

      <Dialog open={!!pay} title={pay ? `${t('com.pay')}: ${name(pay.row)}` : ''} onClose={() => setPay(null)} busy={busy}
        onSubmit={() => save({ path: `/staff/${pay!.row.staff_id}/payout`, idempotencyKey: pay!.key, body: { amount: pay!.amount, method: pay!.method, reference: pay!.reference, bank_id: pay!.bank_id, branch_id: branch?.id } })}>
        {pay && <>
          <div className="small muted">{t('com.payHelp', { month: formatKWD(pay.row.month, lang), balance: formatKWD(pay.row.balance, lang) })}</div>
          <div className="two">
            <label className="field">{t('inv.amount')}<input className="input" dir="ltr" inputMode="decimal" value={pay.amount} onChange={(e) => setPay({ ...pay, amount: e.target.value })} required /></label>
            <label className="field">{t('tips.method')}<select className="input" value={pay.method} onChange={(e) => setPay({ ...pay, method: e.target.value })}>
              {['cash', 'bank', 'payroll'].map((m) => <option key={m} value={m}>{t(`tips.m.${m}`)}</option>)}</select></label>
          </div>
          {pay.method !== 'cash' && <label className="field">{t('pos.transferRef')}<input className="input" dir="ltr" value={pay.reference} onChange={(e) => setPay({ ...pay, reference: e.target.value })} required={pay.method === 'bank'} /></label>}
          {pay.method === 'bank' && <BankPick entity={branch?.legal_entity} value={pay.bank_id} onChange={(bank_id) => setPay({ ...pay, bank_id })} />}
          <div className="cap muted">{t(`tips.h.${pay.method}`)}</div>
          <ErrorText error={error} />
        </>}
      </Dialog>
    </>
  )
}
