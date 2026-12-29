/** The chart of accounts as a tree: open and close a group, add under any account, change the number, the name and the place. */
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { ErrorText } from '../components/ErrorText'
import { useSave } from '../components/hooks'
import { Dialog, Icon, nameOf, useToast } from '../components/ui'
import { formatKWD } from '../money'
import type { Named } from './common'

export type Acc = Named & { id: number; code: string; type: string; parent: number | null; is_postable: boolean; is_control: boolean; is_active: boolean; bank: boolean; takes_transfers: boolean; used: boolean; own: string; total: string }
type Form = { id: number | null; code: string; name_ar: string; name_en: string; parent_id: string; type: string; is_postable: boolean; is_active: boolean; follow: '' | 'yes' | 'no'; takes_transfers: boolean }

const TYPES = ['asset', 'liability', 'equity', 'revenue', 'expense']
const CODE = '[0-9][0-9.\\-]*'

/** The next free number under an account: after its last one, or the account's own number and 01. */
export function nextCode(accounts: Pick<Acc, 'id' | 'code' | 'parent'>[], parent: number | null): string {
  const taken = new Set(accounts.map((a) => a.code))
  const p = accounts.find((a) => a.id === parent)
  const last = accounts.filter((a) => a.parent === parent && /^\d{1,15}$/.test(a.code) && (!p || a.code.startsWith(p.code))).map((a) => Number(a.code)).sort((a, b) => b - a)[0]
  let n = last ? String(last + 1) : p ? `${p.code}${p.code.length < 2 ? '1' : '01'}` : '1'
  while (taken.has(n) && /^\d{1,15}$/.test(n)) n = String(Number(n) + 1)
  return n.slice(0, 20)
}

/** Everything under an account with the number each would get when the account goes from `from` to `to`: those that start with its number follow it. */
export function renumbered<T extends Pick<Acc, 'id' | 'code' | 'parent'>>(accounts: T[], id: number, from: string, to: string): { a: T; code: string }[] {
  return accounts.filter((a) => a.parent === id).flatMap((a) => [{ a, code: a.code.startsWith(from) ? to + a.code.slice(from.length) : a.code }, ...renumbered(accounts, a.id, from, to)])
}

