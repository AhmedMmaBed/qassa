import { useOrg } from '../pages/Org'

export const today = () => new Date().toLocaleDateString('en-CA', { timeZone: 'Asia/Kuwait' })
export type Named = { name_ar: string; name_en: string }

/** The legal entity whose books are open, and the query string every accounting request needs. */
export function useEntity() {
  const e = useOrg().data?.legal_entities[0]
  return { e, q: e ? `?legal_entity_id=${e.id}` : '' }
}
