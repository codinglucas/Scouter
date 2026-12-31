// The recommendation engine. It runs entirely in the browser, on the built-in open data or on a file the
// user loads, and the backtest (scripts/backtest.ts) runs exactly this code.

export type Pos = 'GK' | 'CB' | 'LB' | 'RB' | 'DM' | 'CM' | 'AM' | 'LW' | 'RW' | 'ST'
export type Group = 'GK' | 'CB' | 'FB' | 'DM' | 'CM' | 'AM' | 'W' | 'ST'
export const POSITIONS: Pos[] = ['GK', 'CB', 'LB', 'RB', 'DM', 'CM', 'AM', 'LW', 'RW', 'ST']
export const GROUP: Record<Pos, Group> = {
  GK: 'GK', CB: 'CB', LB: 'FB', RB: 'FB', DM: 'DM', CM: 'CM', AM: 'AM', LW: 'W', RW: 'W', ST: 'ST',
}

export interface Player {
  id: number
  name: string
  full: string
  age: number | null
  foot: string | null
  height: number | null
  from: string | null
  team: number
  minutes: number
  starts: number
  position: Pos
  group: Group
  at: Partial<Record<Pos, number>> // share of minutes in each position
  rating: number // goals added per 90 above an average player in the position, at a neutral club
  sd: number // 0 means the player has no rating (goalkeepers in a user's file)
  parts: number[]
  style: number[] // z-scores inside the position
  stats: number[]
  goals: number
  assists: number
}
export interface Club { id: number; name: string; city: string; league: string; strength: number; colours: string[] }
export interface League { id: string; name: string; strength: number; matches?: number } // matches per club, live data only
export interface Dataset {
  season: string
  own: boolean // loaded from the user's file
  live?: boolean // current players, refreshed daily
  updated?: string // date of the newest match in it
  axes: { style: string[]; stats: string[]; parts: string[] }
  leagues: League[]
  clubs: Club[]
  slope: Record<Group, number>
  average: Record<Group, number>
  basic: { stats: string[]; k: number; weights: Record<Group, number[]>; sd: Record<Group, number> }
  sources: Source[]
  players: Player[]
}
export interface Source { name: string; licence: string; url: string; licence_url: string; credit: string; used_for: string }

export interface Team { id: number; name: string; league: string; strength: number; colours: string[]; squad: Player[] }
export interface Slot { key: string; pos: Pos; x: number; y: number }
export type Plan = 'now' | 'balanced' | 'build'

// ---------------------------------------------------------------- formations

const line = (y: number, ...slots: [Pos, number][]) => slots.map(([pos, x]) => ({ pos, x, y }))
const shape = (...rows: { pos: Pos; x: number; y: number }[][]): Slot[] =>
  rows.flat().map((s, i) => ({ ...s, key: `${s.pos}${i}` }))
const BACK4 = line(74, ['LB', 13], ['CB', 37], ['CB', 63], ['RB', 87])
export const FORMATIONS: Record<string, Slot[]> = {
  '4-3-3': shape(line(91, ['GK', 50]), BACK4, line(57, ['DM', 50]), line(44, ['CM', 29], ['CM', 71]), line(21, ['LW', 15], ['RW', 85]), line(12, ['ST', 50])),
  '4-2-3-1': shape(line(91, ['GK', 50]), BACK4, line(55, ['DM', 35], ['CM', 65]), line(32, ['LW', 15], ['AM', 50], ['RW', 85]), line(12, ['ST', 50])),
  '4-4-2': shape(line(91, ['GK', 50]), BACK4, line(48, ['LW', 13], ['DM', 37], ['CM', 63], ['RW', 87]), line(17, ['ST', 35], ['ST', 65])),
  '3-5-2': shape(line(91, ['GK', 50]), line(75, ['CB', 25], ['CB', 50], ['CB', 75]), line(50, ['LB', 10], ['DM', 50], ['RB', 90]), line(41, ['CM', 30], ['CM', 70]), line(15, ['ST', 35], ['ST', 65])),
}
// Who may fill a slot when nobody plays exactly there, and how much of their minutes counts.
const NEAR: Record<Pos, Partial<Record<Pos, number>>> = {
  GK: {}, CB: {}, LB: { LW: 0.3 }, RB: { RW: 0.3 }, DM: { CM: 0.7 }, CM: { DM: 0.7, AM: 0.6 }, AM: { CM: 0.6, ST: 0.4 },
  LW: { AM: 0.5, RW: 0.6, ST: 0.35 }, RW: { AM: 0.5, LW: 0.6, ST: 0.35 }, ST: { AM: 0.35, LW: 0.3, RW: 0.3 },
}
const suits = (p: Player, pos: Pos) => {
  let share = p.at[pos] ?? 0
  for (const [near, weight] of Object.entries(NEAR[pos])) share += (p.at[near as Pos] ?? 0) * weight
  return Math.min(1, share)
}
/** Candidates must really have played there: a fifth of their minutes, or their main position. */
export const plays = (p: Player, pos: Pos) => p.position === pos || (p.at[pos] ?? 0) >= 0.2

