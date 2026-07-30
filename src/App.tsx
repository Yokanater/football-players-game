import {
  ArrowRight,
  Check,
  CircleHelp,
  Eye,
  RotateCcw,
  Search,
  X,
} from 'lucide-react'
import { useMemo, useState } from 'react'
import type { FormEvent } from 'react'

import archive from '../data/team_seasons.json'
import { dailyIndex, normalizeName } from './game'

type Player = {
  playerId: string
  name: string
  position: 'GK' | 'DEF' | 'MID' | 'FWD'
  appearances: number
  starts: number
  startRank: number
  formationRole: string
  roleSource: string
  selectedInXi: boolean
}

type TeamSeason = {
  id: string
  competition: string
  season: string
  seasonStartYear: number
  club: {
    id: string
    name: string
    website: string | null
  }
  matchesPlayed: number
  formation: string
  formationSource: string
  formationMatches: number
  startingXi: Player[]
}

const teamSeasons = archive.teamSeasons as TeamSeason[]
const competitionCount = new Set(
  teamSeasons.map((record) => record.competition),
).size
const playerNames = Array.from(
  new Set(teamSeasons.flatMap((record) => record.startingXi.map((player) => player.name))),
).sort((left, right) => left.localeCompare(right))

const featuredId = 'PL-2003-120'
const featuredPuzzle =
  teamSeasons.find((record) => record.id === featuredId) ?? teamSeasons[0]
const dailyPuzzle = featuredPuzzle ?? teamSeasons[dailyIndex(teamSeasons.length)]
const MAX_MISSES = 3

function playerRows(players: Player[]) {
  const roleOrder: Record<Player['position'], Record<string, number>> = {
    FWD: { LW: 0, ST: 1, RW: 2 },
    MID: { LM: 0, CDM: 1, CM: 2, CAM: 3, RM: 4 },
    DEF: { LWB: 0, LB: 1, CB: 2, RB: 3, RWB: 4 },
    GK: { GK: 0 },
  }
  const groups = [
    players.filter((player) => player.position === 'FWD'),
    players.filter((player) => player.position === 'MID'),
    players.filter((player) => player.position === 'DEF'),
    players.filter((player) => player.position === 'GK'),
  ]
  return groups
    .filter((group) => group.length > 0)
    .map((group) =>
      [...group].sort(
        (left, right) =>
          (roleOrder[left.position][left.formationRole] ?? 99) -
          (roleOrder[right.position][right.formationRole] ?? 99),
      ),
    )
}

function PlayerCard({
  player,
  solved,
  revealed,
}: {
  player: Player
  solved: boolean
  revealed: boolean
}) {
  return (
    <div
      className={`player-card ${solved ? 'is-solved' : ''} ${revealed && !solved ? 'is-revealed' : ''}`}
      aria-label={
        solved || revealed
          ? `${player.name}, ${player.formationRole}, ${player.starts} starts`
          : `Unknown ${player.formationRole}, ${player.starts} starts`
      }
    >
      <div className="player-token" aria-hidden="true">
        <span>{solved ? <Check /> : revealed ? player.startRank : '?'}</span>
      </div>
      <div className="player-copy">
        <strong>{solved || revealed ? player.name : player.formationRole}</strong>
        <span>{player.starts} starts</span>
      </div>
    </div>
  )
}

