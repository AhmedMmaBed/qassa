/** Printers, scales, scanners and customer screens of this branch: set up, test, and see why one is silent. */
import { useQuery, useQueryClient } from '@tanstack/react-query'
import QRCode from 'qrcode'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client'
import { useAuth } from '../auth'
import { link } from '../base'
import { useBranch } from '../branch'
import { ErrorText } from '../components/ErrorText'
import { useSave } from '../components/hooks'
import { Dialog, Head, Icon, nameOf, useToast } from '../components/ui'
import { channel, type Display } from '../display/publish'
import { useFeatures } from '../features'
import { useRegister } from '../register'
import { direct, openDrawer, printLabels, printRows, useHardware, withDevice, type Device } from './hardware'
import { DEFAULT_LABEL } from './label'
import { bridgeKey, bridgePrinters, DeviceError, pair, paired, setBridgeKey, supports, weigh } from './links'
import { kilos } from './scale'

const LINKS = { receipt: ['dialog', 'app', 'usb', 'serial', 'bridge'], label: ['dialog', 'usb', 'serial', 'bridge'], scale: ['serial'], scanner: ['keyboard'] } as const
type Event = { id: number; action: string; ok: boolean; detail: string; at: string; by: string }
type Form = Pick<Device, 'name' | 'kind' | 'link' | 'settings' | 'is_active'> & { id?: number; register_id: number | null }
const START = { receipt: { paper: 80, cut: true, drawer: true, auto: false }, label: { ...DEFAULT_LABEL }, scale: { baud: 9600, command: '' }, scanner: {} } as const

