/** The devices of this till, and the few things every screen does with them. */
import { useQuery } from '@tanstack/react-query'
import { api } from '../api/client'
import { useBranch } from '../branch'
import { useFeatures } from '../features'
import type { Row } from '../print'
import { useRegister } from '../register'
import { DRAWER, drawRows, receiptBytes } from './escpos'
import { labelBytes, DEFAULT_LABEL, type LabelData, type LabelSetup } from './label'
import { DeviceError, send, type Target } from './links'

export type Device = Target & { branch: number; register: number | null; name: string; kind: 'receipt' | 'label' | 'scale' | 'scanner'; is_active: boolean
  settings: Partial<LabelSetup> & { paper?: 58 | 80; cut?: boolean; drawer?: boolean; auto?: boolean; baud?: number; command?: string; printer?: string } }

const CACHE = (branch: number) => `qassa.hardware.${branch}`
/** The till's own device first, then one for the whole branch. Remembered on the computer, so printing goes on without internet. */
export function useHardware() {
  const { branch } = useBranch()
  const { has } = useFeatures(branch?.id)
  const reg = useRegister()
  const on = has('hardware') && !!branch
  const q = useQuery({ queryKey: ['hardware', branch?.id], enabled: on, staleTime: 300000, retry: false, queryFn: async () => {
    const rows = await api<Device[]>(`/pos/hardware?branch_id=${branch!.id}`)
    try { localStorage.setItem(CACHE(branch!.id), JSON.stringify(rows)) } catch { /* private mode */ }
    return rows
  } })
  let rows = q.data
  if (!rows && on) try { rows = JSON.parse(localStorage.getItem(CACHE(branch!.id)) ?? '[]') as Device[] } catch { rows = [] }
  const mine = (kind: Device['kind']) => { const l = (rows ?? []).filter((d) => d.kind === kind && d.is_active); return l.find((d) => d.register !== null && d.register === reg.id) ?? l.find((d) => d.register === null) ?? null }
  return { on, all: rows ?? [], receipt: mine('receipt'), label: mine('label'), scale: mine('scale'), scanner: mine('scanner') }
}

/** Into the device's short log. Silent when there is no internet: the till never waits for it. */
export const logDevice = (id: number, action: 'test' | 'print' | 'drawer' | 'read', ok: boolean, detail = '') => { api(`/pos/hardware/${id}/events`, { method: 'POST', body: { action, ok, detail: detail.slice(0, 200) } }).catch(() => undefined) }

async function run<T>(d: Device, action: 'test' | 'print' | 'drawer' | 'read', f: () => Promise<T>): Promise<T> {
  try { const r = await f(); if (action === 'test') logDevice(d.id, action, true); return r }
  catch (e) { logDevice(d.id, action, false, e instanceof DeviceError ? `${e.code}${e.message !== e.code ? `: ${e.message}` : ''}` : String(e)); throw e }
}
const WIRED = ['serial', 'usb', 'bridge']
/** A device this page sends bytes to by itself. */
export const direct = (d: Device | null): d is Device & { wired?: true } => !!d && WIRED.includes(d.link)

export const printRows = (d: Device, rows: Row[], o: { drawer?: boolean; test?: boolean } = {}) => run(d, o.test ? 'test' : 'print', async () =>
  send(d, receiptBytes(await drawRows(rows, d.settings.paper ?? 80, document.documentElement.dir === 'rtl' ? 'rtl' : 'ltr'), { cut: d.settings.cut, drawer: o.drawer && d.settings.drawer })))
export const openDrawer = (d: Device) => run(d, 'drawer', () => send(d, Uint8Array.from(DRAWER)))
export const printLabels = (d: Device, items: { label: LabelData; copies: number }[], test = false) => run(d, test ? 'test' : 'print', async () => {
  for (const x of items) await send(d, await labelBytes(x.label, x.copies, { ...DEFAULT_LABEL, ...d.settings }))
})
export { run as withDevice }
