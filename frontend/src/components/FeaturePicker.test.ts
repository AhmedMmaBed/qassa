import { expect, test } from 'vitest'
import { toggleFeature } from './FeaturePicker'

const f = (code: string, requires: string[] = []) => ({ code, requires, name_ar: code, name_en: code, group: 'x' })
const ALL = [f('catalogue'), f('pos', ['catalogue']), f('held', ['pos']), f('barcode', ['catalogue'])]

test('ticking a feature ticks what it needs', () => {
  expect(toggleFeature([], 'held', ALL).sort()).toEqual(['catalogue', 'held', 'pos'])
})
test('unticking a feature unticks what depends on it and nothing else', () => {
  expect(toggleFeature(['catalogue', 'pos', 'held', 'barcode'], 'pos', ALL)).toEqual(['catalogue', 'barcode'])
})
