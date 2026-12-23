import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useToast } from '../components/ui'
import type { CartLine } from '../till/cart'
import { useHardware, withDevice } from './hardware'
import { DeviceError, weigh } from './links'
import { kilos } from './scale'

/** Sold loose, in a unit of a thousand parts (kilos). */
export const weighs = (l: CartLine) => l.product.type === 'weighted' && l.product.decimals === 3 && !l.unit_id && !l.barcode

/** Takes the weight from the till's scale once it has settled. */
export function WeighButton({ onWeight }: { onWeight: (kg: string) => void }) {
  const { t } = useTranslation()
  const toast = useToast()
  const { scale } = useHardware()
  const [busy, setBusy] = useState(false)
  if (!scale) return null
  return <button type="button" className="btn sm" disabled={busy} onClick={async () => {
    setBusy(true)
    try { const w = await withDevice(scale, 'read', () => weigh(scale)); if (w.grams > 0) onWeight(kilos(w.grams)); else toast(t('errors.scale_empty')) }
    catch (e) { toast(t(`errors.${e instanceof DeviceError ? e.code : 'device_failed'}`)) } finally { setBusy(false) }
  }}>{busy ? t('hw.weighing') : t('hw.weigh')}</button>
}