export interface Filled { slot: Slot; starter: Player | null; backups: Player[] }

export function lineup(squad: Player[], formation: string): Filled[] {
  const slots = FORMATIONS[formation]
  const pairs = slots
    .flatMap((slot) => squad.map((p) => ({ slot, p, w: p.minutes * suits(p, slot.pos) })))
    .filter((x) => x.w > 0)
    .sort((a, b) => b.w - a.w)
  const chosen = new Map<string, Player>()
  const used = new Set<number>()
  for (const { slot, p } of pairs) {
    if (chosen.has(slot.key) || used.has(p.id)) continue
    chosen.set(slot.key, p)
    used.add(p.id)
  }
  return slots.map((slot) => ({
    slot,
    starter: chosen.get(slot.key) ?? null,
    backups: squad
      .filter((p) => !used.has(p.id) && plays(p, slot.pos))
      .sort((a, b) => b.minutes - a.minutes),
  }))
}

/** The shape that gets most of the squad's real minutes on the pitch. */
export function bestFormation(squad: Player[]): string {
  const minutes = (f: string) =>
    lineup(squad, f).reduce((sum, { slot, starter }) => sum + (starter ? starter.minutes * suits(starter, slot.pos) : 0), 0)
  return Object.keys(FORMATIONS).reduce((best, f) => (minutes(f) > minutes(best) ? f : best))
}

// ---------------------------------------------------------------- numbers

export const phi = (z: number) => {
  const t = 1 / (1 + 0.2316419 * Math.abs(z))
  const tail = 0.3989423 * Math.exp((-z * z) / 2) * t *
    (0.3193815 + t * (-0.3565638 + t * (1.781478 + t * (-1.821256 + t * 1.330274))))
  return z > 0 ? 1 - tail : tail
}
/** Probability that a is really the better player; well calibrated on held-out matches (see Method). */
export const chanceBetter = (a: Player, b: Player) => phi((a.rating - b.rating) / Math.hypot(a.sd, b.sd))
/** Goals over a full season of 3,000 minutes. */
export const perSeason = (rating: number) => (rating / 90) * 3000

function weightedStyle(players: Player[], axes: number): { mean: number[]; minutes: number } {
  const mean = new Array<number>(axes).fill(0)
  let minutes = 0
  for (const p of players) {
    minutes += p.minutes
    p.style.forEach((z, i) => (mean[i] += z * p.minutes))
  }
  return { mean: mean.map((v) => (minutes ? v / minutes : 0)), minutes }
}
const distance = (a: number[], b: number[]) => Math.sqrt(a.reduce((s, v, i) => s + (v - b[i]) ** 2, 0) / a.length)

/** Reference tables that depend only on the dataset. */
export class Pool {
  readonly data: Dataset
  readonly club: Map<number, Club>
  readonly player: Map<number, Player>
  private regular = new Map<string, Player[]>()
  private groups = new Map<Group, Player[]>()
  private length = new Map<string, number>() // share of a full season's limits that applies in each league

