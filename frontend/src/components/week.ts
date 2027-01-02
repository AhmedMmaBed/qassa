/** Days as the server counts them (0 = Monday), in the order of a week in Kuwait. */
export const WEEK = [5, 6, 0, 1, 2, 3, 4]
export const dayName = (d: number, lang: string) => new Date(Date.UTC(2024, 0, 1 + d)).toLocaleDateString(lang === 'ar' ? 'ar-KW' : 'en-GB', { weekday: 'short', timeZone: 'UTC' })
export const flip = (list: number[], id: number) => (list.includes(id) ? list.filter((x) => x !== id) : [...list, id])