export default function Devices() {
  const { t, i18n } = useTranslation()
  const lang = i18n.language
  const { branch } = useBranch()
  const { can } = useAuth()
  const { has } = useFeatures(branch?.id)
  const toast = useToast()
  const reg = useRegister()
  const hw = useHardware()
  const qc = useQueryClient()
  const [form, setForm] = useState<Form | null>(null)
  const [log, setLog] = useState<Device | null>(null)
  const [scanTest, setScanTest] = useState(false)
  const [busy, setBusy] = useState(0)
  const [err, setErr] = useState<unknown>(null)
  const [, redraw] = useState(0)
  const manage = can('org.manage')
  const save = useSave<Device>([['hardware']], () => { setForm(null); toast(t('common.saved')) })
  const del = useSave<unknown>([['hardware']], () => toast(t('common.saved')))
  if (!branch) return <p className="muted">{t('common.loading')}</p>
  const act = async (d: Device, f: () => Promise<string | void>) => {
    setBusy(d.id); setErr(null)
    try { const m = await f(); toast(m || t('hw.sent')) } catch (e) { if (!(e instanceof DOMException && e.name === 'NotFoundError')) setErr(e instanceof DeviceError ? e : { code: 'device_failed' }) }      // NotFound: the person closed the browser's list
    finally { setBusy(0); redraw((n) => n + 1); qc.invalidateQueries({ queryKey: ['device-events', d.id] }) }
  }
  const test = (d: Device) => {
    if (d.kind === 'scanner') { setScanTest(true); return }
    act(d, async () => {
      if (d.kind === 'scale') { const w = await withDevice(d, 'test', () => weigh(d)); return t('hw.weightIs', { n: kilos(w.grams) }) }
      if (d.kind === 'label') return printLabels(d, [{ copies: 1, label: { name: 'منتج للتجربة · Test', price: '1.250 KWD', code: '6281007030014' } }], true)
      return printRows(d, [{ k: 'c', t: 'Qassa', b: true }, { k: 'c', t: `${nameOf(branch, lang)} · ${d.name}` }, { k: 'hr' }, { k: 'r', l: 'حليب طازج 1 لتر', r: '0.500' }, { k: 'r', l: 'Fresh milk 1 L', r: '0.500' }, { k: 'hr' }, { k: 'r', l: t('pos.total'), r: '1.000', b: true }, { k: 'c', t: new Date().toLocaleString('en-GB'), s: true }], { test: true })
    })
  }
  const regName = (id: number | null) => (id ? reg.all.find((r) => r.id === id)?.name ?? '—' : t('hw.wholeBranch'))
  const s = form?.settings ?? {}
  const put = (v: Device['settings']) => setForm({ ...form!, settings: { ...s, ...v } })
  const num = (k: 'width_mm' | 'height_mm' | 'gap_mm', label: string) => <label className="field">{label}<input className="input" dir="ltr" inputMode="numeric" value={s[k] ?? ''} onChange={(e) => put({ [k]: Number(e.target.value.replace(/\D/g, '')) })} /></label>
  const check = (k: 'cut' | 'drawer' | 'auto', label: string) => <label className="chk"><span>{label}</span><input type="checkbox" checked={!!s[k]} onChange={(e) => put({ [k]: e.target.checked })} /></label>
  return <>
    <Head title={t('hw.title')} sub={nameOf(branch, lang)}>{manage && has('hardware') && <button className="btn primary" onClick={() => setForm({ name: '', kind: 'receipt', link: 'usb', settings: { ...START.receipt }, is_active: true, register_id: null })}><Icon name="plus" />{t('hw.add')}</button>}</Head>
    <ErrorText error={err || save.error || del.error} />
    {has('hardware') && <div className="grid" style={{ gridTemplateColumns: 'repeat(auto-fill,minmax(290px,1fr))', marginBottom: 16 }}>
      {hw.all.map((d) => { const needsPair = (d.link === 'usb' || d.link === 'serial') && !paired(d.id), wired = direct(d); return <div className="card" key={d.id}>
        <div className="row sb"><h2>{d.name}</h2><span className={`pill ${!d.is_active ? 'mute' : needsPair ? 'warn' : 'good'}`}>{!d.is_active ? t('common.inactive') : needsPair ? t('hw.toPair') : t('hw.ready')}</span></div>
        <div className="small muted">{t(`hw.kind.${d.kind}`)} · {t(`hw.link.${d.link}`)}{d.settings.printer && <> · <bdi>{d.settings.printer}</bdi></>}</div><div className="small muted">{regName(d.register)}</div>
        {needsPair && !supports(d.link) && <div className="notice">{t('errors.device_browser')}</div>}
        {d.link === 'app' && <div className="small muted">{t('hw.appHelp')}</div>}
        <div className="row" style={{ marginTop: 10 }}>
          {(d.link === 'usb' || d.link === 'serial') && supports(d.link) && <button className={`btn sm ${needsPair ? 'primary' : ''}`} disabled={busy === d.id} onClick={() => act(d, async () => { await pair(d.id, d.link as 'usb' | 'serial'); return t('hw.paired') })}>{needsPair ? t('hw.pair') : t('hw.pairAgain')}</button>}
          {(wired || d.kind === 'scale' || d.kind === 'scanner') && !needsPair && <button className="btn sm" disabled={busy === d.id} onClick={() => test(d)}>{busy === d.id ? t('common.loading') : t(`hw.test.${d.kind}`)}</button>}
          {wired && d.settings.drawer && !needsPair && <button className="btn sm" disabled={busy === d.id} onClick={() => act(d, () => openDrawer(d))}>{t('hw.openDrawer')}</button>}
          <button className="btn sm ghost" onClick={() => setLog(d)}>{t('hw.log')}</button>
          {manage && <><button className="btn sm ghost" aria-label={t('common.edit')} title={t('common.edit')} onClick={() => { save.reset(); setForm({ id: d.id, name: d.name, kind: d.kind, link: d.link, settings: d.settings, is_active: d.is_active, register_id: d.register }) }}><Icon name="edit" /></button>
            <button className="btn sm ghost danger" aria-label={t('hw.remove')} title={t('hw.remove')} onClick={() => { if (window.confirm(t('hw.removeSure', { n: d.name }))) del.save({ path: `/pos/hardware/${d.id}`, method: 'DELETE' }) }}><Icon name="trash" /></button></>}
        </div></div> })}
      {hw.all.length === 0 && <div className="empty">{t('hw.none')}</div>}</div>}
    {has('hardware') && <BridgeCard />}
    {has('customer_display') && <Screens />}

    {form && <Dialog open title={t(form.id ? 'common.edit' : 'hw.add')} onClose={() => setForm(null)} busy={save.busy || !form.name.trim() || (form.link === 'bridge' && !s.printer?.trim())} submitLabel={t('common.save')}
      onSubmit={() => save.save({ path: form.id ? `/pos/hardware/${form.id}` : '/pos/hardware', method: form.id ? 'PATCH' : 'POST', body: { name: form.name.trim(), kind: form.kind, link: form.link, settings: s, is_active: form.is_active, ...(form.id ? {} : { branch_id: branch.id, register_id: form.register_id }) } })}>
      {!form.id && <label className="field">{t('hw.what')}<select className="input" value={form.kind} onChange={(e) => { const kind = e.target.value as Device['kind']; setForm({ ...form, kind, link: kind === 'receipt' || kind === 'label' ? 'usb' : LINKS[kind][0], settings: { ...START[kind] } }) }}>{(['receipt', 'label', 'scale', 'scanner'] as const).map((k) => <option key={k} value={k}>{t(`hw.kind.${k}`)}</option>)}</select></label>}
      <label className="field">{t('common.name')}<input className="input" maxLength={60} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></label>
      {!form.id && reg.all.length > 0 && <label className="field">{t('till.register')}<select className="input" value={form.register_id ?? ''} onChange={(e) => setForm({ ...form, register_id: Number(e.target.value) || null })}><option value="">{t('hw.wholeBranch')}</option>{reg.all.filter((r) => r.is_active).map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}</select></label>}
      {LINKS[form.kind].length > 1 && <label className="field">{t('hw.how')}<select className="input" value={form.link} onChange={(e) => setForm({ ...form, link: e.target.value })}>{LINKS[form.kind].map((l) => <option key={l} value={l}>{t(`hw.link.${l}`)}</option>)}</select><small>{t(`hw.linkHelp.${form.link}`)}</small></label>}
      {form.link === 'bridge' && <label className="field">{t('hw.bridgePrinter')}<input className="input" dir="ltr" maxLength={60} value={s.printer ?? ''} onChange={(e) => put({ printer: e.target.value })} /></label>}
      {form.kind === 'receipt' && form.link !== 'dialog' && form.link !== 'app' && <><label className="field">{t('hw.paper')}<select className="input" value={s.paper ?? 80} onChange={(e) => put({ paper: Number(e.target.value) as 58 | 80 })}><option value={80}>80 mm</option><option value={58}>58 mm</option></select></label>
        {check('cut', t('hw.cut'))}{check('drawer', t('hw.hasDrawer'))}{check('auto', t('hw.auto'))}</>}
      {form.kind === 'label' && <><div className="two">{num('width_mm', t('hw.width'))}{num('height_mm', t('hw.height'))}</div>{form.link !== 'dialog' && <div className="two"><label className="field">{t('hw.language')}<select className="input" value={s.language} onChange={(e) => put({ language: e.target.value as 'zpl' })}><option value="tspl">TSPL (TSC, Xprinter)</option><option value="zpl">ZPL (Zebra)</option></select></label>
        <label className="field">{t('hw.dpi')}<select className="input" value={s.dpi} onChange={(e) => put({ dpi: Number(e.target.value) as 203 })}><option value={203}>203 dpi</option><option value={300}>300 dpi</option></select></label>{num('gap_mm', t('hw.gap'))}</div>}</>}
      {(form.kind === 'scale' || form.link === 'serial') && <label className="field">{t('hw.baud')}<select className="input" value={s.baud ?? 9600} onChange={(e) => put({ baud: Number(e.target.value) })}>{[1200, 2400, 4800, 9600, 19200, 38400, 57600, 115200].map((n) => <option key={n} value={n}>{n}</option>)}</select></label>}
      {form.kind === 'scale' && <label className="field">{t('hw.command')}<select className="input" value={s.command ?? ''} onChange={(e) => put({ command: e.target.value })}><option value="">{t('hw.commandNone')}</option>{['W', 'S', 'SI', 'ENQ'].map((c) => <option key={c} value={c}>{c}</option>)}</select><small>{t('hw.commandHelp')}</small></label>}
      {form.id && <label className="chk"><span>{t('common.active')}</span><input type="checkbox" checked={form.is_active} onChange={(e) => setForm({ ...form, is_active: e.target.checked })} /></label>}
      <ErrorText error={save.error} /></Dialog>}
    {log && <Log device={log} onClose={() => setLog(null)} />}
    {scanTest && <ScanTest onClose={() => setScanTest(false)} />}
  </>
}