  constructor(data: Dataset) {
    this.data = data
    this.club = new Map(data.clubs.map((c) => [c.id, c]))
    this.player = new Map(data.players.map((p) => [p.id, p]))
    const most = new Map<string, number>()
    for (const p of data.players) {
      const league = this.club.get(p.team)?.league ?? ''
      most.set(league, Math.max(most.get(league) ?? 0, p.minutes))
    }
    for (const [league, minutes] of most) this.length.set(league, Math.min(1, minutes / 1800))
    for (const p of data.players) {
      if (!this.played(p, 600)) continue
      const all = this.groups.get(p.group) ?? []
      all.push(p)
      this.groups.set(p.group, all)
      const key = `${this.club.get(p.team)?.league}|${p.group}`
      const list = this.regular.get(key) ?? []
      list.push(p)
      this.regular.set(key, list)
    }
  }
  /** A full-season minutes limit, lowered while less than about 20 matches of the league are loaded. */
  limit = (league: string, minutes: number) => Math.round((minutes * (this.length.get(league) ?? 1)) / 10) * 10
  played = (p: Player, minutes: number) => p.minutes >= this.limit(this.club.get(p.team)?.league ?? '', minutes)
  inGroup = (g: Group) => this.groups.get(g) ?? []
  /** Players with real minutes in this league and position; all leagues if the league is unknown. */
  regulars(league: string, g: Group) {
    const list = (this.regular.get(`${league}|${g}`) ?? []).filter((p) => this.played(p, 1200))
    return list.length >= 5 ? list : this.inGroup(g).filter((p) => this.played(p, 1200))
  }
  /** Share of a league's regulars in the position that this rating beats. */
  standing(rating: number, league: string, g: Group) {
    const list = this.regulars(league, g)
    return list.length ? list.filter((p) => p.rating < rating).length / list.length : 0.5
  }
  team(id: number, squad?: Player[]): Team {
    const c = this.club.get(id)!
    return { ...c, squad: squad ?? this.data.players.filter((p) => p.team === id) }
  }
}

/** How a team plays: average style of its outfield players, each measured against others in the same position. */
export const teamStyle = (team: Team, axes: number) =>
  weightedStyle(team.squad.filter((p) => p.group !== 'GK'), axes).mean

/** Style a newcomer is compared with: half the team's overall way of playing, half the current holders. */
function wantedStyle(team: Team, g: Group, axes: number) {
  const holders = weightedStyle(team.squad.filter((p) => p.group === g), axes)
  if (g === 'GK') return holders.mean
  const whole = teamStyle(team, axes)
  const trust = 0.5 * (holders.minutes / (holders.minutes + 1500))
  return whole.map((v, i) => v * (1 - trust) + holders.mean[i] * trust)
}

/** Turns a distance into "closer than x% of players in the position". */
function closeness(pool: Player[], target: number[]) {
  const all = pool.map((p) => distance(p.style, target)).sort((a, b) => a - b)
  return (p: Player) => {
    const d = distance(p.style, target)
    let low = 0
    let high = all.length
    while (low < high) {
      const mid = (low + high) >> 1
      if (all[mid] <= d) low = mid + 1
      else high = mid
    }
    return all.length ? 1 - low / all.length : 0.5
  }
}

// ---------------------------------------------------------------- needs

export interface Need {
  pos: Pos
  starters: Player[]
  backups: Player[]
  weakest: Player | null
  standing: number // of the weakest starter, among the league's regulars
  score: number // 0-1, higher is more urgent
  reasons: string[]
}
export const POS_NAME: Record<Pos, string> = {
  GK: 'goalkeeper', CB: 'centre-back', LB: 'left-back', RB: 'right-back', DM: 'defensive midfielder', CM: 'central midfielder',
  AM: 'attacking midfielder', LW: 'left winger', RW: 'right winger', ST: 'striker',
}
const pct = (v: number) => `${Math.round(v * 100)}%`

