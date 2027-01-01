import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { api, ApiError } from '../api/client'
import { useAuth } from '../auth'
import { ErrorText } from '../components/ErrorText'
import { useSave } from '../components/hooks'
import { Dialog, Head, Icon, nameOf, useToast } from '../components/ui'
import { PictureButton } from '../shop/PictureButton'
import { asked, blank, move, wear, type Draft, type Field, type Section, type Theme, type Value, type Words } from '../shop/design'
import { useDraft, type Kept } from '../shop/useDraft'

type Picture = { id: number; key: string; image_url: string }
type Choices = { themes: Theme[]; look: { font: string[]; corners: string[] }; kinds: Record<string, Field[]>; most: number; categories: { id: number; name_ar: string; name_en: string }[]; pictures: Picture[]; published: { id: number; theme: string; at: string; by: string }[] }
const CHOICES = ['shop', 'design', 'choices']
const TABS = ['theme', 'look', 'sections', 'versions'] as const

/** Buttons of which one is pressed. */
function Pick({ label, values, value, off, name, onPick }: { label: string; values: string[]; value: string; off: boolean; name: (v: string, i: number) => string; onPick: (v: string) => void }) {
  return <div className="field" role="group" aria-label={label}>{label}<div className="row" style={{ flexWrap: 'wrap', gap: 6 }}>{values.map((v, i) => <button type="button" key={v} className={`btn sm ${v === value ? 'primary' : ''}`} aria-pressed={v === value} disabled={off} onClick={() => onPick(v)}>{name(v, i)}</button>)}</div></div>
}

function Pictures({ all, chosen, most, onPick, onClose }: { all: Picture[]; chosen: string[]; most: number; onPick: (keys: string[]) => void; onClose: () => void }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const drop = useSave([CHOICES])
  const press = (key: string) => {
    if (most === 1) { onPick([key]); onClose() } else if (chosen.includes(key)) onPick(chosen.filter((k) => k !== key)); else if (chosen.length < most) onPick([...chosen, key])
  }
  return <Dialog open title={t('design.pictures')} onClose={onClose}>
    <PictureButton<Picture> path="/shop/design/pictures" onDone={(p) => { qc.invalidateQueries({ queryKey: CHOICES }); press(p.key) }} />
    <ErrorText error={drop.error} />
    {!all.length && <p className="muted">{t('design.noPictures')}</p>}
    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill,minmax(110px,1fr))', gap: 10 }}>{all.map((p) => <span key={p.id} style={{ display: 'grid', gap: 4 }}>
      <button type="button" aria-pressed={chosen.includes(p.key)} aria-label={t('design.choose')} onClick={() => press(p.key)} style={{ padding: 0, border: `3px solid ${chosen.includes(p.key) ? 'var(--brand-700)' : 'var(--line)'}`, borderRadius: 12, overflow: 'hidden', cursor: 'pointer', background: 'none' }}><img src={p.image_url} alt="" loading="lazy" style={{ width: '100%', aspectRatio: '1', objectFit: 'cover', display: 'block' }} /></button>
      <button type="button" className="btn sm ghost" disabled={drop.busy} onClick={() => drop.save({ path: `/shop/design/pictures/${p.id}`, method: 'DELETE' })}>{t('common.delete')}</button></span>)}</div>
  </Dialog>
}

