/** Import center: choose what, upload, match the columns, check, then import. Nothing is saved before the last step. */
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, openFile, upload } from '../api/client'
import { useBranch } from '../branch'
import { ErrorText } from '../components/ErrorText'
import { useSave } from '../components/hooks'
import { Head, Icon, nameOf, Stat } from '../components/ui'
import { useBuyingSettings } from '../stock/settings'

type Kind = { code: string; needs_branch: boolean; all_or_nothing: boolean; columns: { key: string; name_ar: string; name_en: string; required: boolean }[] }
type Job = {
  id: number; kind: string; filename: string; status: 'uploaded' | 'checking' | 'checked' | 'running' | 'done' | 'failed'; headers: string[]; row_count: number; mapping: Record<string, number>
  options: Record<string, unknown>; progress: number; result: { created?: number; updated?: number; skipped?: number; error_count?: number; error?: string }; errors: { row: number; code: string; value: string }[]
  sample: string[][]; created_by: string; created_at: string
}
const BUSY = ['checking', 'running']

export default function Imports() {
  const { t, i18n } = useTranslation()
  const kinds = useQuery({ queryKey: ['imp-kinds'], queryFn: () => api<Kind[]>('/imports/kinds') })
  const jobs = useQuery({ queryKey: ['imp-jobs'], queryFn: () => api<Job[]>('/imports') })
  const [open, setOpen] = useState<number | null>(null)
  const [kind, setKind] = useState('products')
  const [err, setErr] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)
  const ref = useRef<HTMLInputElement>(null)
  const qc = useQueryClient()
  const send = async (f: File) => {
    setErr(null); setBusy(true)
    const body = new FormData(); body.append('file', f); body.append('kind', kind)
    try { const j = await upload<Job>('/imports', body); qc.setQueryData(['imp-job', j.id], j); qc.invalidateQueries({ queryKey: ['imp-jobs'] }); setOpen(j.id) } catch (e) { setErr(e) } finally { setBusy(false) }
  }
  if (open !== null) return <JobView id={open} kinds={kinds.data ?? []} onClose={() => { setOpen(null); qc.invalidateQueries({ queryKey: ['imp-jobs'] }) }} />
  return <>
    <Head title={t('impc.title')} sub={t('impc.sub')} />
    <ErrorText error={kinds.error ?? err} />
    <section className="card" style={{ marginBottom: 16 }}>
      <label className="field">{t('impc.what')}<select className="input" value={kind} onChange={(e) => setKind(e.target.value)}>{kinds.data?.map((x) => <option key={x.code} value={x.code}>{t(`impc.kind.${x.code}`)}</option>)}</select></label>
      <div className="row"><button className="btn" onClick={() => openFile(`/imports/templates/${kind}?lang=${i18n.language}`).catch(setErr)}><Icon name="file" />{t('impc.template')}</button>
        <input ref={ref} type="file" accept=".xlsx,.csv" hidden onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ''; if (f) send(f) }} />
        <button className="btn primary" disabled={busy || !kinds.data?.length} onClick={() => ref.current?.click()}><Icon name="plus" />{busy ? t('common.loading') : t('impc.upload')}</button></div>
    </section>
    <h2>{t('impc.history')}</h2>
    <div className="tw"><table><thead><tr><th>{t('impc.what')}</th><th>{t('impc.file')}</th><th className="n">{t('impc.rows')}</th><th>{t('impc.state')}</th><th>{t('impc.by')}</th><th /></tr></thead>
      <tbody>{jobs.data?.map((j) => <tr key={j.id}><td>{t(`impc.kind.${j.kind}`)}</td><td><bdi>{j.filename}</bdi></td><td className="n num">{j.row_count}</td>
        <td><span className={`pill ${j.status === 'done' ? 'good' : j.status === 'failed' ? 'bad' : 'mute'}`}>{t(`impc.status.${j.status}`)}</span></td><td className="small">{j.created_by}</td>
        <td><button className="btn sm" onClick={() => setOpen(j.id)}>{t('ret.view')}</button></td></tr>)}
        {jobs.data?.length === 0 && <tr><td colSpan={6} className="empty">{t('impc.none')}</td></tr>}</tbody></table></div>
  </>
}

