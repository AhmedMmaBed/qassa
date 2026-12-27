/** The ways from a web page to a device. Chrome and Edge open serial ports and USB printers after the person picks the device
 *  once on that computer; a network printer is reached through the small Qassa program (bridge/) on the shop's computer. */
import { COMMANDS, readWeight, type Weight } from './scale'

type Port = { open: (o: { baudRate: number }) => Promise<void>; close: () => Promise<void>; readable: ReadableStream<Uint8Array> | null; writable: WritableStream<Uint8Array> | null; getInfo: () => { usbVendorId?: number; usbProductId?: number } }
type Serial = { getPorts: () => Promise<Port[]>; requestPort: () => Promise<Port> }
type UsbEnd = { endpointNumber: number; direction: 'in' | 'out'; type: string }
type Usb = { vendorId: number; productId: number; serialNumber?: string; opened: boolean; open: () => Promise<void>; close: () => Promise<void>; configuration: { interfaces: { interfaceNumber: number; alternate: { interfaceClass: number; endpoints: UsbEnd[] } }[] } | null
  selectConfiguration: (n: number) => Promise<void>; claimInterface: (n: number) => Promise<void>; releaseInterface: (n: number) => Promise<void>; transferOut: (n: number, d: Uint8Array) => Promise<{ status: string }> }
type UsbApi = { getDevices: () => Promise<Usb[]>; requestDevice: (o: { filters: { classCode: number }[] }) => Promise<Usb> }
const nav = () => navigator as unknown as { serial?: Serial; usb?: UsbApi }

export class DeviceError extends Error {
  code: string
  constructor(code: string, detail = '') { super(detail || code); this.code = code }
}
export const supports = (link: string) => (link === 'serial' ? !!nav().serial : link === 'usb' ? !!nav().usb : true)

// Which of the allowed ports or printers belongs to which device, on this computer. The browser keeps the permission itself.
const KEY = (id: number) => `qassa.device.${id}`
const mark = (x: { a?: number; b?: number; c?: string; n: number }) => JSON.stringify(x)
const save = (id: number, v: string) => { try { localStorage.setItem(KEY(id), v) } catch { /* private mode */ } }
const saved = (id: number): { a?: number; b?: number; c?: string; n: number } | null => { try { return JSON.parse(localStorage.getItem(KEY(id)) ?? 'null') } catch { return null } }
export const paired = (id: number) => saved(id) !== null

/** Must be called from a click: the browser shows its own list. */
export async function pair(id: number, link: 'serial' | 'usb'): Promise<void> {
  if (!supports(link)) throw new DeviceError('device_browser')
  if (link === 'serial') {
    const p = await nav().serial!.requestPort(), i = p.getInfo()
    save(id, mark({ a: i.usbVendorId, b: i.usbProductId, n: (await nav().serial!.getPorts()).indexOf(p) }))
  } else {
    const d = await nav().usb!.requestDevice({ filters: [{ classCode: 7 }] })
    save(id, mark({ a: d.vendorId, b: d.productId, c: d.serialNumber, n: 0 }))
  }
}

async function port(id: number): Promise<Port> {
  if (!supports('serial')) throw new DeviceError('device_browser')
  const want = saved(id), all = await nav().serial!.getPorts()
  const same = want ? all.filter((p) => { const i = p.getInfo(); return i.usbVendorId === want.a && i.usbProductId === want.b }) : []
  const hit = same.length > 1 && want && same.includes(all[want.n]) ? all[want.n] : same[0]
  if (!hit) throw new DeviceError('device_not_paired')
  return hit
}

// one job at a time for each device: two receipts must not mix on the wire
const lines = new Map<number, Promise<unknown>>()
function inTurn<T>(id: number, f: () => Promise<T>): Promise<T> {
  const next = (lines.get(id) ?? Promise.resolve()).catch(() => undefined).then(f)
  lines.set(id, next)
  return next
}
const within = <T,>(p: Promise<T>, ms: number): Promise<T> => { let h = 0; return Promise.race([p, new Promise<T>((_, no) => { h = window.setTimeout(() => no(new DeviceError('device_silent')), ms) })]).finally(() => window.clearTimeout(h)) }