function Log({ device, onClose }: { device: Device; onClose: () => void }) {
  const { t, i18n } = useTranslation()
  const q = useQuery({ queryKey: ['device-events', device.id], queryFn: () => api<Event[]>(`/pos/hardware/${device.id}/events`) })
  const why = (d: string) => { const code = d.split(':')[0]; return i18n.exists(`errors.${code}`) ? t(`errors.${code}`) : d }
  return <Dialog open title={`${t('hw.log')} · ${device.name}`} onClose={onClose}><ErrorText error={q.error} />
    <div className="list">{q.data?.map((e) => <div className="li" key={e.id}><span className={`pill ${e.ok ? 'good' : 'bad'}`}>{e.ok ? t('hw.ok') : t('hw.failed')}</span><div className="grow">{t(`hw.action.${e.action}`)}{e.detail && <div className="cap muted">{why(e.detail)}</div>}</div><span className="cap muted">{e.by}<br /><bdi>{new Date(e.at).toLocaleString('en-GB', { dateStyle: 'short', timeStyle: 'short', timeZone: 'Asia/Kuwait' })}</bdi></span></div>)}
      {q.data?.length === 0 && <div className="empty">{t('hw.noEvents')}</div>}</div></Dialog>
}

/** Shows exactly what the scanner typed, and how fast: a scanner is much faster than a hand, and must end with Enter. */
function ScanTest({ onClose }: { onClose: () => void }) {
  const { t } = useTranslation()
  const [v, setV] = useState('')
  const [first, setFirst] = useState(0)
  const [got, setGot] = useState<{ code: string; ms: number } | null>(null)
  return <Dialog open title={t('hw.test.scanner')} onClose={onClose}><p className="small muted">{t('hw.scanHelp')}</p>
    <input className="input" dir="ltr" autoFocus autoComplete="off" aria-label={t('hw.test.scanner')} value={v} onChange={(e) => { if (!v) setFirst(performance.now()); setV(e.target.value) }} onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); if (v) setGot({ code: v, ms: Math.round(performance.now() - first) }); setV('') } }} />
    {got && <div className={`notice ${got.ms < got.code.length * 50 ? 'info' : ''}`}><Icon name="scan" /><span><bdi dir="ltr"><b>{got.code}</b></bdi> · {got.ms < got.code.length * 50 ? t('hw.scanOk', { n: got.ms }) : t('hw.scanSlow')}</span></div>}</Dialog>
}

