import { useEffect, useMemo, useState, type CSSProperties } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { accent } from '../colour.ts'
import {
  FORMATIONS, GROUP, POS_NAME, bestFormation, explain, lineup, needs, recommend, recommendAnywhere, sales, teamStyle, verdict,
  type Filters, type Pick, type Plan, type Player, type Pool, type Pos, type Team,
} from '../engine.ts'
import { Fingerprint, Meter, Pitch, Segmented } from '../parts.tsx'
import { day, earlyMatches } from '../format.ts'
import { useStore } from '../store.tsx'

type Tab = 'overview' | 'sign' | 'sell' | 'squad'
const TABS: [Tab, string][] = [['overview', 'Overview'], ['sign', 'Sign'], ['sell', 'Sell'], ['squad', 'Squad']]
const count = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`
const upper = (s: string) => s[0].toUpperCase() + s.slice(1)

export default function TeamPage() {
  const id = Number(useParams().id)
  const store = useStore()
  const { pool } = store
  const [params, setParams] = useSearchParams()
  const team = useMemo(() => store.team(id), [store, id])
  const [focus, setFocus] = useState<Player | null>(null)
  const tab = (params.get('tab') as Tab) ?? 'overview'
  const pos = params.get('pos') as Pos | null
  const picked = params.get('shape')
  const formation = picked && FORMATIONS[picked] ? picked : team ? bestFormation(team.squad) : '4-3-3'
  const set = (next: Record<string, string | null>) =>
    setParams((old) => {
      const p = new URLSearchParams(old)
      for (const [k, v] of Object.entries(next)) if (v) p.set(k, v); else p.delete(k)
      return p
    }, { replace: true })
  useEffect(() => setFocus(null), [id, tab, pos])
  const wants = useMemo(() => (team ? needs(pool, team, formation) : []), [pool, team, formation])

  if (!team) return <div className="page"><h1>Team not found</h1><p>It is not in the data that is loaded now. <Link to="/">Choose a club</Link></p></div>
  const axes = pool.data.axes.style
  const league = pool.data.leagues.find((l) => l.id === team.league)
  const small = team.squad.length < 11
  const shown: Tab = small ? 'squad' : tab

  return (
    <div className="team" style={{ '--accent': accent(team.colours) } as CSSProperties}>
      <aside>
        <p className="crumb">{league?.name}{earlyMatches(league) ? `, only ${earlyMatches(league)} matches so far` : ''}{pool.data.own ? '' : `, ${pool.data.updated ? `updated ${day(pool.data.updated)}` : pool.data.season}`}</p>
        <h1 className={team.name.length > 16 ? 'long' : ''}>{team.name}</h1>
        {team.squad.length > 0 && (
          <Fingerprint
            axes={axes} team={teamStyle(team, axes.length)} player={focus?.style}
            label={`How ${team.name} play${focus ? ` compared with ${focus.name}` : ''}`}
          />
        )}
        {focus && <p className="compare">Compared with <b>{focus.name}</b></p>}
      </aside>

      <div className="content">
        <div className="bar">
          <div className="tabs" role="tablist" aria-label="Team sections">
            {TABS.map(([t, name]) => (
              <button key={t} type="button" role="tab" aria-selected={shown === t} disabled={small && t !== 'squad'} onClick={() => set({ tab: t, pos: null })}>{name}</button>
            ))}
          </div>
          <label className="pick">
            Shape
            <select value={formation} onChange={(e) => set({ shape: e.target.value })}>
              {Object.keys(FORMATIONS).map((f) => <option key={f}>{f}</option>)}
            </select>
          </label>
        </div>
        {small && <p className="notice">Add at least 11 players to get advice. You have {team.squad.length}.</p>}
        {shown === 'overview' && <Overview pool={pool} team={team} formation={formation} wants={wants} open={(t, p) => set({ tab: t, pos: p ?? null })} />}
        {shown === 'sign' && <Sign pool={pool} team={team} formation={formation} pos={pos} setPos={(p) => set({ pos: p })} focus={focus} setFocus={setFocus} />}
        {shown === 'sell' && <Sell pool={pool} team={team} formation={formation} find={(p) => set({ tab: 'sign', pos: p })} />}
        {shown === 'squad' && <Squad team={team} />}
      </div>
    </div>
  )
}

function Overview({ pool, team, formation, wants, open }: {
  pool: Pool; team: Team; formation: string; wants: ReturnType<typeof needs>; open: (tab: Tab, pos?: Pos) => void
}) {
  const urgent = wants.filter((n) => n.score >= 0.4).slice(0, 3)
  const top = useMemo(() => recommendAnywhere(pool, team, formation, 'balanced').slice(0, 4), [pool, team, formation])
  const sell = useMemo(() => sales(pool, team, formation).filter((s) => s.call !== 'Keep').slice(0, 4), [pool, team, formation])
  return (
    <div className="overview">
      <section className="card needs">
        <h2>Where to strengthen</h2>
        {urgent.length ? (
          <ol>
            {urgent.map((n, i) => (
              <li key={n.pos}>
                <button type="button" className={i === 0 ? 'need first' : 'need'} onClick={() => open('sign', n.pos)}>
                  <b>{upper(POS_NAME[n.pos])}</b>
                  <span>{n.reasons.join('. ')}</span>
                </button>
              </li>
            ))}
          </ol>
        ) : <p>No urgent gap. Every starter holds up against the rest of the league.</p>}
      </section>
      <section className="card field">
        <Pitch filled={lineup(team.squad, formation)} urgent={new Set(urgent.map((n) => n.pos))} onSelect={(p) => open('sign', p)} />
      </section>
      <section className="card">
        <h2>Sign</h2>
        <ul className="short">
          {top.map((p) => (
            <li key={p.player.id}><b>{p.player.name}</b><span>{p.club.name}, {POS_NAME[p.pos]}</span><em>{verdict(p.better)}</em></li>
          ))}
        </ul>
        <button type="button" className="text" onClick={() => open('sign')}>All suggestions</button>
      </section>
      <section className="card">
        <h2>Sell</h2>
        {sell.length ? (
          <ul className="short">
            {sell.map((s) => <li key={s.player.id}><b>{s.player.name}</b><span>{s.reasons[0]}</span><em>{s.call}</em></li>)}
          </ul>
        ) : <p>Nobody stands out as a sale.</p>}
        <button type="button" className="text" onClick={() => open('sell')}>Whole squad</button>
      </section>
    </div>
  )
}

const AGES: [string, string][] = [['', 'Any age'], ['21', '21 or under'], ['23', '23 or under'], ['25', '25 or under'], ['28', '28 or under']]

function Sign({ pool, team, formation, pos, setPos, focus, setFocus }: {
  pool: Pool; team: Team; formation: string; pos: Pos | null; setPos: (p: Pos | null) => void
  focus: Player | null; setFocus: (p: Player | null) => void
}) {
  const { add } = useStore()
  const [plan, setPlan] = useState<Plan>('balanced')
  const [age, setAge] = useState('')
  const [from, setFrom] = useState('')
  const [reach, setReach] = useState(true)
  const [limit, setLimit] = useState(12)
  const picks = useMemo(() => {
    const filters: Filters = { maxAge: age ? Number(age) : undefined, league: from || undefined, realistic: reach }
    return pos ? recommend(pool, team, formation, pos, plan, filters) : recommendAnywhere(pool, team, formation, plan, filters)
  }, [pool, team, formation, pos, plan, age, from, reach])
  const slots = [...new Set(FORMATIONS[formation].map((s) => s.pos))]
  const early = earlyMatches(pool.data.leagues.find((l) => l.id === team.league))
  const unrated = pos === 'GK' && !pool.data.players.some((p) => p.group === 'GK' && p.sd)

  return (
    <section>
      <div className="positions" role="radiogroup" aria-label="Position">
        <button type="button" role="radio" aria-checked={!pos} onClick={() => setPos(null)}>Anywhere</button>
        {slots.map((p) => (
          <button key={p} type="button" role="radio" aria-checked={pos === p} title={upper(POS_NAME[p])} onClick={() => setPos(p)}>{p}</button>
        ))}
      </div>
      <div className="filters">
        <Segmented label="Plan" value={plan} onChange={setPlan} options={[['now', 'Win now'], ['balanced', 'Balanced'], ['build', 'Build']]} />
        <select value={age} onChange={(e) => setAge(e.target.value)} aria-label="Age">{AGES.map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select>
        {pool.data.leagues.length > 1 && (
          <select value={from} onChange={(e) => setFrom(e.target.value)} aria-label="Playing in">
            <option value="">Any league</option>
            {pool.data.leagues.map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
          </select>
        )}
        {!pool.data.own && (
          <label className="check" title="Hides players at much stronger clubs. 87% of real signings in summer 2018 were within this reach.">
            <input type="checkbox" checked={reach} onChange={(e) => setReach(e.target.checked)} />Realistic only
          </label>
        )}
      </div>
      {early && !unrated && <p className="early">Early ratings, from {early} matches per club. Expect changes as more matches come in.</p>}
      {unrated ? <p className="empty">{early ? 'Goalkeepers are rated once there are 8 matches per club.' : 'Goalkeepers are not rated here, because these stats do not describe goalkeeping.'}</p>
        : !picks.length ? <p className="empty">Nobody matches. Try another age, league or position{reach && !pool.data.own ? ', or turn off “Realistic only”' : ''}.</p> : (
          <ol className="picks">
            {picks.slice(0, limit).map((p) => (
              <PickRow
                key={`${p.pos}${p.player.id}`} pick={p} pool={pool} team={team} open={focus?.id === p.player.id}
                toggle={() => setFocus(focus?.id === p.player.id ? null : p.player)} add={() => add(team.id, p.player)}
              />
            ))}
          </ol>
        )}
      {!unrated && picks.length > limit && <button type="button" className="text" onClick={() => setLimit(limit + 12)}>Show more</button>}
    </section>
  )
}

function PickRow({ pick, pool, team, open, toggle, add }: {
  pick: Pick; pool: Pool; team: Team; open: boolean; toggle: () => void; add: () => void
}) {
  const { player: p, club } = pick
  const why = useMemo(() => (open ? explain(pool, team, pick) : null), [open, pool, team, pick])
  return (
    <li className={open ? 'open' : ''}>
      <button type="button" className="row" aria-expanded={open} onClick={toggle}>
        <span className="score" aria-label={`Score ${Math.round(pick.score)} of 100`}>{Math.round(pick.score)}</span>
        <span className="name"><b>{p.name}</b><span>{club.name}{p.age === null ? '' : `, ${Math.floor(p.age)}`}</span></span>
        <span className="where">{pick.pos}</span>
        <span className="verdict">{verdict(pick.better)}</span>
      </button>
      {why && (
        <div className="why">
          <div className="opinions">
            <div><h3>Improvement</h3><p>{why.improve}</p></div>
            <div><h3>Team fit</h3><p>{why.fit}</p></div>
            <div><h3>League fit</h3><p>{why.league}</p></div>
            {why.watch.length > 0 && <div><h3>Keep in mind</h3><p>{why.watch.join('. ')}.</p></div>}
          </div>
          <div className="meters">
            <Meter label="Better" value={pick.better} note="Chance of being better than the starter being replaced" />
            <Meter label="Team fit" value={pick.teamFit} />
            <Meter label="League fit" value={pick.leagueFit} />
            <Meter label="Age" value={pick.ageFit} note="Younger scores higher" />
            <p className="facts">
              {p.minutes.toLocaleString('en')} minutes, {count(p.goals, 'goal')}, {count(p.assists, 'assist')}
              {p.height ? `, ${p.height} cm` : ''}{p.foot ? `, ${p.foot}-footed` : ''}
            </p>
            <button type="button" className="primary" onClick={add}>Try in squad</button>
          </div>
        </div>
      )}
    </li>
  )
}

function Sell({ pool, team, formation, find }: { pool: Pool; team: Team; formation: string; find: (p: Pos) => void }) {
  const list = useMemo(() => sales(pool, team, formation), [pool, team, formation])
  return (
    <section>
      <p className="notice">
        This weighs level, role, age and style. It cannot see contracts, wages, injuries or fees, and in our test it did not predict who
        clubs really sold. <Link to="/method">See the test</Link>
      </p>
      {(['Sell', 'Listen to offers', 'Keep'] as const).map((call) => {
        const rows = list.filter((s) => s.call === call)
        return rows.length > 0 && (
          <div key={call} className="group">
            <h2>{call} <span>{rows.length}</span></h2>
            <ul className="sales">
              {rows.map((s) => (
                <li key={s.player.id}>
                  <div><b>{s.player.name}</b><span>{s.player.position}{s.player.age === null ? '' : `, ${Math.floor(s.player.age)}`}</span></div>
                  <p>{s.reasons.join('. ')}.{s.replaceFirst && call !== 'Keep' ? ' Sign a replacement first: there is no other regular there.' : ''}</p>
                  {call !== 'Keep' && FORMATIONS[formation].some((f) => f.pos === s.player.position) && (
                    <button type="button" className="text" onClick={() => find(s.player.position)}>Find a replacement</button>
                  )}
                </li>
              ))}
            </ul>
          </div>
        )
      })}
    </section>
  )
}

const ORDER: Pos[] = ['GK', 'RB', 'CB', 'LB', 'DM', 'CM', 'AM', 'RW', 'LW', 'ST']
const plain = (s: string) => s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase()

function Squad({ team }: { team: Team }) {
  const { pool, add, drop, reset, edited } = useStore()
  const [query, setQuery] = useState('')
  const inside = new Set(team.squad.map((p) => p.id))
  const q = plain(query.trim())
  const found = q.length < 2 ? [] : pool.data.players
    .filter((p) => !inside.has(p.id) && plain(`${p.name} ${p.full}`).includes(q)).sort((a, b) => b.minutes - a.minutes).slice(0, 8)
  const squad = [...team.squad].sort((a, b) => ORDER.indexOf(a.position) - ORDER.indexOf(b.position) || b.minutes - a.minutes)
  return (
    <section>
      <div className="filters">
        <input type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Add a player by name" aria-label="Add a player by name" />
        {edited(team.id) && <button type="button" className="text" onClick={() => reset(team.id)}>Undo all changes</button>}
      </div>
      {q.length >= 2 && (
        <ul className="found">
          {found.map((p) => (
            <li key={p.id}>
              <button type="button" onClick={() => { add(team.id, p); setQuery('') }}><b>{p.name}</b> {pool.club.get(p.team)?.name}, {p.position}<span>Add</span></button>
            </li>
          ))}
          {!found.length && <li className="empty">No other player matches “{query}”.</li>}
        </ul>
      )}
      <div className="scroll">
        <table>
          <thead><tr><th>Player</th><th>Pos</th><th>Age</th><th>Minutes</th><th title="Share of the league's regulars in the position the player rates above">Level in league</th><th><span className="sr">Remove</span></th></tr></thead>
          <tbody>
            {squad.map((p) => (
              <tr key={p.id}>
                <th scope="row">{p.name}{p.team !== team.id && <span className="tag">added</span>}</th>
                <td>{p.position}</td><td>{p.age === null ? '–' : Math.floor(p.age)}</td><td>{p.minutes.toLocaleString('en')}</td>
                <td>{!p.sd ? 'Not rated' : `${Math.round(pool.standing(p.rating, team.league, GROUP[p.position]) * 100)}%`}</td>
                <td><button type="button" className="x" onClick={() => drop(team.id, p)} aria-label={`Remove ${p.name}`}>×</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}
