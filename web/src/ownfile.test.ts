import { describe, expect, it } from 'vitest'
import type { Dataset, Group } from './engine.ts'
import { fromCsv, parseCsv, toNumber } from './ownfile.ts'

const groups: Group[] = ['GK', 'CB', 'FB', 'DM', 'CM', 'AM', 'W', 'ST']
const each = <T,>(v: T) => Object.fromEntries(groups.map((g) => [g, v])) as Record<Group, T>
const base = {
  axes: { style: [], stats: [], parts: [] }, slope: each(0), average: each(0), sources: [],
  basic: { stats: ['goals', 'shots'], k: 700, weights: each([0.1, 0.05]), sd: each(0.1) },
} as unknown as Dataset

describe('reading CSV', () => {
  it('handles quotes, semicolons, tabs, BOM and Windows line ends', () => {
    expect(parseCsv('\uFEFFname;team\r\n"Silva; Jr";"A ""B"""\r\n\r\n')).toEqual([['name', 'team'], ['Silva; Jr', 'A "B"']])
    expect(parseCsv('a\tb\n1\t2')).toEqual([['a', 'b'], ['1', '2']])
  })
  it('understands numbers from both sides of the Atlantic', () => {
    expect([toNumber('1,234'), toNumber('1.234,5'), toNumber('1,234.5'), toNumber('0,45'), toNumber("2'310"), toNumber('77%')]).toEqual([1234, 1234.5, 1234.5, 0.45, 2310, 77])
    expect([toNumber(''), toNumber('n/a'), toNumber('-3'), toNumber(undefined)]).toEqual([null, null, null, null])
  })
})

describe('own data', () => {
  const rows = Array.from({ length: 10 }, (_, i) => `Player ${i},Team ${i % 2},ST,${20 + i},2000,${i},${i * 5}`)
  const file = ['Jogador,Clube,Posição,Idade,Minutos,Gols,Finalizações', ...rows, 'Keeper,Team 0,Goleiro,30,2700,0,0', 'Nobody,Team 1,Coach,50,10,0,0'].join('\n')

  it('accepts Portuguese headers and rates players against each other', () => {
    const { data, warnings } = fromCsv(file, base, 'x.csv')
    expect(data.own).toBe(true)
    expect(data.clubs.map((c) => c.name)).toEqual(['Team 0', 'Team 1'])
    const ratings = data.players.filter((p) => p.position === 'ST').map((p) => p.rating)
    expect([...ratings].sort((a, b) => a - b)).toEqual(ratings)
    expect(ratings[9]).toBeGreaterThan(0)
    expect(warnings.join()).toContain('Coach')
  })
  it('leaves goalkeepers unrated', () => {
    const keeper = fromCsv(file, base, 'x.csv').data.players.find((p) => p.position === 'GK')!
    expect([keeper.rating, keeper.sd]).toEqual([0, 0])
  })
  it('says what is missing', () => {
    expect(() => fromCsv('name,team\nA,B', base, 'x')).toThrow('Missing columns: position, minutes')
    expect(() => fromCsv('name,team,position,minutes', base, 'x')).toThrow('no player rows')
  })
  it('keeps teams with the same name in different leagues apart', () => {
    const { data } = fromCsv('name,team,league,position,minutes\nA,United,X,ST,900\nB,United,Y,ST,900', base, 'x')
    expect(data.clubs.length).toBe(2)
  })
})