function BridgeCard() {
  const { t } = useTranslation()
  const [key, setKey] = useState(bridgeKey)
  const [state, setState] = useState<{ printers: string[]; version: string } | null>(null)
  const [err, setErr] = useState<unknown>(null)
  const ask = async () => { setErr(null); setState(null); setBridgeKey(key); try { setState(await bridgePrinters()) } catch (e) { setErr(e) } }
  return <details className="card" style={{ marginBottom: 16 }}><summary><b>{t('hw.bridge')}</b></summary>
    <p className="small muted">{t('hw.bridgeHelp')}</p>
    <div className="row"><input className="input grow" type="password" dir="ltr" autoComplete="off" placeholder={t('hw.bridgeKey')} aria-label={t('hw.bridgeKey')} value={key} onChange={(e) => setKey(e.target.value)} /><button className="btn" onClick={ask}>{t('hw.bridgeCheck')}</button></div>
    <ErrorText error={err} />{state && <div className="notice info"><Icon name="circle-check" /><span>{t('hw.bridgeOk', { v: state.version })} <bdi>{state.printers.join(', ') || '—'}</bdi></span></div>}</details>
}

function Screens() {
  const { t } = useTranslation()
  const { branch } = useBranch()
  const { membership, can } = useAuth()
  const reg = useRegister()
  const q = useQuery({ queryKey: ['displays'], queryFn: () => api<Display[]>('/pos/displays') })
  const [name, setName] = useState('')
  const [at, setAt] = useState<number | null>(null)
  const [fresh, setFresh] = useState<string | null>(null)
  const [qr, setQr] = useState('')
  const add = useSave<Display & { token: string }>([['displays']], (d) => { setName(''); setFresh(window.location.origin + link(`/display/${d.token}`)) })
  const del = useSave<unknown>([['displays']])
  useEffect(() => { if (fresh) QRCode.toDataURL(fresh, { margin: 1, width: 220 }).then(setQr).catch(() => setQr('')) }, [fresh])
  const manage = can('org.manage')
  const rows = (q.data ?? []).filter((d) => d.branch === branch?.id)
  const seen = (d: Display) => !!d.last_seen_at && Date.now() - new Date(d.last_seen_at).getTime() < 180000
  return <div className="card"><div className="row sb"><h2>{t('hw.screens')}</h2><button className="btn" onClick={() => window.open(link(`/display?channel=${encodeURIComponent(channel(membership!.tenant_id, branch!.id))}`), 'qassa-display', 'popup,width=1100,height=700')}><Icon name="maximize" />{t('hw.secondWindow')}</button></div>
    <p className="small muted">{t('hw.screensHelp')}</p><ErrorText error={q.error || add.error || del.error} />
    <div className="list">{rows.map((d) => <div className="li" key={d.id}><span className={`pill ${seen(d) ? 'good' : 'mute'}`}>{seen(d) ? t('hw.on') : t('hw.off')}</span><div className="grow"><b>{d.name}</b><div className="cap muted">{d.register ? reg.all.find((r) => r.id === d.register)?.name : t('hw.noRegister')}</div></div>
      {manage && <button className="btn sm ghost danger" onClick={() => { if (window.confirm(t('hw.removeSure', { n: d.name }))) del.save({ path: `/pos/displays/${d.id}`, method: 'DELETE' }) }}>{t('hw.remove')}</button>}</div>)}</div>
    {manage && <div className="row" style={{ marginTop: 10 }}><input className="input grow" maxLength={60} placeholder={t('hw.screenName')} aria-label={t('hw.screenName')} value={name} onChange={(e) => setName(e.target.value)} />
      {reg.all.length > 0 && <select className="input" style={{ width: 'auto' }} aria-label={t('till.register')} value={at ?? ''} onChange={(e) => setAt(Number(e.target.value) || null)}><option value="">{t('hw.noRegister')}</option>{reg.all.filter((r) => r.is_active).map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}</select>}
      <button className="btn" disabled={!name.trim() || add.busy} onClick={() => add.save({ path: '/pos/displays', body: { branch_id: branch!.id, name, register_id: at } })}>{t('hw.addScreen')}</button></div>}
    {fresh && <Dialog open title={t('hw.screenLink')} onClose={() => setFresh(null)}><p className="small muted">{t('hw.screenLinkHelp')}</p>{qr && <img src={qr} alt="" width={220} height={220} style={{ display: 'block', margin: '0 auto' }} />}
      <input className="input" dir="ltr" readOnly value={fresh} aria-label={t('hw.screenLink')} onFocus={(e) => e.target.select()} /></Dialog>}
  </div>
}
