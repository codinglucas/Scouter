import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { Pool, type Dataset, type Player, type Team } from './engine.ts'
import { fromCsv } from './ownfile.ts'

/** Changes the user made to a squad, kept in this browser only. */
interface Edit { add: number[]; drop: number[] }
interface Made { id: number; name: string; league: string }
interface Saved { edits: Record<string, Edit>; made: Made[] }

interface Store {
  pool: Pool
  live: Dataset | null
  warnings: string[]
  made: Made[]
  team: (id: number) => Team | null
  edited: (id: number) => boolean
  add: (team: number, player: Player) => void
  drop: (team: number, player: Player) => void
  reset: (team: number) => void
  create: (name: string, league: string) => number
  loadFile: (text: string, name: string) => string[]
  closeFile: () => void
  show: (which: 'live' | 'archive') => void
}

const Context = createContext<Store | null>(null)
export const useStore = () => useContext(Context)!

const read = <T,>(key: string, fallback: T): T => {
  try {
    return (JSON.parse(localStorage.getItem(key) ?? 'null') as T) ?? fallback
  } catch {
    return fallback
  }
}
const write = (key: string, value: unknown) => {
  try {
    localStorage.setItem(key, JSON.stringify(value))
  } catch {
    // Storage is full or blocked: the page still works, it just will not remember.
  }
}
const EMPTY: Saved = { edits: {}, made: [] }
const load = (name: string): Promise<Dataset> =>
  fetch(`${import.meta.env.BASE_URL}data/${name}.json`)
    .then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
    .then((d: Dataset) => ({ ...d, own: false }))

export function StoreProvider({ children }: { children: ReactNode }) {
  const [live, setLive] = useState<Dataset | null>(null)
  const [open, setOpen] = useState<Dataset | null>(null)
  const [failed, setFailed] = useState(false)
  const [own, setOwn] = useState<{ data: Dataset; warnings: string[] } | null>(null)
  const [saved, setSaved] = useState<Saved>(EMPTY)
  const slot = own ? `scouter:squads:${own.data.season}` : open?.live ? 'scouter:squads:live' : 'scouter:squads'

  useEffect(() => {
    // Current players when the site has them, otherwise the open 2017/18 season.
    load('live')
      .then((data) => { setLive(data); return data })
      .catch(() => load('scouter'))
      .then((data) => {
        setOpen(data)
        const file = read<{ name: string; text: string } | null>('scouter:file', null)
        if (file) {
          try {
            setOwn(fromCsv(file.text, data, file.name))
          } catch {
            localStorage.removeItem('scouter:file')
          }
        }
      })
      .catch(() => setFailed(true))
  }, [])
  useEffect(() => setSaved(read(slot, EMPTY)), [slot])

  const save = useCallback((change: (s: Saved) => Saved) => {
    setSaved((s) => {
      const next = change(s)
      write(slot, next)
      return next
    })
  }, [slot])

  const pool = useMemo(() => (open ? new Pool(own?.data ?? open) : null), [open, own])

  const value = useMemo<Store | null>(() => {
    if (!pool || !open) return null
    const edit = (id: number, change: (e: Edit) => Edit) =>
      save((s) => ({ ...s, edits: { ...s.edits, [id]: change(s.edits[id] ?? { add: [], drop: [] }) } }))
    return {
      pool, live, warnings: own?.warnings ?? [], made: saved.made,
      team: (id) => {
        const e = saved.edits[id] ?? { add: [], drop: [] }
        const extra = e.add.flatMap((p) => pool.player.get(p) ?? [])
        const mine = saved.made.find((m) => m.id === id)
        if (mine) {
          const rivals = pool.data.clubs.filter((c) => c.league === mine.league)
          const strength = rivals.reduce((s, c) => s + c.strength, 0) / Math.max(1, rivals.length)
          return { id, name: mine.name, league: mine.league, strength, colours: [], squad: extra }
        }
        const club = pool.club.get(id)
        if (!club) return null
        const own = pool.data.players.filter((p) => p.team === id && !e.drop.includes(p.id))
        return { ...club, squad: [...own, ...extra] }
      },
      edited: (id) => !!(saved.edits[id]?.add.length || saved.edits[id]?.drop.length),
      add: (id, p) => edit(id, (e) => p.team === id
        ? { ...e, drop: e.drop.filter((x) => x !== p.id) }
        : { ...e, add: [...e.add.filter((x) => x !== p.id), p.id] }),
      drop: (id, p) => edit(id, (e) => p.team === id
        ? { ...e, drop: [...e.drop.filter((x) => x !== p.id), p.id] }
        : { ...e, add: e.add.filter((x) => x !== p.id) }),
      reset: (id) => edit(id, () => ({ add: [], drop: [] })),
      create: (name, league) => {
        const id = -Date.now()
        save((s) => ({ ...s, made: [...s.made, { id, name, league }] }))
        return id
      },
      loadFile: (text, name) => {
        const loaded = fromCsv(text, open, name)
        setOwn(loaded)
        write('scouter:file', { name, text })
        return loaded.warnings
      },
      closeFile: () => {
        setOwn(null)
        localStorage.removeItem('scouter:file')
      },
      show: (which) => {
        if (which === 'live' && live) setOpen(live)
        else if (which === 'archive') void load('scouter').then(setOpen).catch(() => setFailed(true))
      },
    }
  }, [pool, open, live, own, saved, save])

  if (failed) return <p className="loading">The data did not load. Check your connection and reload the page.</p>
  if (!value) return <p className="loading" role="status">Loading players…</p>
  return <Context.Provider value={value}>{children}</Context.Provider>
}