function FieldInput({ f, v, off, choices, onChange }: { f: Field; v: Value; off: boolean; choices: Choices; onChange: (v: Value) => void }) {
  const { t, i18n } = useTranslation()
  const [open, setOpen] = useState(false)
  const label = t(`design.f.${f.key}`)
  if (f.kind === 'words') {
    const w = v as Words
    const box = (lang: 'ar' | 'en') => { const p = { className: 'input', dir: lang === 'ar' ? 'rtl' : 'ltr', maxLength: f.max, disabled: off, value: w[lang], 'aria-label': `${label} ${t(`design.${lang}`)}`, placeholder: t(`design.${lang}`) }
      return f.long ? <textarea {...p} rows={3} onChange={(e) => onChange({ ...w, [lang]: e.target.value })} /> : <input {...p} onChange={(e) => onChange({ ...w, [lang]: e.target.value })} /> }
    return <div className="field">{label}{box('ar')}{box('en')}</div>
  }
  if (f.kind === 'choice') return <Pick label={label} values={f.values!} value={v as string} off={off} name={(x) => t(`design.c.${f.key}.${x}`)} onPick={onChange} />
  if (f.kind === 'category') return <label className="field">{label}<select className="input" disabled={off} value={(v as number | null) ?? ''} onChange={(e) => onChange(Number(e.target.value) || null)}><option value="">—</option>{choices.categories.map((c) => <option key={c.id} value={c.id}>{nameOf(c, i18n.language)}</option>)}</select></label>
  if (f.kind === 'goto') return <label className="field">{label}<select className="input" disabled={off} value={v as string} onChange={(e) => onChange(e.target.value)}><option value="">{t('design.toProducts')}</option><option value="whatsapp">{t('design.toWhatsapp')}</option>{choices.categories.map((c) => <option key={c.id} value={`c/${c.id}`}>{t('design.toCategory', { name: nameOf(c, i18n.language) })}</option>)}</select></label>
  const keys = Array.isArray(v) ? v : v ? [v as string] : []
  const put = (k: string[]) => onChange(f.kind === 'picture' ? k[0] ?? '' : k)
  return <div className="field">{label}<div className="row" style={{ flexWrap: 'wrap', gap: 8 }}>
    {keys.map((k) => { const p = choices.pictures.find((x) => x.key === k); return p && <span key={k} style={{ position: 'relative' }}><img src={p.image_url} alt="" style={{ width: 76, height: 76, objectFit: 'cover', borderRadius: 10, display: 'block' }} />
      {!off && <button type="button" className="btn sm" aria-label={t('common.delete')} style={{ position: 'absolute', insetBlockStart: 2, insetInlineEnd: 2, padding: 2 }} onClick={() => put(keys.filter((x) => x !== k))}><Icon name="close" /></button>}</span> })}
    {!off && <button type="button" className="btn sm" onClick={() => setOpen(true)}>{t('design.choose')}</button>}</div>
    {open && <Pictures all={choices.pictures} chosen={keys} most={f.max ?? 1} onPick={put} onClose={() => setOpen(false)} />}</div>
}

