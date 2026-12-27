/** For the platform accountant reviewing a customer's books: the latest entries, and taking back a manual one by a reversal.
 *  An entry made by a document is corrected on its document. */
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import { ErrorText } from '../components/ErrorText'
import { useSave } from '../components/hooks'
import { Dialog } from '../components/ui'
import { formatKWD, fromFils, toFils } from '../money'

type Entry = { id: number; number: string; entry_date: string; memo: string; source_type: string; reversal_of: number | null; reversed_by_id: number | null; lines: { line_no: number; account_code: string; debit: string; credit: string }[] }

export function EntryList({ entity }: { entity: number }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language as 'ar' | 'en'
  const q = useQuery({ queryKey: ['tb', 'entries', entity], queryFn: () => api<Entry[]>(`/accounting/journal-entries?legal_entity_id=${entity}`) })
  const [undo, setUndo] = useState<{ id: number; number: string; reason: string } | null>(null)
  const s = useSave<unknown>([['tb']], () => setUndo(null))
  return <section className="grid" style={{ marginTop: 14 }}><h2>{t('pbk.entries')}</h2><ErrorText error={q.error} />
    <div className="tw"><table><thead><tr><th>{t('pbk.number')}</th><th>{t('acc.date')}</th><th>{t('acc.memo')}</th><th>{t('pbk.accounts')}</th><th className="n">{t('pbk.amount')}</th><th></th></tr></thead>
      <tbody>{q.data?.map((e) => <tr key={e.id}><td><span className="code">{e.number}</span></td><td><bdi>{e.entry_date}</bdi></td><td>{e.memo}</td>
        <td className="small">{e.lines.map((l) => <div key={l.line_no}><bdi>{l.account_code}</bdi> {t(toFils(l.debit) ? 'acc.debit' : 'acc.credit')} <bdi>{toFils(l.debit) ? l.debit : l.credit}</bdi></div>)}</td>
        <td className="n num">{formatKWD(fromFils(e.lines.reduce((a, l) => a + toFils(l.debit), 0n)), lang)}</td>
        <td>{e.reversed_by_id ? <span className="pill mute">{t('pbk.reversed')}</span> : e.reversal_of ? <span className="pill mute">{t('pbk.reversal')}</span> : e.source_type ? <span className="cap muted">{t('pbk.byDocument')}</span>
          : <button type="button" className="btn sm ghost" onClick={() => { s.reset(); setUndo({ id: e.id, number: e.number, reason: '' }) }}>{t('pbk.reverse')}</button>}</td></tr>)}
        {q.data?.length === 0 && <tr><td colSpan={6} className="empty">{t('pbk.noEntries')}</td></tr>}</tbody></table></div>
    <Dialog open={!!undo} title={undo ? `${t('pbk.reverse')}: ${undo.number}` : ''} onClose={() => setUndo(null)} busy={s.busy} submitLabel={t('pbk.reverse')}
      onSubmit={() => s.save({ path: `/accounting/journal-entries/${undo!.id}/reverse`, body: { reason: undo!.reason } })}>
      <p className="small">{t('pbk.reverseHelp')}</p>
      <label className="field">{t('book.reason')}<input className="input" minLength={3} required value={undo?.reason ?? ''} onChange={(e) => setUndo({ ...undo!, reason: e.target.value })} /></label>
      <ErrorText error={s.error} />
    </Dialog></section>
}