export function needs(pool: Pool, team: Team, formation: string): Need[] {
  const filled = lineup(team.squad, formation)
  const by = new Map<Pos, Filled[]>()
  for (const f of filled) by.set(f.slot.pos, [...(by.get(f.slot.pos) ?? []), f])
  return [...by.entries()]
    .map(([pos, slots]): Need => {
      const starters = slots.flatMap((s) => s.starter ?? [])
      const backups = slots[0].backups
      const reasons: string[] = []
      if (starters.length < slots.length) {
        return { pos, starters, backups, weakest: null, standing: 0, score: 1, reasons: [`No natural ${POS_NAME[pos]} in the squad`] }
      }
      const weakest = starters.reduce((a, b) => (b.rating < a.rating ? b : a))
      const rated = weakest.sd > 0
      const standing = rated ? pool.standing(weakest.rating, team.league, GROUP[pos]) : 0.5
      const cover = backups.filter((p) => pool.played(p, 600)).length
      const old = weakest.age !== null && weakest.age >= 31
      if (standing < 0.4) reasons.push(`${weakest.name} rates above only ${pct(standing)} of league regulars there`)
      if (!cover) reasons.push(`No backup with ${pool.limit(team.league, 600)}+ minutes`)
      if (old) reasons.push(`${weakest.name} is ${Math.floor(weakest.age!)}`)
      if (!plays(weakest, pos)) reasons.push(`${weakest.name} is not a natural ${POS_NAME[pos]}`)
      const score = 0.6 * (1 - standing) + 0.15 * (cover ? 0 : 1) + 0.15 * (old ? 1 : 0) + 0.1 * (plays(weakest, pos) ? 0 : 1)
      return { pos, starters, backups, weakest, standing, score, reasons }
    })
    .sort((a, b) => b.score - a.score)
}

// ---------------------------------------------------------------- recommendations

export interface Filters { maxAge?: number; minMinutes?: number; league?: string; realistic?: boolean }
export interface Pick {
  player: Player
  club: Club
  pos: Pos
  replaces: Player | null
  better: number // probability of being better than `replaces`
  gain: number // goals per 3,000 minutes
  teamFit: number
  leagueFit: number
  leagueStanding: number
  ageFit: number
  score: number // 0-100
}
export const WEIGHTS: Record<Plan, [number, number, number, number]> = {
  // better, team fit, league fit, age
  now: [0.5, 0.25, 0.2, 0.05],
  balanced: [0.4, 0.25, 0.2, 0.15],
  build: [0.3, 0.2, 0.15, 0.35],
}
/** Biggest step down in club strength (goals per match) a realistic signing makes; from real transfers. */
export const MAX_STEP_DOWN = 0.6

const youth = (age: number | null) => (age === null ? 0.5 : Math.max(0, Math.min(1, (33 - age) / 12)))

export function recommend(pool: Pool, team: Team, formation: string, pos: Pos, plan: Plan, filters: Filters = {}): Pick[] {
  const g = GROUP[pos]
  const axes = pool.data.axes.style.length
  const need = needs(pool, team, formation).find((n) => n.pos === pos)
  const current = team.squad.filter((p) => plays(p, pos)).sort((a, b) => b.minutes - a.minutes)[0] ?? null
  const replaces = need?.weakest ?? current
  const peers = pool.inGroup(g)
  const toTeam = closeness(peers, wantedStyle(team, g, axes))
  const toLeague = closeness(peers, weightedStyle(pool.regulars(team.league, g), axes).mean)
  const mine = new Set(team.squad.map((p) => p.id))
  const [wBetter, wTeam, wLeague, wAge] = WEIGHTS[plan]
  const picks: Pick[] = []
  for (const player of pool.data.players) {
    if (mine.has(player.id) || !player.sd || !plays(player, pos) || !pool.played(player, filters.minMinutes ?? 900)) continue
    if (filters.maxAge && (player.age === null || player.age >= filters.maxAge + 1)) continue
    const club = pool.club.get(player.team)!
    if (filters.league && club.league !== filters.league) continue
    if (filters.realistic !== false && club.strength - team.strength > MAX_STEP_DOWN) continue
    const leagueStanding = pool.standing(player.rating, team.league, g)
    const teamFit = toTeam(player)
    const leagueFit = 0.6 * leagueStanding + 0.4 * toLeague(player)
    const better = replaces ? chanceBetter(player, replaces) : 0.5 + leagueStanding / 2
    const ageFit = youth(player.age)
    picks.push({
      player, club, pos, replaces, better, teamFit, leagueFit, leagueStanding, ageFit,
      gain: replaces ? perSeason(player.rating - replaces.rating) : perSeason(player.rating),
      score: 100 * (wBetter * better + wTeam * teamFit + wLeague * leagueFit + wAge * ageFit),
    })
  }
  return picks.sort((a, b) => b.score - a.score)
}

