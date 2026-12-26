/** The dashboard's texts were written for salons. For a shop the same sentences say "shop" instead: both words are masculine
 *  in Arabic and take the same prefixes and endings, so only the word itself changes. Salons see their texts untouched. */
let shop = false
/** Called while the app renders for a company, before its screens ask for any text. */
export const setShopWords = (on: boolean) => { shop = on }

const EN: Record<string, string> = { salon: 'shop', Salon: 'Shop' }
export const shopWords = (s: string) => s.replace(/صالون/g, 'محل').replace(/\b[Ss]alon(?=s?\b)/g, (w) => EN[w])

/** `feat.*` names the kinds of business themselves ("Salon", "Fast till"), so it stays as it is. */
export const words = {
  type: 'postProcessor' as const, name: 'words',
  process: (v: unknown, key: string | string[]) => (shop && typeof v === 'string' && !String(key).startsWith('feat.') ? shopWords(v) : v) as string,
}
