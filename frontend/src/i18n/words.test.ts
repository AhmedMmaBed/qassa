import { afterEach, expect, it } from 'vitest'
import { setShopWords, shopWords, words } from './words'

afterEach(() => { setShopWords(false) })

it('changes the word with its prefixes and endings', () => {
  expect(shopWords('من رقم الصالون، للصالونات وصالونك')).toBe('من رقم المحل، للمحلات ومحلك')
  expect(shopWords('the salon’s number, Salons and a salon.')).toBe('the shop’s number, Shops and a shop.')
})

it('only for shops, and never the names of the business kinds', () => {
  expect(words.process('واتساب الصالون', ['nav.whatsapp'])).toBe('واتساب الصالون')
  setShopWords(true)
  expect(words.process('واتساب الصالون', ['nav.whatsapp'])).toBe('واتساب المحل')
  expect(words.process('صالون', ['feat.mode.salon'])).toBe('صالون')
})