/** No position chosen: the best signings for the team as a whole, most urgent positions first. */
export function recommendAnywhere(pool: Pool, team: Team, formation: string, plan: Plan, filters: Filters = {}): Pick[] {
  const seen = new Set<number>()
  return needs(pool, team, formation)
    .slice(0, 5)
    .flatMap((need) => recommend(pool, team, formation, need.pos, plan, filters).slice(0, 4)
      // Later options for the same position step back, so the list covers more than one gap.
      .map((pick, i) => ({ pick, rank: pick.score * (0.6 + 0.4 * need.score) * (1 - 0.1 * i) })))
    .sort((a, b) => b.rank - a.rank)
    .map(({ pick }) => pick)
    .filter((pick) => !seen.has(pick.player.id) && seen.add(pick.player.id))
}

export type Verdict = 'Clear upgrade' | 'Likely upgrade' | 'Similar level' | 'Not an upgrade'
export const verdict = (better: number): Verdict =>
  better >= 0.75 ? 'Clear upgrade' : better >= 0.6 ? 'Likely upgrade' : better >= 0.4 ? 'Similar level' : 'Not an upgrade'

const AXIS_WORDS: Record<string, [string, string]> = {
  passes: ['sees a lot of the ball', 'sees little of the ball'], long: ['plays long', 'keeps it short'],
  progressive: ['moves the ball forward', 'rarely plays forward passes'], key_passes: ['creates chances', 'creates little'],
  crosses: ['crosses often', 'rarely crosses'], dribbles: ['takes players on', 'rarely dribbles'], shots: ['shoots often', 'rarely shoots'],
  tackles: ['gets into many ground duels', 'avoids ground duels'], interceptions: ['intercepts a lot', 'intercepts little'],
  tackling: ['tackles a lot', 'tackles little'], duels: ['contests many duels', 'contests few duels'],
  aerials: ['contests many headers', 'contests few headers'],
}
export const axisWords = (axis: string, z: number) => AXIS_WORDS[axis]?.[z >= 0 ? 0 : 1] ?? axis

