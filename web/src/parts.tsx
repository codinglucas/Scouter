import { useId, useState } from 'react'
import { phi, type Filled, type Player } from './engine.ts'

const AXIS: Record<string, string> = {
  passes: 'On the ball', long: 'Long passes', progressive: 'Forward passes', key_passes: 'Chances made', crosses: 'Crosses',
  dribbles: 'Dribbles', shots: 'Shots', tackles: 'Ground duels', interceptions: 'Interceptions', aerials: 'Headers', tackling: 'Tackles', duels: 'Duels',
}
const SIZE = 400
const C = SIZE / 2
const R = 128
/** z-scores to radius: the dashed ring is average for the position. */
const radius = (z: number) => R * Math.max(0.1, Math.min(1.12, phi(z * 0.9)))

function outline(values: number[]) {
  const p = values.map((z, i) => {
    const a = (i / values.length) * 2 * Math.PI - Math.PI / 2
    return [C + radius(z) * Math.cos(a), C + radius(z) * Math.sin(a)]
  })
  const at = (i: number) => p[(i + p.length) % p.length]
  const curves = p.map((_, i) => {
    const [a, b, c, d] = [at(i - 1), at(i), at(i + 1), at(i + 2)]
    const n = (v: number) => v.toFixed(1)
    return `C${n(b[0] + (c[0] - a[0]) / 6)},${n(b[1] + (c[1] - a[1]) / 6)} ${n(c[0] - (d[0] - b[0]) / 6)},${n(c[1] - (d[1] - b[1]) / 6)} ${n(c[0])},${n(c[1])}`
  })
  return `M${p[0].map((v) => v.toFixed(1)).join(',')}${curves.join('')}Z`
}

/** A side's playing style as a shape. This is the page's crest: it is drawn from data, not a trademark. */
export function Fingerprint({ axes, team, player, label }: { axes: string[]; team: number[]; player?: number[]; label: string }) {
  const id = useId()
  const [hover, setHover] = useState<number | null>(null)
  if (axes.length < 3) return null
  const say = (z: number) => `more than ${Math.round(phi(z) * 100)}%`
  return (
    <figure className="fingerprint">
      <svg viewBox={`0 0 ${SIZE} ${SIZE}`} role="img" aria-label={label}>
        <defs>
          <radialGradient id={id}>
            <stop offset="0" stopColor="var(--accent)" stopOpacity="0.1" />
            <stop offset="1" stopColor="var(--accent)" stopOpacity="0.62" />
          </radialGradient>
        </defs>
        {[0.25, 0.75, 1].map((r) => <circle key={r} cx={C} cy={C} r={R * r} className="ring" />)}
        <circle cx={C} cy={C} r={R * 0.5} className="ring average" />
        <path d={outline(team)} fill={`url(#${id})`} className="shape" />
        {player && <path d={outline(player)} className="shape player" />}
        {axes.map((axis, i) => {
          const a = (i / axes.length) * 2 * Math.PI - Math.PI / 2
          const x = C + 156 * Math.cos(a)
          const y = C + 156 * Math.sin(a)
          const end = Math.cos(a) > 0.25 ? 'start' : Math.cos(a) < -0.25 ? 'end' : 'middle'
          const shift = end === 'middle' ? 0 : end === 'start' ? -14 : 14
          return (
            <g key={axis} onPointerEnter={() => setHover(i)} onPointerLeave={() => setHover(null)}>
              <circle cx={x} cy={y} r="30" fill="transparent" />
              <text x={x + shift} y={y + 4} textAnchor={end} className={hover === i ? 'axis on' : 'axis'}>{AXIS[axis] ?? axis}</text>
            </g>
          )
        })}
      </svg>
      <figcaption>
        {hover === null
          ? player ? <><i className="key fill" />Your side <i className="key line" />Player</> : <>The dashed ring is average</>
          : <>{AXIS[axes[hover]] ?? axes[hover]}: {player ? `player ${say(player[hover])} of the position, side ${say(team[hover])}` : `${say(team[hover])} of sides`}</>}
      </figcaption>
    </figure>
  )
}

export function Meter({ label, value, note }: { label: string; value: number; note?: string }) {
  const v = Math.round(value * 100)
  return (
    <div className="meter" title={note}>
      <span>{label}</span>
      <span className="track" role="img" aria-label={`${label}: ${v} out of 100`}><i style={{ width: `${v}%` }} /></span>
      <b>{v}</b>
    </div>
  )
}

export function Pitch({ filled, selected, onSelect, urgent }: {
  filled: Filled[]
  selected?: string | null
  onSelect?: (pos: Filled['slot']['pos']) => void
  urgent?: Set<string>
}) {
  return (
    <div className="pitch">
      <svg viewBox="0 0 100 124" preserveAspectRatio="none" aria-hidden="true">
        <path d="M2 2H98V122H2ZM2 62H98M24 2V20H76V2M24 122V104H76V122M38 2V8H62V2M38 122V116H62V122" />
        <ellipse cx="50" cy="62" rx="13" ry="13" />
      </svg>
      {filled.map(({ slot, starter }) => (
        <button
          key={slot.key} type="button" style={{ left: `${slot.x}%`, top: `${slot.y}%` }}
          className={`spot${urgent?.has(slot.pos) ? ' urgent' : ''}${selected === slot.pos ? ' on' : ''}`}
          onClick={() => onSelect?.(slot.pos)} disabled={!onSelect}
          aria-label={`${slot.pos}: ${starter?.name ?? 'nobody'}${urgent?.has(slot.pos) ? ', needs strengthening' : ''}. Find signings.`}
        >
          <span className="disc">{slot.pos}</span>
          <span className="who">{starter ? surname(starter) : 'Nobody'}</span>
        </button>
      ))}
    </div>
  )
}

export const surname = (p: Player) => (/^\S\. /.test(p.name) ? p.name.slice(3) : p.name)

export function Segmented<T extends string>({ label, options, value, onChange }: {
  label: string
  options: [T, string][]
  value: T
  onChange: (v: T) => void
}) {
  return (
    <div className="segmented" role="radiogroup" aria-label={label}>
      {options.map(([v, text]) => (
        <button key={v} type="button" role="radio" aria-checked={v === value} onClick={() => onChange(v)}>{text}</button>
      ))}
    </div>
  )
}
