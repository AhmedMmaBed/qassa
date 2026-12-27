import { useEffect } from 'react'
import { useTranslation } from 'react-i18next'
import { useToast } from '../components/ui'
import { setDirectPrinter } from '../print'
import { direct, printRows, useHardware } from './hardware'
import { DeviceError } from './links'

/** Sends every printed receipt to the till's own printer when it has one the page can reach. */
export default function HardwareHost() {
  const { t } = useTranslation()
  const toast = useToast()
  const { receipt } = useHardware()
  useEffect(() => {
    if (!direct(receipt)) { setDirectPrinter(null); return }
    setDirectPrinter(async (rows, o) => {
      try { await printRows(receipt, rows, o); return true } catch (e) { toast(t(`errors.${e instanceof DeviceError ? e.code : 'device_failed'}`)); return false }
    })
    return () => setDirectPrinter(null)
  }, [receipt, t, toast])
  return null
}
