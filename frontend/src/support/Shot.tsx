import { useEffect, useRef, useState, type PointerEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { file } from '../api/client'
import { ErrorText } from '../components/ErrorText'
import { Icon } from '../components/ui'
import { paint, type Cover } from './capture'

export type Picture = { state: 'taking' | 'ready' | 'failed' | 'none' | 'removed'; canvas?: HTMLCanvasElement; covers: Cover[] }

/** The picture before it is sent: look at it, drag over anything to hide it, or leave it out. */
export function ShotEditor({ p, change, take }: { p: Picture; change: (p: Picture) => void; take: () => void }) {
  const { t } = useTranslation()
  const ref = useRef<HTMLCanvasElement>(null)
  const [drag, setDrag] = useState<{ x: number; y: number; to: Cover } | null>(null)
  useEffect(() => { if (ref.current && p.canvas) paint(ref.current, p.canvas, drag ? [...p.covers, drag.to] : p.covers) }, [p, drag])
  const at = (e: PointerEvent) => { const r = ref.current!.getBoundingClientRect(); const in01 = (v: number) => Math.min(1, Math.max(0, v)); return { x: in01((e.clientX - r.left) / r.width), y: in01((e.clientY - r.top) / r.height) } }
  const down = (e: PointerEvent) => { e.currentTarget.setPointerCapture(e.pointerId); const a = at(e); setDrag({ ...a, to: { ...a, w: 0, h: 0 } }) }
  const move = (e: PointerEvent) => { if (drag) { const b = at(e); setDrag({ ...drag, to: { x: Math.min(drag.x, b.x), y: Math.min(drag.y, b.y), w: Math.abs(b.x - drag.x), h: Math.abs(b.y - drag.y) } }) } }
  const up = () => { if (drag && drag.to.w > 0.005 && drag.to.h > 0.005) change({ ...p, covers: [...p.covers, drag.to] }); setDrag(null) }
  if (p.state === 'taking') return <div className="muted small" role="status">{t('help.shotTaking')}</div>
  if (p.state !== 'ready') return <div className="row">{p.state === 'failed' && <span className="small muted">{t('help.shotFailed')}</span>}
    <button type="button" className="btn sm" onClick={take}><Icon name="image" />{t('help.shotAgain')}</button></div>
  return <div className="shot"><b className="small">{t('help.shot')}</b>
    <canvas ref={ref} role="img" aria-label={t('help.shot')} onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={() => setDrag(null)} />
    <div className="cap muted">{t('help.shotHelp')}</div>
    <div className="row">{p.covers.length > 0 && <button type="button" className="btn sm" onClick={() => change({ ...p, covers: p.covers.slice(0, -1) })}>{t('help.shotUndo')}</button>}
      <button type="button" className="btn sm ghost danger" onClick={() => change({ state: 'removed', covers: [] })}>{t('help.shotRemove')}</button></div>
    <div className="cap muted">{t('help.shotGoes')}</div></div>
}

/** The picture of a ticket. It is fetched only when somebody asks for it, because every opening is recorded. */
export function ShotView({ path }: { path: string }) {
  const { t } = useTranslation()
  const [url, setUrl] = useState('')
  const [error, setError] = useState<unknown>(null)
  useEffect(() => () => { if (url) URL.revokeObjectURL(url) }, [url])
  const open = () => { setError(null); file(path).then((b) => setUrl(URL.createObjectURL(b))).catch(setError) }
  return <div className="shot">{url ? <img src={url} alt={t('help.shot')} /> : <button type="button" className="btn sm" style={{ alignSelf: 'flex-start' }} onClick={open}><Icon name="image" />{t('help.shotOpen')}</button>}
    <div className="cap muted">{t('help.shotLogged')}</div><ErrorText error={error} /></div>
}
