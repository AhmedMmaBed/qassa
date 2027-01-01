/** What the shop's designer knows and does to a draft, apart from the screen (pages/ShopDesign.tsx). The kinds of sections and their fields come from the server. */
export type Words = { ar: string; en: string }
export type Field = { key: string; kind: 'words' | 'choice' | 'category' | 'goto' | 'picture' | 'pictures'; max?: number; long?: boolean; values?: string[]; when?: [string, string] }
export type Value = Words | string | number | null | string[] | undefined
export type Section = { id: string; type: string; on: boolean; values: Record<string, Value> }
export type Look = { colour: string; font: string; corners: string }
export type Option = { key: string; label_ar: string; label_en: string; values: string[]; names_ar: string[]; names_en: string[] }
export type Theme = { name: string; name_ar: string; name_en: string; for_ar: string; for_en: string; look: Look; options: Option[]; suited: boolean }
export type Draft = { theme: string; look: Look; options: Record<string, Record<string, string>>; sections: Section[] }

/** The same list with one entry somewhere else. */
export function move<T>(rows: T[], from: number, to: number): T[] {
  if (from === to || from < 0 || to < 0 || from >= rows.length || to >= rows.length) return rows
  const out = [...rows]
  out.splice(to, 0, ...out.splice(from, 1))
  return out
}

/** Another theme. Whatever the company chose itself stays; what was only the old theme's own look becomes the new one's. */
export function wear(d: Draft, to: Theme, themes: Theme[]): Draft {
  const was = themes.find((t) => t.name === d.theme)?.look
  const look = { ...d.look }
  for (const k of ['colour', 'font', 'corners'] as const) if (was && d.look[k].toLowerCase() === was[k].toLowerCase()) look[k] = to.look[k]
  return { ...d, theme: to.name, look }
}

export function blank(type: string, fields: Field[], id = crypto.randomUUID().slice(0, 8)): Section {
  const empty = (f: Field): Value => f.kind === 'words' ? { ar: '', en: '' } : f.kind === 'choice' ? f.values![0] : f.kind === 'pictures' ? [] : f.kind === 'category' ? null : ''
  return { id, type, on: true, values: Object.fromEntries(fields.map((f) => [f.key, empty(f)])) }
}

/** A field that only matters for some answers to another one. */
export const asked = (f: Field, s: Section) => !f.when || s.values[f.when[0]] === f.when[1]
