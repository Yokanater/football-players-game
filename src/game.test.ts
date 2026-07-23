import { describe, expect, it } from 'vitest'

import { dailyIndex, normalizeName } from './game'

describe('normalizeName', () => {
  it('matches accents and punctuation consistently', () => {
    expect(normalizeName("N'Golo Kanté")).toBe('ngolo kante')
  })
})

describe('dailyIndex', () => {
  it('is deterministic and stays inside the archive', () => {
    const date = new Date(2026, 6, 23)
    expect(dailyIndex(586, date)).toBe(dailyIndex(586, date))
    expect(dailyIndex(586, date)).toBeLessThan(586)
  })
})