export type Target = { id: number; link: string; settings: { baud?: number; printer?: string; command?: string } }
export function send(d: Target, bytes: Uint8Array): Promise<void> {
  return inTurn(d.id, async () => {
    if (d.link === 'serial') {
      const p = await port(d.id)
      await p.open({ baudRate: d.settings.baud ?? 9600 }).catch((e) => { throw new DeviceError('device_busy', String(e)) })
      try {
        const w = p.writable!.getWriter()
        try { await within(w.write(bytes).then(() => w.close()), 20000) } finally { w.releaseLock() }
      } finally { await p.close().catch(() => undefined) }
    } else if (d.link === 'usb') {
      const want = saved(d.id)
      if (!supports('usb')) throw new DeviceError('device_browser')
      const u = (await nav().usb!.getDevices()).find((x) => want && x.vendorId === want.a && x.productId === want.b && (!want.c || x.serialNumber === want.c))
      if (!u) throw new DeviceError('device_not_paired')
      try {
        await u.open()
        if (!u.configuration) await u.selectConfiguration(1)
        const i = u.configuration!.interfaces.find((x) => x.alternate.interfaceClass === 7), end = i?.alternate.endpoints.find((x) => x.direction === 'out' && x.type === 'bulk')
        if (!i || !end) throw new DeviceError('device_not_printer')
        await u.claimInterface(i.interfaceNumber)
        for (let at = 0; at < bytes.length; at += 4096) { const r = await within(u.transferOut(end.endpointNumber, bytes.slice(at, at + 4096)), 20000); if (r.status !== 'ok') throw new DeviceError('device_failed', r.status) }
        await u.releaseInterface(i.interfaceNumber)
      } catch (e) { throw e instanceof DeviceError ? e : new DeviceError('device_busy', String(e)) } finally { if (u.opened) await u.close().catch(() => undefined) }
    } else if (d.link === 'bridge') {
      await bridge('/print?printer=' + encodeURIComponent(d.settings.printer ?? ''), bytes)
    } else throw new DeviceError('device_link')
  })
}

/** One settled reading of the scale. */
export function weigh(d: Target): Promise<Weight> {
  return inTurn(d.id, async () => {
    const p = await port(d.id)
    await p.open({ baudRate: d.settings.baud ?? 9600 }).catch((e) => { throw new DeviceError('device_busy', String(e)) })
    const reader = p.readable!.getReader()
    try {
      const ask = COMMANDS[d.settings.command ?? ''] ?? ''
      const put = async () => { if (!ask) return; const w = p.writable!.getWriter(); try { await w.write(new TextEncoder().encode(ask)) } finally { w.releaseLock() } }
      let text = '', last: Weight | null = null
      await put()
      const until = Date.now() + 4000
      while (Date.now() < until) {
        const r = await within(reader.read(), Math.max(until - Date.now(), 1))
        if (r.done) break
        text += new TextDecoder('latin1').decode(r.value)
        const parts = text.split(/[\r\n\x03]+/)
        text = parts.pop()!.slice(-200)
        for (const line of parts) { const w = readWeight(line); if (w) { last = w; if (w.stable && w.grams > 0) return w } }
        if (parts.length) await put()
      }
      throw new DeviceError(last ? 'scale_not_stable' : 'device_silent')
    } finally { await reader.cancel().catch(() => undefined); reader.releaseLock(); await p.close().catch(() => undefined) }
  })
}

// ---------- the bridge program ----------
const BRIDGE = 'http://127.0.0.1:17777', TOKEN = 'qassa.bridge'
export const bridgeKey = () => { try { return localStorage.getItem(TOKEN) ?? '' } catch { return '' } }
export const setBridgeKey = (v: string) => { try { localStorage.setItem(TOKEN, v.trim()) } catch { /* private mode */ } }

async function bridge(path: string, body?: Uint8Array): Promise<Response> {
  let r: Response
  try { r = await fetch(BRIDGE + path, { method: body ? 'POST' : 'GET', headers: { Authorization: `Bearer ${bridgeKey()}` }, body: body as BodyInit | undefined, signal: AbortSignal.timeout(25000) }) } catch { throw new DeviceError('bridge_off') }
  if (r.status === 401 || r.status === 403) throw new DeviceError('bridge_key')
  if (r.status === 404) throw new DeviceError('bridge_printer')
  if (!r.ok) throw new DeviceError('device_failed', (await r.text().catch(() => '')).slice(0, 150))
  return r
}
export const bridgePrinters = async (): Promise<{ version: string; printers: string[] }> => (await bridge('/status')).json()
