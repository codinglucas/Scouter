const rgb = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16))
const luminance = (c: number[]) => {
  const [r, g, b] = c.map((v) => (v / 255 <= 0.03928 ? v / 255 / 12.92 : ((v / 255 + 0.055) / 1.055) ** 2.4))
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}
const NIGHT = luminance(rgb('#0c0e11'))
const contrast = (c: number[]) => (luminance(c) + 0.05) / (NIGHT + 0.05)
export const FLOODLIGHT = '#f2e6c9'

/** A club colour that reads on the dark page: the most vivid one, lifted until it has 4.5:1 contrast. */
export function accent(colours: string[]): string {
  const vivid = colours
    .filter((h) => /^#[0-9a-f]{6}$/i.test(h))
    .map((h) => ({ c: rgb(h), chroma: Math.max(...rgb(h)) - Math.min(...rgb(h)) }))
    .sort((a, b) => b.chroma - a.chroma)[0]
  if (!vivid || vivid.chroma < 40) return FLOODLIGHT
  let c = vivid.c
  while (contrast(c) < 4.5) c = c.map((v) => v + (255 - v) * 0.08 + 0.5)
  return `#${c.map((v) => Math.min(255, Math.round(v)).toString(16).padStart(2, '0')).join('')}`
}