export function App() {
  const [mode, setMode] = useState<'daily' | 'practice'>('daily')
  const [puzzle, setPuzzle] = useState<TeamSeason>(dailyPuzzle)
  const [guess, setGuess] = useState('')
  const [solved, setSolved] = useState<Set<string>>(new Set())
  const [misses, setMisses] = useState<string[]>([])
  const [revealed, setRevealed] = useState(false)
  const [showRules, setShowRules] = useState(false)
  const [message, setMessage] = useState('Eleven names. Three strikes. Take your shot.')

  const rows = playerRows(puzzle.startingXi)
  const ended = revealed || solved.size === puzzle.startingXi.length
  const suggestions = useMemo(() => {
    const query = normalizeName(guess)
    if (query.length < 2 || ended) return []
    return playerNames
      .filter((name) => normalizeName(name).includes(query))
      .slice(0, 5)
  }, [guess, ended])

  function reset(nextPuzzle = puzzle, nextMode = mode) {
    setPuzzle(nextPuzzle)
    setMode(nextMode)
    setGuess('')
    setSolved(new Set())
    setMisses([])
    setRevealed(false)
    setMessage('Eleven names. Three strikes. Take your shot.')
  }

  function switchMode(nextMode: 'daily' | 'practice') {
    if (nextMode === 'daily') {
      reset(dailyPuzzle, nextMode)
      return
    }

    const candidates = teamSeasons.filter((record) => record.id !== puzzle.id)
    const nextPuzzle = candidates[Math.floor(Math.random() * candidates.length)] ?? dailyPuzzle
    reset(nextPuzzle, nextMode)
  }

  function nextPractice() {
    const candidates = teamSeasons.filter((record) => record.id !== puzzle.id)
    const nextPuzzle = candidates[Math.floor(Math.random() * candidates.length)] ?? dailyPuzzle
    reset(nextPuzzle, 'practice')
  }

  function submitGuess(event: FormEvent) {
    event.preventDefault()
    const normalized = normalizeName(guess)
    if (!normalized || ended) return

    const match = puzzle.startingXi.find(
      (player) => normalizeName(player.name) === normalized,
    )
    if (match) {
      if (solved.has(match.playerId)) {
        setMessage(`${match.name} is already on your team sheet.`)
      } else {
        const nextSolved = new Set(solved).add(match.playerId)
        setSolved(nextSolved)
        setMessage(
          nextSolved.size === 11
            ? 'Full time. You named the entire XI.'
            : `${match.name} is in. ${11 - nextSolved.size} to find.`,
        )
      }
      setGuess('')
      return
    }

    const label = guess.trim()
    if (misses.some((name) => normalizeName(name) === normalized)) {
      setMessage(`You already tried ${label}.`)
      setGuess('')
      return
    }

    const nextMisses = [...misses, label]
    setMisses(nextMisses)
    setGuess('')
    if (nextMisses.length >= MAX_MISSES) {
      setRevealed(true)
      setMessage('Full time. The missing names are on the pitch.')
    } else {
      setMessage(`${label} is not in this XI. ${MAX_MISSES - nextMisses.length} strikes left.`)
    }
  }

  return (
    <div className="app-shell">
      <header className="site-header">
        <a className="brand" href="/" aria-label="Missing XI home">
          <span className="brand-ball" aria-hidden="true" />
          <strong>Missing XI</strong>
        </a>

        <div className="header-actions">
          <div className="mode-switch" aria-label="Game mode">
            <button
              className={mode === 'daily' ? 'active' : ''}
              onClick={() => switchMode('daily')}
            >
              Daily
            </button>
            <button
              className={mode === 'practice' ? 'active' : ''}
              onClick={() => switchMode('practice')}
            >
              Practice
            </button>
          </div>
          <button className="icon-button" onClick={() => setShowRules((value) => !value)}>
            <CircleHelp aria-hidden="true" />
            <span className="sr-only">How to play</span>
          </button>
        </div>
      </header>

      {showRules && (
        <section className="rules" aria-label="How to play">
          <div>
            <span className="eyebrow">How to play</span>
            <p>
              Name the eleven players who started the most league matches for the
              displayed club-season. Accents and apostrophes are optional.
            </p>
          </div>
          <button onClick={() => setShowRules(false)} aria-label="Close rules">
            <X aria-hidden="true" />
          </button>
        </section>
      )}

      <main>
        <section className="match-heading">
          <div className="club-stamp" aria-hidden="true">
            <span>{puzzle.club.name.charAt(0)}</span>
          </div>
          <div className="heading-copy">
            <span className="match-kicker">
              {puzzle.competition} · Who started most often?
            </span>
            <h1>
              <span className="club-name">{puzzle.club.name}</span>
              <span className="season-divider" aria-hidden="true">/</span>
              <span className="season">{puzzle.season.replace('/', '–')}</span>
            </h1>
          </div>
          <div className="formation-label">
            <span>Shape</span>
            <strong>{puzzle.formation}</strong>
          </div>
        </section>

        <div className="game-board">
          <div className="game-layout">
            <section className="pitch-wrap" aria-label="Starting eleven pitch">
              <div className="pitch-toolbar">
                <span>Starting XI</span>
              </div>
              <div className="pitch">
                <div className="pitch-markings" aria-hidden="true">
                  <span className="halfway" />
                  <span className="centre-circle" />
                  <span className="box box-top" />
                  <span className="box box-bottom" />
                </div>
                <div className="formation">
                  {rows.map((row, rowIndex) => (
                    <div className="formation-row" key={`${row[0]?.position}-${rowIndex}`}>
                      {row.map((player) => (
                        <PlayerCard
                          key={player.playerId}
                          player={player}
                          solved={solved.has(player.playerId)}
                          revealed={revealed}
                        />
                      ))}
                    </div>
                  ))}
                </div>
              </div>
            </section>

            <aside className="control-panel">
              <div className="panel-intro">
                <span className="eyebrow">Three strikes</span>
                <h2>Name the team sheet</h2>
                <p>Find the eleven players with the most league starts.</p>
              </div>

              <div className="progress-block">
                <div>
                  <span className="eyebrow">Players found</span>
                  <strong>
                    {String(solved.size).padStart(2, '0')}
                    <span>/11</span>
                  </strong>
                </div>
                <div className="progress-track" aria-label={`${solved.size} of 11 found`}>
                  {Array.from({ length: 11 }, (_, index) => (
                    <span className={index < solved.size ? 'filled' : ''} key={index} />
                  ))}
                </div>
              </div>

              <form className="guess-form" onSubmit={submitGuess}>
                <label htmlFor="player-guess">Player name</label>
                <div className="input-wrap">
                  <Search aria-hidden="true" />
                  <input
                    id="player-guess"
                    value={guess}
                    onChange={(event) => setGuess(event.target.value)}
                    placeholder="Type a footballer"
                    autoComplete="off"
                    disabled={ended}
                  />
                  <button type="submit" disabled={!guess.trim() || ended} aria-label="Submit guess">
                    <ArrowRight aria-hidden="true" />
                    <span>Guess</span>
                  </button>
                </div>
                {suggestions.length > 0 && (
                  <div className="suggestions">
                    {suggestions.map((name) => (
                      <button key={name} type="button" onClick={() => setGuess(name)}>
                        {name}
                      </button>
                    ))}
                  </div>
                )}
              </form>

              <p className="game-message" aria-live="polite">
                {message}
              </p>

              <div className="strikes">
                <div className="strikes-label">
                  <span>Missed guesses</span>
                  <span>{misses.length}/{MAX_MISSES}</span>
                </div>
                <div className="strike-marks" aria-label={`${misses.length} strikes used`}>
                  {[0, 1, 2].map((index) => (
                    <span className={index < misses.length ? 'used' : ''} key={index}>
                      <X aria-hidden="true" />
                    </span>
                  ))}
                </div>
                {misses.length > 0 && (
                  <p>{misses.join(' · ')}</p>
                )}
              </div>

              <div className="panel-actions">
                <button
                  className="secondary-button"
                  onClick={() => {
                    setRevealed(true)
                    setMessage('The full team sheet is revealed.')
                  }}
                  disabled={ended}
                >
                  <Eye aria-hidden="true" />
                  Reveal XI
                </button>
                {mode === 'practice' && (
                  <button className="primary-button" onClick={nextPractice}>
                    <RotateCcw aria-hidden="true" />
                    Next club
                  </button>
                )}
              </div>
            </aside>
          </div>

          <footer className="archive-strip">
            <span>Top eleven by recorded league starts</span>
            <span>{teamSeasons.length.toLocaleString()} club-seasons in the archive</span>
            <span>{competitionCount} leagues · one archive</span>
          </footer>
        </div>
      </main>

    </div>
  )
}
