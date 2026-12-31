// "Use your own data": turns a CSV into the same Dataset the built-in open data uses.
// Everything happens in the browser; the file is never sent anywhere.
import { GROUP, type Dataset, type Group, type Player, type Pos } from './engine.ts'

const COLUMNS: Record<string, string[]> = {
  name: ['name', 'player', 'player_name', 'jogador', 'nome'],
  team: ['team', 'club', 'squad', 'equipe', 'clube', 'time'],
  league: ['league', 'competition', 'comp', 'liga', 'campeonato'],
  position: ['position', 'pos', 'posicao'],
  age: ['age', 'idade'],
  minutes: ['minutes', 'mins', 'min', 'minutes_played', 'minutos'],
  goals: ['goals', 'gls', 'gols'],
  assists: ['assists', 'ast', 'assistencias'],
  shots: ['shots', 'sh', 'total_shots', 'finalizacoes', 'chutes'],
  key_passes: ['key_passes', 'kp', 'chances_created', 'passes_decisivos', 'passes_chave'],
  passes: ['passes', 'total_passes', 'passes_attempted'],
  dribbles: ['dribbles', 'take_ons', 'dribble_attempts', 'dribles'],
  tackles: ['tackles', 'tkl', 'desarmes'],
  interceptions: ['interceptions', 'int', 'interceptacoes'],
  crosses: ['crosses', 'cruzamentos'],
  aerials: ['aerials', 'aerial_duels', 'duelos_aereos'],
}
const NEEDED = ['name', 'team', 'position', 'minutes']
const POSITION: Record<string, Pos> = {
  gk: 'GK', goalkeeper: 'GK', keeper: 'GK', goleiro: 'GK',
  cb: 'CB', dc: 'CB', rcb: 'CB', lcb: 'CB', centreback: 'CB', centerback: 'CB', zagueiro: 'CB',
  lb: 'LB', dl: 'LB', lwb: 'LB', leftback: 'LB', lateralesquerdo: 'LB',
  rb: 'RB', dr: 'RB', rwb: 'RB', rightback: 'RB', lateraldireito: 'RB',
  dm: 'DM', cdm: 'DM', dmc: 'DM', defensivemidfielder: 'DM', defensivemidfield: 'DM', volante: 'DM',
  cm: 'CM', mc: 'CM', centralmidfielder: 'CM', centralmidfield: 'CM', meiocampo: 'CM', meia: 'CM',
  am: 'AM', cam: 'AM', amc: 'AM', attackingmidfielder: 'AM', attackingmidfield: 'AM', meiaatacante: 'AM',
  lw: 'LW', lm: 'LW', aml: 'LW', ml: 'LW', leftwinger: 'LW', leftwing: 'LW', pontaesquerda: 'LW',
  rw: 'RW', rm: 'RW', amr: 'RW', mr: 'RW', rightwinger: 'RW', rightwing: 'RW', pontadireita: 'RW',
  st: 'ST', cf: 'ST', fw: 'ST', striker: 'ST', centreforward: 'ST', centerforward: 'ST', forward: 'ST', atacante: 'ST', centroavante: 'ST',
}
const STYLE = ['passes', 'key_passes', 'crosses', 'dribbles', 'shots', 'tackles', 'interceptions', 'aerials']
export const TEMPLATE_COLUMNS = ['name', 'team', 'league', 'position', 'age', 'minutes', 'goals', 'assists', 'shots',
  'key_passes', 'passes', 'dribbles', 'tackles', 'interceptions', 'crosses', 'aerials']

const plain = (s: string) => s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().trim()
const key = (s: string) => plain(s).replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '')

export function parseCsv(text: string): string[][] {
  const clean = text.replace(/^\uFEFF/, '')
  const head = clean.split(/\r?\n/, 1)[0]
  const mark = [',', ';', '\t'].reduce((a, b) => (head.split(b).length > head.split(a).length ? b : a))
  const rows: string[][] = []
  let row: string[] = []
  let cell = ''
  let quoted = false
  for (let i = 0; i < clean.length; i++) {
    const c = clean[i]
    if (quoted) {
      if (c === '"' && clean[i + 1] === '"') { cell += '"'; i++ }
      else if (c === '"') quoted = false
      else cell += c
    } else if (c === '"') quoted = true
    else if (c === mark) { row.push(cell); cell = '' }
    else if (c === '\n') { rows.push([...row, cell.replace(/\r$/, '')]); row = []; cell = '' }
    else cell += c
  }
  if (cell || row.length) rows.push([...row, cell])
  return rows.filter((r) => r.some((c) => c.trim()))
}