function JobView({ id, kinds, onClose }: { id: number; kinds: Kind[]; onClose: () => void }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language
  const qc = useQueryClient()
  const { branch } = useBranch()
  const q = useQuery({ queryKey: ['imp-job', id], queryFn: () => api<Job>(`/imports/${id}`), refetchInterval: (x) => (x.state.data && BUSY.includes(x.state.data.status) ? 1500 : false) })
  const [map, setMap] = useState<Record<string, number> | null>(null)
  const [update, setUpdate] = useState(false)
  const [repeat, setRepeat] = useState(false)
  const { settings } = useBuyingSettings()
  const [err, setErr] = useState<unknown>(null)
  const { save, busy, error } = useSave<Job>([['r-products'], ['r-cats'], ['r-brands'], ['r-units'], ['products'], ['suppliers'], ['customers']], (j) => qc.setQueryData(['imp-job', id], j))
  const j = q.data, kind = kinds.find((k) => k.code === j?.kind)
  if (!j || !kind) return <><p className="muted">{t('common.loading')}</p><ErrorText error={q.error} /></>
  const m = map ?? j.mapping
  const missing = kind.columns.filter((c) => c.required && m[c.key] === undefined)
  const working = busy || BUSY.includes(j.status)
  const check = () => { setErr(null); setMap(null); save({ path: `/imports/${id}/check`, body: { mapping: m, update_existing: update, allow_repeat: repeat, branch_id: kind.needs_branch ? branch?.id : null } }) }
  const errors = j.result.error_count ?? 0
  return <>
    <Head title={t(`impc.kind.${j.kind}`)} sub={`${j.filename} · ${t('impc.nRows', { n: j.row_count })}`}><button className="btn" onClick={onClose}>{t('common.back')}</button></Head>
    {BUSY.includes(j.status) && <div className="card" role="status"><p>{t(`impc.status.${j.status}`)}</p><progress style={{ width: '100%' }} max={j.row_count} value={j.progress} /></div>}
    {j.status !== 'uploaded' && !BUSY.includes(j.status) && <>
      <div className="grid stats" style={{ marginBottom: 12 }}><Stat label={t(j.status === 'done' ? 'impc.created' : 'impc.willCreate')} value={j.result.created ?? 0} /><Stat label={t('impc.updated')} value={j.result.updated ?? 0} />
        <Stat label={t('impc.skipped')} value={j.result.skipped ?? 0} /><Stat label={t('impc.problems')} value={errors} /></div>
      <p><b>{t(`impc.after.${j.status}`)}</b></p>
      {j.result.error && <p style={{ color: 'var(--danger)' }}>{t(`errors.${j.result.error}`)}</p>}</>}
    {errors > 0 && <div className="card" style={{ marginBottom: 12 }}><div className="head"><h2>{t('impc.problems')}</h2>{j.sample.length > 0 && <button className="btn sm" onClick={() => openFile(`/imports/${id}/errors`).catch(setErr)}><Icon name="file" />{t('impc.errorFile')}</button>}</div>
      <div className="tw" style={{ maxHeight: 260, overflow: 'auto' }}><table><tbody>{j.errors.map((e, i) => <tr key={i}><td className="num">{t('impc.row', { n: e.row })}</td><td>{t(`impc.code.${e.code}`, { defaultValue: t(`errors.${e.code}`) })}</td><td className="muted"><bdi>{e.value}</bdi></td></tr>)}</tbody></table></div></div>}
    {j.status !== 'done' && !BUSY.includes(j.status) && <section className="card">
      <h2>{t('impc.columns')}</h2><p className="small muted">{t('impc.columnsHelp')}</p>
      <div className="grid" style={{ gridTemplateColumns: 'repeat(auto-fill,minmax(200px,1fr))', gap: 8 }}>{kind.columns.map((c) => <label className="field" key={c.key}>{nameOf(c, lang)}{c.required && ' *'}
        <select className="input" value={m[c.key] ?? ''} onChange={(e) => { const n = Object.fromEntries(Object.entries(m).filter(([k, v]) => k !== c.key && String(v) !== e.target.value)); if (e.target.value !== '') n[c.key] = Number(e.target.value); setMap(n) }}>
          <option value="">—</option>{j.headers.map((h, i) => <option key={i} value={i}>{h || `#${i + 1}`}</option>)}</select></label>)}</div>
      {j.sample.length > 0 && <div className="tw" style={{ marginBlock: 10 }}><table><thead><tr>{j.headers.map((h, i) => <th key={i}>{h}</th>)}</tr></thead><tbody>{j.sample.slice(0, 5).map((r, i) => <tr key={i}>{r.map((v, n) => <td key={n}><bdi>{v}</bdi></td>)}</tr>)}</tbody></table></div>}
      {j.kind === 'products' && <label className="chk">{t('impc.update')}<input type="checkbox" className="sw" checked={update} onChange={(e) => setUpdate(e.target.checked)} /></label>}
      <label className="chk">{t('impc.repeat')}<input type="checkbox" className="sw" checked={repeat} onChange={(e) => setRepeat(e.target.checked)} /></label>
      {j.kind === 'opening_stock' && settings.costing !== 'average' && <p className="small muted">{t('impc.oldestFirst')}</p>}
      {kind.needs_branch && branch && <p className="small">{t('impc.toBranch', { name: nameOf(branch, lang) })}</p>}
      {missing.length > 0 && <p className="small" style={{ color: 'var(--danger)' }}>{t('impc.missing', { names: missing.map((c) => nameOf(c, lang)).join('، ') })}</p>}
      <div className="row"><button className={j.status === 'checked' ? 'btn' : 'btn primary'} disabled={working || missing.length > 0} onClick={check}>{t('impc.check')}</button>
        {j.status === 'checked' && map === null && (j.result.created ?? 0) + (j.result.updated ?? 0) > 0 && !(errors > 0 && kind.all_or_nothing) &&
          <button className="btn primary" disabled={working} onClick={() => save({ path: `/imports/${id}/commit`, body: { skip_errors: errors > 0 } })}>{errors > 0 ? t('impc.commitSkip', { n: errors }) : t('impc.commit')}</button>}</div>
    </section>}
    <ErrorText error={error ?? err} />
  </>
}