function Sections({ d, off, choices, at, onAt, onChange }: { d: Draft; off: boolean; choices: Choices; at: string; onAt: (id: string) => void; onChange: (d: Draft) => void }) {
  const { t, i18n } = useTranslation()
  const [held, setHeld] = useState<number | null>(null)
  const [over, setOver] = useState<number | null>(null)
  const rows = d.sections
  const put = (sections: Section[]) => onChange({ ...d, sections })
  const edit = (s: Section, x: Partial<Section>) => put(rows.map((r) => r.id === s.id ? { ...r, ...x } : r))
  const title = (s: Section) => { const w = (s.values.title ?? s.values.one) as Words | undefined; return (i18n.language === 'en' && w?.en) || w?.ar || '' }
  return <>
    <p className="small muted" style={{ margin: 0 }}>{t('design.sectionsHelp')}</p>
    {rows.map((s, i) => <div key={s.id} onDragOver={(e) => { if (held !== null) { e.preventDefault(); setOver(i) } }} onDrop={(e) => { e.preventDefault(); if (held !== null) put(move(rows, held, i)); setHeld(null); setOver(null) }}
      style={{ border: '1px solid var(--line)', borderRadius: 12, outline: over === i && held !== i ? '2px solid var(--brand-700)' : undefined, opacity: held === i ? .5 : 1 }}>
      <div className="row" draggable={!off} onDragStart={(e) => { e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', s.id); setHeld(i) }} onDragEnd={() => { setHeld(null); setOver(null) }} style={{ gap: 4, padding: '6px 8px', cursor: off ? undefined : 'grab' }}>
        {!off && <span aria-hidden="true" className="muted" style={{ padding: '0 4px' }}>⠿</span>}
        <button type="button" className="btn sm ghost" style={{ flex: 1, minWidth: 0, justifyContent: 'start', textAlign: 'start' }} aria-expanded={at === s.id} onClick={() => onAt(at === s.id ? '' : s.id)}><span style={{ minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', opacity: s.on ? 1 : .5 }}><b>{t(`design.k.${s.type}`)}</b> <span className="small muted">{title(s)}</span></span></button>
        {!off && <><button type="button" className="btn sm ghost" disabled={!i} aria-label={t('design.up')} onClick={() => put(move(rows, i, i - 1))}>↑</button><button type="button" className="btn sm ghost" disabled={i === rows.length - 1} aria-label={t('design.down')} onClick={() => put(move(rows, i, i + 1))}>↓</button></>}
        <input type="checkbox" className="sw" disabled={off} checked={s.on} aria-label={t('design.shown')} onChange={(e) => edit(s, { on: e.target.checked })} />
      </div>
      {at === s.id && <div style={{ display: 'grid', gap: 12, padding: 12, borderTop: '1px solid var(--line)' }}>
        {t(`design.kh.${s.type}`, '') && <p className="small muted" style={{ margin: 0 }}>{t(`design.kh.${s.type}`)}</p>}
        {choices.kinds[s.type]?.filter((f) => asked(f, s)).map((f) => <FieldInput key={f.key} f={f} v={s.values[f.key]} off={off} choices={choices} onChange={(v) => edit(s, { values: { ...s.values, [f.key]: v } })} />)}
        {!off && <button type="button" className="btn sm danger" style={{ justifySelf: 'start' }} onClick={() => { put(rows.filter((r) => r.id !== s.id)); onAt('') }}><Icon name="trash" />{t('design.remove')}</button>}
      </div>}
    </div>)}
    {!off && rows.length < choices.most && <label className="field">{t('design.add')}<select className="input" value="" onChange={(e) => { const s = blank(e.target.value, choices.kinds[e.target.value]); put([...rows, s]); onAt(s.id) }}><option value="" disabled>{t('design.addWhich')}</option>{Object.keys(choices.kinds).map((k) => <option key={k} value={k}>{t(`design.k.${k}`)}</option>)}</select></label>}
  </>
}

/** The draft as a visitor would see it, on the shop's own address. A computer's page is drawn at its full width and made smaller to fit. */
function Preview({ saves, at }: { saves: number; at: string }) {
  const { t } = useTranslation()
  const [how, setHow] = useState<'phone' | 'wide'>('phone')
  const [lang, setLang] = useState<'ar' | 'en'>('ar')
  const box = useRef<HTMLDivElement>(null)
  const [room, setRoom] = useState({ w: 600, h: 600 })
  const q = useQuery({ queryKey: ['shop', 'design', 'preview'], queryFn: () => api<{ url: string }>('/shop/design/preview', { method: 'POST' }), refetchInterval: 3 * 3600_000, refetchOnWindowFocus: false, retry: false, gcTime: 0 })
  useEffect(() => {
    if (!box.current) return
    const o = new ResizeObserver(([e]) => setRoom({ w: e.contentRect.width, h: e.contentRect.height }))
    o.observe(box.current)
    return () => o.disconnect()
  }, [])
  const width = how === 'phone' ? 390 : 1280
  const scale = Math.min(1, room.w / width)
  const src = q.data && `${q.data.url}${lang === 'en' ? 'en/' : ''}?n=${saves}${at ? `#s-${at}` : ''}`
  return <div style={{ display: 'grid', gridTemplateRows: 'auto 1fr', gap: 10, height: '100%', minHeight: 0 }}>
    <div className="row sb" style={{ flexWrap: 'wrap', gap: 8 }}>
      <span className="row" style={{ gap: 6 }}>{(['phone', 'wide'] as const).map((k) => <button key={k} className={`btn sm ${how === k ? 'primary' : ''}`} aria-pressed={how === k} onClick={() => setHow(k)}>{t(`design.${k}`)}</button>)}</span>
      <span className="row" style={{ gap: 6 }}>{(['ar', 'en'] as const).map((k) => <button key={k} className={`btn sm ${lang === k ? 'primary' : ''}`} aria-pressed={lang === k} onClick={() => setLang(k)}>{t(`design.${k}`)}</button>)}</span>
    </div>
    <div ref={box} style={{ position: 'relative', overflow: 'hidden', border: '1px solid var(--line)', borderRadius: 14, background: 'var(--surface-2)', minHeight: 0 }}>
      {q.error ? <div style={{ padding: 20 }}><ErrorText error={q.error} /></div> : !src ? <div className="empty">{t('common.loading')}</div>
        : <iframe title={t('design.preview')} src={src} sandbox="allow-same-origin allow-forms" style={{ border: 0, background: '#fff', width, height: room.h / scale, transform: `scale(${scale})`, transformOrigin: '0 0', position: 'absolute', top: 0, left: Math.max(0, (room.w - width * scale) / 2) }} />}
    </div>
  </div>
}

function Designer({ first, choices, owner }: { first: Kept; choices: Choices; owner: boolean }) {
  const { t, i18n } = useTranslation()
  const toast = useToast()
  const qc = useQueryClient()
  const x = useDraft(first)
  const d = x.draft
  const [tab, setTab] = useState<(typeof TABS)[number]>('sections')
  const [at, setAt] = useState('')
  const [asking, setAsking] = useState<{ kind: 'publish' | 'discard' } | { kind: 'back'; id: number } | null>(null)
  const [act, setAct] = useState<{ busy: boolean; error: unknown }>({ busy: false, error: null })
  const theme = choices.themes.find((k) => k.name === d.theme)!
  const off = !owner || act.busy
  const ask = (a: typeof asking) => { setAct({ busy: false, error: null }); setAsking(a) }
  const go = async () => {
    if (!asking) return
    setAct({ busy: true, error: null })
    try {
      await x.flush().catch((e) => { if (asking.kind !== 'discard') throw e })
      const body = { revision: x.revision.current }
      x.replace(await (asking.kind === 'discard' ? api<Kept>('/shop/design', { method: 'DELETE' }) : api<Kept>(asking.kind === 'back' ? `/shop/design/versions/${asking.id}/restore` : '/shop/design/publish', { method: 'POST', body })))
      qc.invalidateQueries({ queryKey: CHOICES })
      toast(t(asking.kind === 'publish' ? 'design.published' : 'common.saved'))
      setAsking(null); setAt(''); setAct({ busy: false, error: null })
    } catch (error) { setAct({ busy: false, error }) }
  }
  const stale = [x.error, act.error].some((e) => e instanceof ApiError && e.code === 'design_changed')
  const panel: Record<(typeof TABS)[number], () => ReactNode> = {
    theme: () => <><p className="small muted" style={{ margin: 0 }}>{t('design.themeHelp')}</p>{choices.themes.map((k) => <button type="button" key={k.name} disabled={off} aria-pressed={k.name === d.theme} onClick={() => x.change(wear(d, k, choices.themes))}
      style={{ display: 'flex', gap: 12, alignItems: 'center', textAlign: 'start', padding: 12, borderRadius: 12, border: `2px solid ${k.name === d.theme ? 'var(--brand-700)' : 'var(--line)'}`, background: 'var(--surface)', color: 'inherit', font: 'inherit', cursor: 'pointer' }}>
      <span aria-hidden="true" style={{ flex: '0 0 40px', height: 40, background: k.look.colour, borderRadius: { square: 0, soft: 8, round: 20 }[k.look.corners] }} />
      <span style={{ minWidth: 0 }}><b>{nameOf(k, i18n.language)}</b> {k.suited && <span className="pill good">{t('design.suited')}</span>}<br /><span className="small muted">{i18n.language === 'en' ? k.for_en : k.for_ar}</span></span></button>)}</>,
    look: () => <>
      <label className="field">{t('design.colour')}<input className="input" type="color" style={{ height: 44, padding: 4 }} disabled={off} value={d.look.colour} onChange={(e) => x.change({ ...d, look: { ...d.look, colour: e.target.value } })} /></label>
      {(['font', 'corners'] as const).map((k) => <Pick key={k} label={t(`design.${k}`)} values={choices.look[k]} value={d.look[k]} off={off} name={(v) => t(`design.${k}s.${v}`)} onPick={(v) => x.change({ ...d, look: { ...d.look, [k]: v } })} />)}
      {theme.options.map((o) => <Pick key={o.key} label={i18n.language === 'en' ? o.label_en : o.label_ar} values={o.values} value={d.options[d.theme]?.[o.key] ?? o.values[0]} off={off} name={(_, i) => (i18n.language === 'en' ? o.names_en : o.names_ar)[i]} onPick={(v) => x.change({ ...d, options: { ...d.options, [d.theme]: { ...d.options[d.theme], [o.key]: v } } })} />)}
      <p className="small muted" style={{ margin: 0 }}>{t('design.logoHelp')}</p></>,
    sections: () => <Sections d={d} off={off} choices={choices} at={at} onAt={setAt} onChange={x.change} />,
    versions: () => <><p className="small muted" style={{ margin: 0 }}>{t('design.versionsHelp')}</p>{!choices.published.length && <div className="empty">{t('design.noVersions')}</div>}
      {choices.published.map((v, i) => <div key={v.id} className="row sb" style={{ borderTop: '1px solid var(--line)', paddingTop: 10, gap: 8 }}><span><b>{new Date(v.at).toLocaleString(i18n.language === 'en' ? 'en-GB' : 'ar-KW', { dateStyle: 'medium', timeStyle: 'short' })}</b>{!i && <> <span className="pill good">{t('design.live')}</span></>}<br /><span className="small muted">{nameOf(choices.themes.find((k) => k.name === v.theme) ?? { name_ar: v.theme, name_en: v.theme }, i18n.language)}{v.by && ` · ${v.by}`}</span></span>
        {owner && <button className="btn sm" disabled={off} onClick={() => ask({ kind: 'back', id: v.id })}>{t('design.back')}</button>}</div>)}</>,
  }
  return <div className="designer">
    <div className="card" style={{ display: 'flex', flexDirection: 'column', gap: 12, minHeight: 0, overflowY: 'auto', padding: 14 }}>
      <div className="row sb" style={{ flexWrap: 'wrap', gap: 8 }}><span className="small muted" role="status">{t(x.busy ? 'design.saving' : x.error ? 'design.notSaved' : x.waiting ? 'design.saving' : x.changed ? 'design.waiting' : 'design.same')}</span>
        {owner && <span className="row" style={{ gap: 6 }}>{x.changed && <button className="btn sm ghost" disabled={act.busy} onClick={() => ask({ kind: 'discard' })}>{t('design.discard')}</button>}<button className="btn sm primary" disabled={act.busy || (!x.changed && !x.waiting)} onClick={() => ask({ kind: 'publish' })}>{t('design.publish')}</button></span>}</div>
      <ErrorText error={x.error} />
      {stale && <button className="btn sm" onClick={() => window.location.reload()}>{t('design.reload')}</button>}
      <div className="row" style={{ gap: 6, flexWrap: 'wrap' }} role="tablist">{TABS.map((k) => <button key={k} role="tab" aria-selected={tab === k} className={`btn sm ${tab === k ? 'primary' : ''}`} onClick={() => setTab(k)}>{t(`design.tab.${k}`)}</button>)}</div>
      {panel[tab]()}
    </div>
    <Preview saves={x.saves} at={tab === 'sections' ? at : ''} />
    <Dialog open={!!asking} title={t(asking ? `design.${asking.kind}` : 'design.title')} submitLabel={t(asking ? `design.${asking.kind}` : 'common.save')} busy={act.busy} onClose={() => setAsking(null)} onSubmit={go}><p>{asking && t(`design.sure.${asking.kind}`)}</p><ErrorText error={act.error} /></Dialog>
  </div>
}

export default function ShopDesign() {
  const { t } = useTranslation()
  const { can } = useAuth()
  const draft = useQuery({ queryKey: ['shop', 'design', 'draft'], queryFn: () => api<Kept>('/shop/design'), refetchOnWindowFocus: false, refetchOnReconnect: false, staleTime: Infinity, gcTime: 0 })
  const choices = useQuery({ queryKey: CHOICES, queryFn: () => api<Choices>('/shop/design/choices') })
  return <><Head title={t('design.title')} sub={t('design.sub')}><Link className="btn sm" to="/shop">{t('design.toShop')}</Link></Head>
    {draft.data && choices.data ? <Designer first={draft.data} choices={choices.data} owner={can('org.manage')} /> : draft.error || choices.error ? <ErrorText error={draft.error ?? choices.error} /> : <div className="empty">{t('common.loading')}</div>}</>
}