export function AccountTree({ q, accounts, roles, edit, onRules }: { q: string; accounts: Acc[]; roles: Map<number, string[]>; edit: boolean; onRules: () => void }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const toast = useToast()
  const [shut, setShut] = useState<Set<number>>(new Set())
  const [find, setFind] = useState('')
  const [form, setForm] = useState<Form | null>(null)
  const s = useSave<unknown>([['acc-setup'], ['accounts'], ['banks'], ['treasury']], () => { setForm(null); toast(t('common.saved')) })
  const of = new Map(accounts.map((a) => [a.id, a]))
  const kids = new Map<number | null, Acc[]>()
  for (const a of accounts) kids.set(a.parent, [...(kids.get(a.parent) ?? []), a])
  const above = (a: Acc): Acc[] => { const p = a.parent ? of.get(a.parent) : undefined; return p ? [...above(p), p] : [] }

  const words = find.trim().toLowerCase()
  const hits = words ? new Set(accounts.filter((a) => `${a.code} ${a.name_ar} ${a.name_en}`.toLowerCase().includes(words)).flatMap((a) => [a.id, ...above(a).map((x) => x.id)])) : null
  const rows: { a: Acc; depth: number; subs: number }[] = []
  const walk = (parent: number | null, depth: number) => { for (const a of kids.get(parent) ?? []) { if (hits && !hits.has(a.id)) continue
    rows.push({ a, depth, subs: kids.get(a.id)?.length ?? 0 }); if (hits || !shut.has(a.id)) walk(a.id, depth + 1) } }
  walk(null, 0)

  const groups = accounts.filter((a) => (kids.get(a.id)?.length ?? 0) > 0)
  const toggle = (id: number) => setShut((x) => { const y = new Set(x); if (!y.delete(id)) y.add(id); return y })
  const add = (p: Acc | null) => { s.reset(); setForm({ id: null, code: nextCode(accounts, p?.id ?? null), name_ar: '', name_en: '', parent_id: p ? String(p.id) : '', type: p?.type ?? 'asset', is_postable: !!p, is_active: true, follow: '', takes_transfers: false }) }
  const open = (a: Acc) => { s.reset(); setForm({ id: a.id, code: a.code, name_ar: a.name_ar, name_en: a.name_en, parent_id: a.parent ? String(a.parent) : '', type: a.type, is_postable: a.is_postable, is_active: a.is_active, follow: '', takes_transfers: a.takes_transfers }) }
  const places = form ? accounts.filter((a) => a.is_active && !a.is_control && (form.id === null || (a.type === form.type && a.id !== form.id && !above(a).some((x) => x.id === form.id)))) : []
  const parent = form?.parent_id ? of.get(Number(form.parent_id)) : undefined
  const was = form?.id ? of.get(form.id) : undefined
  const under = form && was && form.code && form.code !== was.code ? renumbered(accounts, was.id, was.code, form.code) : []
  const moving = under.filter((x) => x.code !== x.a.code)
  const fixed = new Set(accounts.filter((a) => a.id !== was?.id && !moving.some((x) => x.a.id === a.id)).map((a) => a.code))
  const clash = (code: string) => fixed.has(code) || code.length > 20 || code === form?.code
  const set = (x: Partial<Form>) => setForm((f) => f && { ...f, ...x })
  const save = () => { if (!form) return
    const body = { code: form.code, name_ar: form.name_ar, name_en: form.name_en, parent_id: form.parent_id ? Number(form.parent_id) : null }
    s.save(form.id === null ? { path: `/accounting/setup/accounts${q}`, body: { ...body, type: parent?.type ?? form.type, is_postable: form.is_postable } }
      : { path: `/accounting/setup/accounts/${form.id}${q}`, method: 'PATCH', body: { ...body, is_active: form.is_active, ...(was?.bank && form.takes_transfers !== was.takes_transfers ? { takes_transfers: form.takes_transfers } : {}), ...(form.follow === 'yes' ? { subs: moving.map((x) => ({ id: x.a.id, code: x.code })) } : {}) } }) }

  return <><div className="row" style={{ marginBottom: 12 }}><input className="input" type="search" style={{ maxWidth: 260 }} placeholder={t('acr.find')} aria-label={t('acr.find')} value={find} onChange={(e) => setFind(e.target.value)} />
    <button type="button" className="btn sm" onClick={() => setShut(new Set())}>{t('acr.openAll')}</button><button type="button" className="btn sm" onClick={() => setShut(new Set(groups.map((a) => a.id)))}>{t('acr.closeAll')}</button><span className="grow" />
    {edit && <button type="button" className="btn primary" onClick={() => add(null)}><Icon name="plus" />{t('acr.addTop')}</button>}</div>
    <div className="tw"><table><thead><tr><th>{t('acr.name')}</th><th>{t('acr.type')}</th><th className="n">{t('acr.balance')}</th><th /></tr></thead><tbody>{rows.map(({ a, depth, subs }) => <tr key={a.id}>
      <td style={{ paddingInlineStart: 8 + depth * 22 }}>{subs > 0 ? <button type="button" className="btn ghost sm" style={{ minWidth: 30, padding: 2 }} aria-expanded={!!hits || !shut.has(a.id)} aria-label={nameOf(a, lang)} onClick={() => toggle(a.id)}>{hits || !shut.has(a.id) ? '−' : '+'}</button> : <span style={{ display: 'inline-block', width: 30 }} />}
        {' '}<bdi className="num muted">{a.code}</bdi> {subs > 0 || !a.is_postable ? <b>{nameOf(a, lang)}</b> : nameOf(a, lang)} {subs > 0 && <span className="cap muted">({subs})</span>}
        {a.is_control && <span className="pill info">{t('acr.control')}</span>}{!a.is_active && <span className="pill mute">{t('acr.stopped')}</span>}{a.bank && a.takes_transfers && <span className="pill info">{t('bank.takes')}</span>}</td>
      <td>{t(`acr.ty.${a.type}`)}</td><td className="n money">{formatKWD(a.total, lang)}{subs > 0 && a.own !== '0.000' && <div className="cap muted">{t('acr.onItself', { a: formatKWD(a.own, lang) })}</div>}</td>
      <td className="n" style={{ whiteSpace: 'nowrap' }}>{edit && <>{a.is_active && !a.is_control && <button type="button" className="btn ghost sm" onClick={() => add(a)}><Icon name="plus" />{t('acr.addUnder')}</button>}<button type="button" className="btn ghost sm" onClick={() => open(a)}>{t('common.edit')}</button></>}</td></tr>)}
      {!rows.length && <tr><td colSpan={4} className="empty">{t('common.empty')}</td></tr>}</tbody></table></div>
    <Dialog open={!!form} title={form?.id ? `${of.get(form.id)?.code} — ${nameOf(of.get(form.id)!, lang)}` : parent ? t('acr.newUnder', { a: nameOf(parent, lang) }) : t('acr.addAccount')} onClose={() => setForm(null)} busy={s.busy} onSubmit={save}>
      {form && <><label className="field">{t('acr.under')}<select className="input" value={form.parent_id} onChange={(e) => { const id = e.target.value; set({ parent_id: id, type: of.get(Number(id))?.type ?? form.type, ...(form.id === null ? { code: nextCode(accounts, id ? Number(id) : null) } : {}) }) }}>
          <option value="">{t('acr.top')}</option>{places.map((a) => <option key={a.id} value={a.id}>{a.code} — {nameOf(a, lang)}</option>)}</select></label>
        {was?.used && form.parent_id !== String(was.parent ?? '') && <div className="notice"><Icon name="info" /><span>{t('acr.moveHelp')}</span></div>}
        {!form.parent_id && form.id === null && <label className="field">{t('acr.type')}<select className="input" value={form.type} onChange={(e) => set({ type: e.target.value })}>{TYPES.map((x) => <option key={x} value={x}>{t(`acr.ty.${x}`)}</option>)}</select><small className="muted">{t('acr.typeHelp')}</small></label>}
        <label className="field">{t('acr.code')}<input className="input" dir="ltr" required maxLength={20} pattern={CODE} value={form.code} onChange={(e) => set({ code: e.target.value, follow: '' })} />{form.id !== null && <small className="muted">{t('acr.codeHelp')}</small>}</label>
        {moving.length > 0 && <div className="card" style={{ marginBottom: 12 }}><b>{t('acr.followTitle', { n: moving.length })}</b>
          <div className="tw" style={{ maxHeight: 230, overflow: 'auto', marginBlock: 8 }}><table><thead><tr><th>{t('acr.name')}</th><th>{t('acr.oldCode')}</th><th>{t('acr.newCode')}</th></tr></thead><tbody>{under.map(({ a, code }) => <tr key={a.id}>
            <td>{nameOf(a, lang)}</td><td className="num"><bdi>{a.code}</bdi></td><td className="num">{code === a.code ? <span className="muted">{t('acr.same')}</span> : <><b><bdi>{code}</bdi></b>{clash(code) && <span className="pill bad">{t('acr.clash')}</span>}</>}</td></tr>)}</tbody></table></div>
          <label className="row"><input type="radio" name="follow" required checked={form.follow === 'yes'} disabled={moving.some((x) => clash(x.code))} onChange={() => set({ follow: 'yes' })} /><span>{t('acr.followYes')}</span></label>
          <label className="row"><input type="radio" name="follow" required checked={form.follow === 'no'} onChange={() => set({ follow: 'no' })} /><span>{t('acr.followNo', { a: was?.code })}</span></label></div>}
        <div className="two"><label className="field">{t('acr.nameAr')}<input className="input" required maxLength={150} value={form.name_ar} onChange={(e) => set({ name_ar: e.target.value })} /></label><label className="field">{t('acr.nameEn')}<input className="input" dir="ltr" maxLength={150} value={form.name_en} onChange={(e) => set({ name_en: e.target.value })} /></label></div>
        {form.id === null ? <label className="chk"><span>{t('acr.heading')}<small>{t('acr.headingHelp')}</small></span><input type="checkbox" className="sw" checked={!form.is_postable} onChange={(e) => set({ is_postable: !e.target.checked })} /></label>
          : <label className="chk"><span>{t('common.active')}<small>{t('acr.activeHelp')}</small></span><input type="checkbox" className="sw" checked={form.is_active} onChange={(e) => set({ is_active: e.target.checked })} /></label>}
        {was?.bank && form.is_active && <label className="chk"><span>{t('bank.takesHere')}<small>{t('bank.takesHelp')}</small></span><input type="checkbox" className="sw" checked={form.takes_transfers} onChange={(e) => set({ takes_transfers: e.target.checked })} /></label>}
        {form.id === null && parent && roles.get(parent.id)?.includes('BANK') && <div className="notice info"><Icon name="info" /><span>{t('bank.newHelp')}</span></div>}
        {form.id === null && parent && roles.has(parent.id) && !roles.get(parent.id)?.includes('BANK') && <div className="notice info"><Icon name="info" /><span>{t('acr.stillAbove', { a: nameOf(parent, lang) })} <button type="button" className="lnk" onClick={() => { setForm(null); onRules() }}>{t('acr.part.roles')}</button></span></div>}
        <ErrorText error={s.error} /></>}</Dialog></>
}
