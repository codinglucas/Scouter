import { useMemo, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { day, earlyMatches } from '../format.ts'
import { useStore } from '../store.tsx'

const plain = (s: string) => s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase()

export default function Home() {
  const { pool, made, create, live, show } = useStore()
  const { clubs, leagues, own, season, updated } = pool.data
  const go = useNavigate()
  const [query, setQuery] = useState('')
  const [chosen, setLeague] = useState(leagues[0].id)
  const league = leagues.some((l) => l.id === chosen) ? chosen : leagues[0].id
  const early = earlyMatches(leagues.find((l) => l.id === league))
  const [name, setName] = useState('')
  const [wanted, setBase] = useState(leagues[0].id)
  const base = leagues.some((l) => l.id === wanted) ? wanted : leagues[0].id
  const found = useMemo(() => {
    const q = plain(query.trim())
    return q
      ? clubs.filter((c) => plain(`${c.name} ${c.city}`).includes(q))
      : clubs.filter((c) => c.league === league).sort((a, b) => b.strength - a.strength || a.name.localeCompare(b.name))
  }, [clubs, league, query])

  return (
    <div className="page home">
      <section className="ask">
        <h1>Who should your club sign?</h1>
        <p className="lead">
          Pick a team. Scouter finds its weak positions, suggests players who fit and would improve it, and says who to sell.
        </p>
        <form onSubmit={(e) => { e.preventDefault(); if (found[0]) go(`/team/${found[0].id}`) }}>
          <input
            type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search for a club"
            aria-label="Search for a club" autoComplete="off"
          />
        </form>
        {!own && (updated ? (
          <p className="season">
            <b>Current players,</b> {early ? `from only ${early} matches per club so far, so ratings are an early guess` : 'from the last 12 months'}.{' '}
            Updated {day(updated)}. You can also{' '}
            <button type="button" className="link" onClick={() => show('archive')}>see the 2017/18 archive</button> or{' '}
            <Link to="/data">load your own file</Link>.
          </p>
        ) : (
          <p className="season">
            <b>These players are from {season}.</b>{' '}
            {live ? <button type="button" className="link" onClick={() => show('live')}>Back to current players</button>
              : <>For today's players, or any other league, <Link to="/data">load your own file</Link>.</>}
          </p>
        ))}
      </section>

      <section aria-label="Clubs">
        {!query && leagues.length > 1 && (
          <div className="tabs" role="tablist" aria-label="League">
            {leagues.map((l) => (
              <button key={l.id} type="button" role="tab" aria-selected={league === l.id} onClick={() => setLeague(l.id)}>{l.name}</button>
            ))}
          </div>
        )}
        {found.length ? (
          <ul className="clubs">
            {found.map((c) => <li key={c.id}><Link to={`/team/${c.id}`}>{c.name}</Link></li>)}
          </ul>
        ) : (
          <p className="empty">No club called “{query}” in this data. <Link to="/data">Load a file</Link> that includes it, or build the squad below.</p>
        )}
      </section>

      <section className="build">
        <h2>Or build a squad yourself</h2>
        <form className="inline" onSubmit={(e) => { e.preventDefault(); if (name.trim()) go(`/team/${create(name.trim(), base)}?tab=squad`) }}>
          <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Team name" aria-label="Team name" maxLength={40} />
          <select value={base} onChange={(e) => setBase(e.target.value)} aria-label="League it plays in">
            {leagues.map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
          </select>
          <button type="submit" className="primary" disabled={!name.trim()}>Create team</button>
        </form>
        {made.length > 0 && <ul className="clubs">{made.map((m) => <li key={m.id}><Link to={`/team/${m.id}`}>{m.name}</Link></li>)}</ul>}
      </section>
    </div>
  )
}
