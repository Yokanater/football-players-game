import { describe, expect, it } from 'vitest'

import archive from '../data/team_seasons.json'

describe('combined football archive', () => {
  it('contains every supported league', () => {
    const counts = archive.teamSeasons.reduce<Record<string, number>>(
      (result, record) => {
        result[record.competition] = (result[record.competition] ?? 0) + 1
        return result
      },
      {},
    )

    expect(counts).toEqual({
      Bundesliga: 144,
      'La Liga': 160,
      'Ligue 1': 160,
      'Premier League': 586,
    })
  })

  it('has a complete, positioned XI for every club-season', () => {
    for (const record of archive.teamSeasons) {
      expect(record.startingXi).toHaveLength(11)
      expect(record.startingXi.every((player) => player.formationRole)).toBe(true)
    }
  })
})