/** Plain-language opinion on a pick: improvement, team fit, league fit, and what to watch. */
export function explain(pool: Pool, team: Team, pick: Pick) {
  const { player: p, replaces } = pick
  const axes = pool.data.axes.style
  const wanted = wantedStyle(team, GROUP[pick.pos], axes.length)
  const shared = axes
    .map((axis, i) => ({ axis, both: p.style[i] * wanted[i], z: p.style[i], gap: Math.abs(p.style[i] - wanted[i]) }))
  const alike = shared.filter((s) => s.both > 0.08).sort((a, b) => b.both - a.both).slice(0, 2)
  const differ = shared.filter((s) => s.gap > 1).sort((a, b) => b.gap - a.gap)[0]
  const league = pool.data.leagues.find((l) => l.id === team.league)?.name ?? 'the league'
  const plural = `${POS_NAME[pick.pos]}s`
  const improve = replaces
    ? `${pick.better > 0.95 ? 'Over 95%' : pick.better < 0.05 ? 'Under 5%' : pct(pick.better)} likely to be better than ${replaces.name}, worth about ${pick.gain >= 0 ? '+' : '−'}${Math.abs(pick.gain).toFixed(1)} goals over a full season.`
    : `You have nobody there. ${p.name} rates above ${pct(pick.leagueStanding)} of ${league} ${plural}.`
  const fit = `Closer to how ${team.name} play than ${pct(pick.teamFit)} of ${plural}` +
    (alike.length ? `: like your side, ${p.name} ${alike.map((s) => axisWords(s.axis, s.z)).join(' and ')}.` : '.')
  const known = pick.club.league === team.league
  const inLeague = `${known ? `Already plays in ${league}. ` : ''}Rates above ${pct(pick.leagueStanding)} of its regular ${plural}.`
  const watch: string[] = []
  if (differ) watch.push(`Different from your side: ${axisWords(differ.axis, p.style[axes.indexOf(differ.axis)])}`)
  if (p.minutes < 1500) watch.push(`Only ${p.minutes.toLocaleString('en')} minutes, so the rating is less certain`)
  if (p.age !== null && p.age >= 30) watch.push(`Aged ${Math.floor(p.age)}`)
  if (!known && pool.data.leagues.length > 1) watch.push(`No minutes in ${league} this season`)
  return { improve, fit, league: inLeague, watch }
}

// ---------------------------------------------------------------- who to sell

export interface Sale {
  player: Player
  score: number // 0-100
  call: 'Sell' | 'Listen to offers' | 'Keep'
  replaceable: number // share of realistic targets who rate higher
  standing: number
  reasons: string[]
  replaceFirst: boolean
}

export function sales(pool: Pool, team: Team, formation: string): Sale[] {
  const filled = lineup(team.squad, formation)
  const starting = new Set(filled.flatMap((f) => f.starter?.id ?? []))
  const axes = pool.data.axes.style.length
  return team.squad
    .filter((p) => pool.played(p, 300))
    .map((player): Sale => {
      const g = player.group
      const realistic = pool.inGroup(g).filter((q) => q.team !== team.id && (pool.club.get(q.team)?.strength ?? 0) - team.strength <= MAX_STEP_DOWN)
      const replaceable = player.sd && realistic.length ? realistic.reduce((s, q) => s + chanceBetter(q, player), 0) / realistic.length : 0.5
      const standing = player.sd ? pool.standing(player.rating, team.league, g) : 0.5
      const rivals = team.squad.filter((q) => q.id !== player.id && pool.played(q, 600) && plays(q, player.position))
      const ahead = rivals.filter((q) => q.rating > player.rating)
      const starter = starting.has(player.id)
      const ageing = player.age === null ? 0 : Math.max(0, Math.min(1, (player.age - 27) / 6))
      const fit = closeness(pool.inGroup(g), wantedStyle(team, g, axes))(player)
      const surplus = starter ? 0 : Math.min(1, ahead.length / 2)
      const score = 100 * (0.45 * replaceable + 0.2 * surplus + 0.2 * ageing + 0.15 * (1 - fit))
      const reasons: string[] = []
      if (replaceable >= 0.6) reasons.push(`${pct(replaceable)} of realistic targets rate higher`)
      if (!starter && ahead.length) reasons.push(`Behind ${ahead.slice(0, 2).map((q) => q.name).join(' and ')}`)
      if (player.age !== null && player.age >= 29.5) {
        reasons.push(standing >= 0.6 ? `Aged ${Math.floor(player.age)} and still rated: the value is likely to fall from here` : `Aged ${Math.floor(player.age)}`)
      }
      if (fit < 0.25) reasons.push(`Plays differently from the rest of the side`)
      if (!reasons.length) reasons.push(standing >= 0.6 ? `Rates above ${pct(standing)} of league regulars` : 'Useful squad player')
      return {
        player, score, replaceable, standing, reasons,
        call: score >= 58 ? 'Sell' : score >= 46 ? 'Listen to offers' : 'Keep',
        replaceFirst: starter && rivals.length === 0,
      }
    })
    .sort((a, b) => b.score - a.score)
}