/** "1.234,5", "1,234.5", "1,234" and "0,45" all mean what a person would expect. */
export function toNumber(raw: string | undefined): number | null {
  let s = (raw ?? '').trim().replace(/[\s%']/g, '')
  if (!s) return null
  const comma = s.lastIndexOf(',')
  const dot = s.lastIndexOf('.')
  if (comma >= 0 && dot >= 0) s = comma > dot ? s.replace(/\./g, '').replace(',', '.') : s.replace(/,/g, '')
  else if (comma >= 0) s = /^\d{1,3}(,\d{3})+$/.test(s) ? s.replace(/,/g, '') : s.replace(',', '.')
  const n = Number(s)
  return Number.isFinite(n) && n >= 0 ? n : null
}

export interface Loaded { data: Dataset; warnings: string[] }

export function fromCsv(text: string, base: Dataset, fileName: string): Loaded {
  const [head, ...body] = parseCsv(text)
  if (!head || !body.length) throw new Error('The file has no player rows.')
  const at: Record<string, number> = {}
  const keys = head.map(key)
  for (const [column, names] of Object.entries(COLUMNS)) {
    const i = keys.findIndex((k) => names.includes(k))
    if (i >= 0) at[column] = i
  }
  const missing = NEEDED.filter((c) => at[c] === undefined)
  if (missing.length) throw new Error(`Missing column${missing.length > 1 ? 's' : ''}: ${missing.join(', ')}. The template shows the names to use.`)

  const stats = base.basic.stats
  const absent = stats.filter((s) => at[s] === undefined)
  const warnings: string[] = []
  if (absent.length) warnings.push(`No column for ${absent.join(', ')}. Ratings are less reliable without ${absent.length > 1 ? 'them' : 'it'}.`)

  const teams = new Map<string, number>()
  const leagues = new Map<string, string>()
  const leagueOf = new Map<number, string>()
  const players: Player[] = []
  const totals: Record<string, number>[] = []
  const badPosition = new Set<string>()
  let skipped = 0
  body.forEach((cells, index) => {
    const get = (c: string) => (at[c] === undefined ? undefined : cells[at[c]]?.trim())
    const name = get('name')
    const teamName = get('team')
    const minutes = toNumber(get('minutes'))
    const written = (get('position') ?? '').split(/[,/;|]/)[0]
    const position = POSITION[plain(written).replace(/[^a-z]/g, '')]
    if (!position && written) badPosition.add(written)
    if (!name || !teamName || !minutes || !position) { skipped++; return }
    const league = get('league') || 'League'
    if (!leagues.has(league)) leagues.set(league, league)
    const teamKey = `${league}|${teamName}`
    if (!teams.has(teamKey)) teams.set(teamKey, teams.size + 1)
    const team = teams.get(teamKey)!
    leagueOf.set(team, league)
    const row = Object.fromEntries([...new Set([...stats, ...STYLE])].map((s) => [s, toNumber(get(s)) ?? 0]))
    totals.push(row)
    players.push({
      id: index + 1, name, full: name, age: toNumber(get('age')), foot: null, height: null, from: null, team, minutes,
      starts: 0, position, group: GROUP[position], at: { [position]: 1 }, rating: 0, sd: 0, parts: [], style: [], stats: [],
      goals: row.goals, assists: row.assists,
    })
  })
  if (!players.length) throw new Error('No row had a name, team, minutes and a position Scouter knows (GK, CB, LB, RB, DM, CM, AM, LW, RW, ST).')
  if (badPosition.size) warnings.push(`Positions not understood: ${[...badPosition].slice(0, 5).join(', ')}. Use GK, CB, LB, RB, DM, CM, AM, LW, RW or ST.`)
  if (skipped) warnings.push(`${skipped} row${skipped > 1 ? 's' : ''} skipped (missing name, team, minutes or position).`)

  // Same recipe as the pipeline: per-90 rates, z-scores inside league and position, damped for few minutes.
  // It works for any provider because only the comparison between players in the file matters.
  const style = STYLE.filter((s) => at[s] !== undefined)
  const per90 = (i: number, s: string) => (totals[i][s] / players[i].minutes) * 90
  const zscore = (members: number[], s: string) => {
    const sum = members.reduce((t, i) => t + players[i].minutes, 0)
    const mean = members.reduce((t, i) => t + per90(i, s) * players[i].minutes, 0) / sum
    const sd = Math.sqrt(members.reduce((t, i) => t + (per90(i, s) - mean) ** 2 * players[i].minutes, 0) / sum)
    return (i: number) => (sd > 1e-9 ? ((per90(i, s) - mean) / sd) * (players[i].minutes / (players[i].minutes + base.basic.k)) : 0)
  }
  const buckets = new Map<string, number[]>()
  players.forEach((p, i) => {
    const k = `${leagueOf.get(p.team)}|${p.group}`
    buckets.set(k, [...(buckets.get(k) ?? []), i])
  })
  const thin = new Set<Group>()
  for (const members of buckets.values()) {
    const g = players[members[0]].group
    if (members.length < 8) thin.add(g)
    const rate = stats.map((s) => (at[s] === undefined ? () => 0 : zscore(members, s)))
    const styles = style.map((s) => zscore(members, s))
    for (const i of members) {
      const p = players[i]
      // Eight outfield stats say nothing about keepers (correlation about 0 in our test), so they stay unrated.
      p.rating = g === 'GK' ? 0 : rate.reduce((t, z, k) => t + z(i) * base.basic.weights[g][k], 0)
      p.sd = g === 'GK' ? 0 : base.basic.sd[g]
      p.style = styles.map((z) => z(i))
      p.stats = style.map((s) => per90(i, s))
    }
  }
  if (thin.size) warnings.push(`Fewer than 8 players to compare with at ${[...thin].join(', ')}. Load the whole league for ratings you can trust.`)
  if (players.some((p) => p.group === 'GK')) warnings.push('Goalkeepers are listed but not rated: these stats do not describe goalkeeping.')
  if (at.age === undefined) warnings.push('No age column, so age plays no part in the advice.')

  return {
    warnings,
    data: {
      ...base, own: true, live: false, season: fileName, axes: { style, stats: style, parts: [] }, players,
      leagues: [...leagues.keys()].map((id) => ({ id, name: id, strength: 0 })),
      clubs: [...teams.entries()].map(([k, id]) => ({ id, name: k.slice(k.indexOf('|') + 1), city: '', league: leagueOf.get(id)!, strength: 0, colours: [] })),
      sources: [],
    },
  }
}
