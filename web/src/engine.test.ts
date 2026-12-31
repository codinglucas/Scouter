import { describe, expect, it } from 'vitest'
import {
  GROUP, MAX_STEP_DOWN, Pool, bestFormation, chanceBetter, explain, lineup, needs, phi, recommend, recommendAnywhere, sales,
  type Dataset, type Group, type Player, type Pos,
} from './engine.ts'

const groups: Group[] = ['GK', 'CB', 'FB', 'DM', 'CM', 'AM', 'W', 'ST']
const fill = <T,>(v: T) => Object.fromEntries(groups.map((g) => [g, v])) as Record<Group, T>
const XI: Pos[] = ['GK', 'LB', 'CB', 'CB', 'RB', 'DM', 'CM', 'CM', 'LW', 'RW', 'ST']
let next = 1
const player = (team: number, position: Pos, over: Partial<Player> = {}): Player => ({
  id: next++, name: `P${next}`, full: `P${next}`, age: 25, foot: null, height: null, from: null, team, minutes: 2500, starts: 28,
  position, group: GROUP[position], at: { [position]: 1 }, rating: 0, sd: 0.05, parts: [], style: [0, 0, 0], stats: [], goals: 0, assists: 0, ...over,
})
function world(extra: Player[] = []) {
  const players = [1, 2, 3, 4, 5, 6].flatMap((t) => XI.map((p, i) => player(t, p, { rating: (t - 3) * 0.02 + i * 0.001 })))
  const data = {
    season: 'test', own: false, axes: { style: ['passes', 'shots', 'crosses'], stats: [], parts: [] }, leagues: [{ id: 'A', name: 'A', strength: 0 }],
    clubs: [1, 2, 3, 4, 5, 6].map((id) => ({ id, name: `Club ${id}`, city: '', league: 'A', strength: id === 6 ? 2 : 0, colours: [] })),
    slope: fill(0), average: fill(0), basic: { stats: [], k: 1, weights: fill([]), sd: fill(0.1) }, sources: [], players: [...players, ...extra],
  } as Dataset
  return new Pool(data)
}

describe('probabilities', () => {
  it('is the normal distribution', () => {
    expect(phi(0)).toBeCloseTo(0.5, 5)
    expect(phi(1.96)).toBeCloseTo(0.975, 3)
    expect(phi(-1)).toBeCloseTo(0.1587, 3)
  })
  it('is symmetric and less sure when ratings are less certain', () => {
    const a = player(1, 'ST', { rating: 0.2 })
    const b = player(1, 'ST', { rating: 0.1 })
    expect(chanceBetter(a, b) + chanceBetter(b, a)).toBeCloseTo(1, 5)
    expect(chanceBetter({ ...a, sd: 0.3 }, b)).toBeLessThan(chanceBetter(a, b))
  })
})

describe('lineup', () => {
  it('uses every player once and finds the natural shape', () => {
    const squad = world().team(1).squad
    expect(bestFormation(squad)).toBe('4-3-3')
    const ids = lineup(squad, '4-3-3').map((f) => f.starter?.id)
    expect(new Set(ids).size).toBe(11)
  })
  it('leaves a slot open instead of using a goalkeeper outfield', () => {
    const pool = world()
    const squad = pool.team(1).squad.filter((p) => p.position !== 'ST').map((p) => (p.group === 'W' ? { ...p, at: { [p.position]: 1 } } : p))
    const st = lineup(squad.filter((p) => p.group !== 'W'), '4-3-3').find((f) => f.slot.pos === 'ST')
    expect(st?.starter).toBeNull()
  })
})

