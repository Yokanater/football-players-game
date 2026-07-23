import {
  ArrowRight,
  Check,
  CircleHelp,
  Eye,
  RotateCcw,
  Search,
  Shield,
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
  selectedInXi: boolean
}

type TeamSeason = {
  id: string
  season: string
  seasonStartYear: number
  club: {
    id: string
    name: string
    website: string | null
  }
  matchesPlayed: number
  startingXi: Player[]
}

const teamSeasons = archive.teamSeasons as TeamSeason[]
const playerNames = Array.from(
  new Set(teamSeasons.flatMap((record) => record.startingXi.map((player) => player.name))),
).sort((left, right) => left.localeCompare(right))

const featuredId = 'PL-2003-120'
const featuredPuzzle =
  teamSeasons.find((record) => record.id === featuredId) ?? teamSeasons[0]
const dailyPuzzle = featuredPuzzle ?? teamSeasons[dailyIndex(teamSeasons.length)]
const MAX_MISSES = 3

function playerRows(players: Player[]) {
  const groups = [
    players.filter((player) => player.position === 'FWD'),
    players.filter((player) => player.position === 'MID'),
    players.filter((player) => player.position === 'DEF'),
    players.filter((player) => player.position === 'GK'),
  ]
  return groups.filter((group) => group.length > 0)
}

function Crest({ clubName }: { clubName: string }) {
  const initials = clubName
    .split(/\s+/)
    .filter((word) => !['and', '&', 'of'].includes(word.toLowerCase()))
    .slice(0, 2)
    .map((word) => word[0])
    .join('')

  return (
    <div className="crest" aria-label={`${clubName} placeholder crest`}>
      <Shield aria-hidden="true" />
      <span>{initials}</span>
    </div>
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
          ? `${player.name}, ${player.position}, ${player.starts} starts`
          : `Unknown ${player.position}, ${player.starts} starts`
      }
    >
      <div className="shirt" aria-hidden="true">
        <span>{solved || revealed ? player.startRank : '?'}</span>
      </div>
      <div className="player-copy">
        <strong>{solved || revealed ? player.name : 'Missing player'}</strong>
        <span>
          {player.position} · {player.starts} starts
        </span>
      </div>
      {solved && <Check className="card-check" aria-hidden="true" />}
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
          <span>
            <strong>Missing XI</strong>
            <small>Premier League archive</small>
          </span>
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
          <div className="fixture-label">
            <span>{mode === 'daily' ? 'Daily team sheet · #001' : 'Archive practice'}</span>
            <span>{puzzle.matchesPlayed} league matches</span>
          </div>
          <div className="club-title">
            <Crest clubName={puzzle.club.name} />
            <div>
              <p>Who started most often?</p>
              <h1>
                {puzzle.club.name}
                <span>{puzzle.season}</span>
              </h1>
            </div>
          </div>
        </section>

        <div className="game-layout">
          <section className="pitch-wrap" aria-label="Starting eleven pitch">
            <div className="floodlights" aria-hidden="true" />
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
            <div className="progress-block">
              <div>
                <span className="eyebrow">Team sheet</span>
                <strong>
                  {String(solved.size).padStart(2, '0')}
                  <span>/11</span>
                </strong>
              </div>
              <div className="progress-track" aria-label={`${solved.size} of 11 found`}>
                <span style={{ width: `${(solved.size / 11) * 100}%` }} />
              </div>
            </div>

            <form className="guess-form" onSubmit={submitGuess}>
              <label htmlFor="player-guess">Name a player</label>
              <div className="input-wrap">
                <Search aria-hidden="true" />
                <input
                  id="player-guess"
                  value={guess}
                  onChange={(event) => setGuess(event.target.value)}
                  placeholder="Start typing…"
                  autoComplete="off"
                  disabled={ended}
                />
                <button type="submit" disabled={!guess.trim() || ended} aria-label="Submit guess">
                  <ArrowRight aria-hidden="true" />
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
                <span>Strikes</span>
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
      </main>

      <footer>
        <span>
          {archive.metadata.teamSeasonCount} club-seasons · {archive.metadata.coverage.start}–
          {archive.metadata.coverage.end}
        </span>
        <span>Built from recorded league starts</span>
      </footer>
    </div>
  )
}
