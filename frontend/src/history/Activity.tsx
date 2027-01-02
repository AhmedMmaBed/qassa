/** "سجل النشاط": everything that happened in the company, newest first, narrowed by person, kind, branch and days. The server leaves out what this person may not see. */
import { useInfiniteQuery, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import { useBranch } from '../branch'
import { ErrorText } from '../components/ErrorText'
import { Head } from '../components/ui'
import { HistoryList, type HistoryRow } from './History'

type Page = { rows: HistoryRow[]; next: number | null }
const NONE = { who: '', area: '', branch_id: '', start: '', end: '' }
const today = () => new Date().toLocaleDateString('en-CA', { timeZone: 'Asia/Kuwait' })      // the calendar's day, like the times of the rows

export default function Activity() {
  const { t, i18n } = useTranslation()
  const { branch, branches, company } = useBranch()
  const first = { ...NONE, branch_id: !company && branch ? String(branch.id) : '' }
  const [f, setF] = useState(first)
  const set = (k: keyof typeof NONE) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value })
  const order = !!f.start && !!f.end && f.start > f.end
  const choices = useQuery({ queryKey: ['history-choices'], queryFn: () => api<{ areas: string[]; people: { id: number; name: string }[] }>('/history/choices') })
  const q = useInfiniteQuery({ queryKey: ['history-log', f], enabled: !order, gcTime: 0, initialPageParam: null as number | null, getNextPageParam: (p: Page) => p.next,
    queryFn: ({ pageParam }) => api<Page>('/history?' + new URLSearchParams([...Object.entries(f).filter(([, v]) => v), ...(pageParam ? [['before', String(pageParam)]] : [])])) })
  const rows = q.data?.pages.flatMap((p) => p.rows) ?? []
  const name = (b: { name_ar: string; name_en: string }) => (i18n.language === 'ar' ? b.name_ar : b.name_en || b.name_ar)
  const place = (id: number) => { const b = branches.find((x) => x.id === id); return b ? name(b) : '' }
  return <>
    <Head title={t('hist.log.title')} sub={t('hist.log.sub')} />
    <div className="card row" style={{ marginBottom: 14, alignItems: 'flex-end' }}>
      <label className="field">{t('hist.log.person')}<select className="input" value={f.who} onChange={set('who')}>
        <option value="">{t('hist.log.anyone')}</option>{choices.data?.people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}<option value="support">{t('hist.who.support')}</option></select></label>
      <label className="field">{t('hist.log.area')}<select className="input" value={f.area} onChange={set('area')}>
        <option value="">{t('hist.log.all')}</option>{choices.data?.areas.filter((a) => i18n.exists(`hist.log.areas.${a}`)).map((a) => <option key={a} value={a}>{t(`hist.log.areas.${a}`)}</option>)}</select></label>
      {branches.length > 1 && <label className="field">{t('hist.log.branch')}<select className="input" value={f.branch_id} onChange={set('branch_id')}>
        <option value="">{t('nav.allBranchesSub')}</option>{branches.map((b) => <option key={b.id} value={b.id}>{name(b)}</option>)}</select></label>}
      <label className="field">{t('hist.log.from')}<input className="input" type="date" max={f.end || today()} value={f.start} onChange={set('start')} /></label>
      <label className="field">{t('hist.log.to')}<input className="input" type="date" min={f.start} max={today()} value={f.end} onChange={set('end')} /></label>
      {Object.values(f).some(Boolean) && <button type="button" className="btn" onClick={() => setF(NONE)}>{t('hist.log.clear')}</button>}
      {order && <div className="small" role="alert">{t('rep.bad.order')}</div>}
    </div>
    <ErrorText error={q.error ?? choices.error} />
    {!order && q.isPending && <p className="muted">{t('common.loading')}</p>}
    {!order && rows.length > 0 && <div className="card"><HistoryList rows={rows} place={branches.length > 1 ? place : undefined} /></div>}
    {!order && q.data && rows.length === 0 && <div className="empty">{t(q.hasNextPage ? 'hist.log.keepLooking' : 'hist.log.none')}</div>}
    {!order && q.hasNextPage && <div className="row" style={{ justifyContent: 'center', marginTop: 14 }}>
      <button type="button" className="btn" disabled={q.isFetchingNextPage} onClick={() => q.fetchNextPage()}>{q.isFetchingNextPage ? t('common.loading') : t('hist.log.older')}</button></div>}
  </>
}