describe('recommendations', () => {
  const star = player(2, 'ST', { rating: 0.5, age: 21, style: [0, 0, 0] })
  const old = player(2, 'ST', { rating: 0.5, age: 34, style: [3, -3, 3] })
  const elite = player(6, 'ST', { rating: 0.9 })
  const pool = world([star, old, elite])
  const team = pool.team(1)

  it('puts the better, younger, better-fitting player first and never your own', () => {
    const picks = recommend(pool, team, '4-3-3', 'ST', 'balanced')
    expect(picks[0].player.id).toBe(star.id)
    expect(picks.every((p) => p.player.team !== 1)).toBe(true)
    expect(picks[0].better).toBeGreaterThan(0.95)
  })
  it('hides players at far stronger clubs unless asked', () => {
    expect(2).toBeGreaterThan(MAX_STEP_DOWN)
    expect(recommend(pool, team, '4-3-3', 'ST', 'now').some((p) => p.player.id === elite.id)).toBe(false)
    expect(recommend(pool, team, '4-3-3', 'ST', 'now', { realistic: false }).some((p) => p.player.id === elite.id)).toBe(true)
  })
  it('respects the age limit, counting the whole birthday year', () => {
    const young = recommend(pool, team, '4-3-3', 'ST', 'build', { maxAge: 21 })
    expect(young.map((p) => p.player.id)).toEqual([star.id])
  })
  it('gives an opinion on improvement, team and league', () => {
    const why = explain(pool, team, recommend(pool, team, '4-3-3', 'ST', 'balanced')[0])
    expect(why.improve).toMatch(/Over 95% likely to be better than/)
    expect(why.fit).toContain('Club 1')
    expect(why.league).toContain('Already plays in A')
  })
  it('works without a position and lists nobody twice', () => {
    const ids = recommendAnywhere(pool, team, '4-3-3', 'balanced').map((p) => p.player.id)
    expect(ids.length).toBeGreaterThan(5)
    expect(new Set(ids).size).toBe(ids.length)
  })
})

describe('needs and sales', () => {
  it('ranks an empty position as the most urgent need', () => {
    const pool = world()
    const squad = pool.team(3).squad.filter((p) => p.position !== 'GK')
    const [first] = needs(pool, { ...pool.team(3), squad }, '4-3-3')
    expect(first.pos).toBe('GK')
    expect(first.reasons[0]).toBe('No natural goalkeeper in the squad')
  })
  it('would sell the ageing, weaker backup before the starter', () => {
    const backup = player(5, 'ST', { rating: -0.4, age: 35, minutes: 700 })
    const pool = world([backup])
    const list = sales(pool, pool.team(5), '4-3-3')
    expect(list[0].player.id).toBe(backup.id)
    expect(list[0].call).toBe('Sell')
  })
  it('does not judge players without a rating', () => {
    const pool = world()
    const team = pool.team(1)
    const squad = team.squad.map((p) => (p.position === 'GK' ? { ...p, sd: 0 } : p))
    const gk = needs(pool, { ...team, squad }, '4-3-3').find((n) => n.pos === 'GK')!
    expect(gk.reasons.join()).not.toContain('rates above')
  })
})

describe('a season that has only just started', () => {
  const short = (minutes: number) => {
    const pool = world()
    return new Pool({ ...pool.data, players: pool.data.players.map((p, i) => ({ ...p, minutes: i % 11 === 10 && p.team === 2 ? 90 : minutes })) })
  }
  it('still suggests players after four matches', () => {
    const pool = short(360)
    const picks = recommend(pool, pool.team(1), '4-3-3', 'CB', 'balanced')
    expect(picks.length).toBeGreaterThan(0)
    expect(needs(pool, pool.team(1), '4-3-3').flatMap((n) => n.reasons).join()).toContain('No backup with 120+ minutes')
  })
  it('still leaves out players who hardly played', () => {
    const pool = short(360)
    expect(recommend(pool, pool.team(1), '4-3-3', 'ST', 'balanced').some((p) => p.player.team === 2)).toBe(false)
  })
  it('keeps the full limits over a normal season', () => {
    expect(short(2500).limit('A', 900)).toBe(900)
  })
})
