// Would Scouter have agreed with real clubs? Runs the app's own engine against summer 2018 transfers.
//   node scripts/backtest.ts      (after `python -m scouter`)
// Writes its results into public/data/evaluation.json, which the Method page shows.
import { readFileSync, writeFileSync } from 'node:fs'
import { MAX_STEP_DOWN, Pool, bestFormation, recommend, sales, type Dataset, type Pick } from '../src/engine.ts'

const read = (path: string) => JSON.parse(readFileSync(new URL(path, import.meta.url), 'utf8'))
const data = { ...read('../public/data/scouter.json'), own: false } as Dataset
const summer = read('../../data/build/summer_2018.json') as { player: number; to: number | null; moved: boolean; loan: boolean | null }[]
const pool = new Pool(data)
const teams = new Map(data.clubs.map((c) => [c.id, pool.team(c.id)]))
const formation = new Map([...teams].map(([id, t]) => [id, bestFormation(t.squad)]))
const round = (v: number, d = 3) => Math.round(v * 10 ** d) / 10 ** d
const mean = (v: number[]) => v.reduce((a, b) => a + b, 0) / v.length

// ---- signings: rank the player a club really bought among everyone it could have bought there
const signings = summer.filter((s) => s.to && (pool.player.get(s.player)?.minutes ?? 0) >= 900)
const rankings: Record<string, (p: Pick, to: number) => number> = {
  'highest rating': (p) => p.player.rating,
  'youngest': (p) => -(p.player.age ?? 40),
  'improvement only': (p) => p.better,
  'team fit only': (p) => p.teamFit,
  'league fit only': (p) => p.leagueFit,
  'Scouter score': (p) => p.score,
}
const places: Record<string, number[]> = Object.fromEntries(Object.keys(rankings).map((k) => [k, []]))
const realisticPlaces: number[] = []
const sizes: number[] = []
let kept = 0
let better = 0
for (const s of signings) {
  const player = pool.player.get(s.player)!
  const team = teams.get(s.to!)!
  const all = recommend(pool, team, formation.get(s.to!)!, player.position, 'balanced', { realistic: false })
  const actual = all.find((p) => p.player.id === s.player)
  if (!actual) continue
  sizes.push(all.length)
  if (actual.better >= 0.5) better++
  for (const [name, by] of Object.entries(rankings)) {
    const own = by(actual, s.to!)
    const above = all.filter((p) => by(p, s.to!) > own).length
    const ties = all.filter((p) => by(p, s.to!) === own).length - 1
    places[name].push(1 - (above + ties / 2) / (all.length - 1))
  }
  const near = all.filter((p) => p.club.strength - team.strength <= MAX_STEP_DOWN)
  if (near.includes(actual)) {
    kept++
    realisticPlaces.push(1 - near.filter((p) => p.score > actual.score).length / Math.max(1, near.length - 1))
  }
}
const topShare = (v: number[], share: number) => mean(v.map((p) => (p >= 1 - share ? 1 : 0)))
const standardError = (v: number[]) => Math.sqrt(mean(v.map((p) => (p - mean(v)) ** 2)) / v.length)

// ---- sales: do players with a high sell score really leave more often?
const auc = (score: number[], left: boolean[]) => {
  const pos = score.filter((_, i) => left[i])
  const neg = score.filter((_, i) => !left[i])
  let wins = 0
  for (const a of pos) for (const b of neg) wins += a > b ? 1 : a === b ? 0.5 : 0
  return wins / (pos.length * neg.length)
}
const moved = new Map(summer.map((s) => [s.player, s.moved]))
const rows = [...teams.values()].flatMap((t) => sales(pool, t, formation.get(t.id)!)).filter((s) => moved.has(s.player.id))
const left = rows.map((r) => moved.get(r.player.id)!)
const rateOf = (call: string) => {
  const i = rows.map((r, k) => (r.call === call ? k : -1)).filter((k) => k >= 0)
  return { call, players: i.length, left: round(mean(i.map((k) => (left[k] ? 1 : 0)))) }
}

const report = {
  signings: {
    count: sizes.length,
    candidates_each: Math.round(mean(sizes)),
    rated_better_than_incumbent: round(better / sizes.length),
    within_reach: round(kept / sizes.length),
    rankings: [{ name: 'random order', average_percentile: 0.5, error: 0, in_top_10pct: 0.1, in_top_25pct: 0.25 }, ...Object.entries(places).map(([name, v]) => ({
      name, average_percentile: round(mean(v)), error: round(standardError(v)), in_top_10pct: round(topShare(v, 0.1)), in_top_25pct: round(topShare(v, 0.25)),
    }))],
  },
  sales: {
    players: rows.length,
    left: round(mean(left.map(Number))),
    auc: [
      { name: 'random order', auc: 0.5 },
      { name: 'fewest minutes', auc: round(auc(rows.map((r) => -r.player.minutes), left)) },
      { name: 'oldest', auc: round(auc(rows.map((r) => r.player.age ?? 0), left)) },
      { name: 'lowest rating', auc: round(auc(rows.map((r) => -r.player.rating), left)) },
      { name: 'Scouter sell score', auc: round(auc(rows.map((r) => r.score), left)) },
    ],
    by_call: ['Sell', 'Listen to offers', 'Keep'].map(rateOf),
  },
}
const path = new URL('../public/data/evaluation.json', import.meta.url)
writeFileSync(path, JSON.stringify({ ...read('../public/data/evaluation.json'), backtest: report }, null, 2))
console.log(JSON.stringify(report, null, 1))
console.log('within reach only, average percentile:', round(mean(realisticPlaces)))
