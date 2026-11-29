import type { VoiceStatus } from '../types'

/** Each Raster cell is three u32 words: code point, foreground, background. */
export type Cells = number[]

export const ACCENT = 0xd97757
export const DIM = 0x5c6370
export const BRIGHT = 0xffffff
export const SOFT = 0x9aa1ad
const DEFAULT_BG = 0x01000000

/** A column of the wave covers this many seconds once the clip outgrows the band. */
export const COLUMN_SECONDS = 0.1
/** The levels the daemon sends cover this many seconds each. */
export const LEVEL_SECONDS = 0.05
/** The wave grows from flat, and flattens again, over this many seconds. */
const EASE_SECONDS = 0.2
/** The label column of every band row: a lead, a space, nine label cells. */
export const PREFIX = 11

const BARS = '▁▂▃▄▅▆▇█'

function put(cells: Cells, text: string, color: number): void {
  for (const ch of text) cells.push(ch.codePointAt(0) ?? 32, color, DEFAULT_BG)
}

function pad(cells: Cells, columns: number): Cells {
  while (cells.length < columns * 3) cells.push(32, DEFAULT_BG, DEFAULT_BG)
  return cells.slice(0, columns * 3)
}

function bar(level: number): string {
  const i = Math.round(Math.max(0, Math.min(1, level)) * (BARS.length - 1))
  return BARS[i] ?? '▁'
}

function seconds(value: number): string {
  return `${value.toFixed(1)}s`
}

/** Mean of the levels that fall inside one column of the wave. */
function columnLevel(levels: number[], from: number, to: number): number {
  const a = Math.floor(from / LEVEL_SECONDS)
  const b = Math.max(a + 1, Math.ceil(to / LEVEL_SECONDS))
  let sum = 0
  let n = 0
  for (let i = a; i < b && i < levels.length; i++) {
    sum += levels[i] ?? 0
    n++
  }
  return n ? sum / n : 0
}

/**
 * Where the wave window sits and where the playhead is inside it.
 *
 * A clip that fits the band sweeps: the playhead travels left to right. A longer
 * clip sweeps to the middle, then scrolls under a fixed playhead, then sweeps
 * the last half width to the right edge.
 */
export function waveWindow(duration: number, elapsed: number, width: number) {
  const total = Math.max(width, Math.ceil(duration / COLUMN_SECONDS))
  const span = total === width ? duration / width : COLUMN_SECONDS
  const head = Math.min(total - 1, Math.floor(Math.max(0, elapsed) / span))
  const start = Math.max(0, Math.min(total - width, head - Math.floor(width / 2)))
  return { start, head: head - start, span, scrolls: total > width }
}

/** How much of the full height the wave shows: grows in after the start, flattens before the end. */
export function ease(elapsed: number, duration: number): number {
  return Math.max(0, Math.min(1, elapsed / EASE_SECONDS, (duration - elapsed) / EASE_SECONDS))
}

/** The middle band row while speaking: `│`, the wave with its playhead, then the time. */
export function waveRow(levels: number[], elapsed: number, duration: number, columns: number): Cells {
  const clock = `   ${seconds(Math.min(elapsed, duration))} / ${seconds(duration)}`
  const width = Math.max(8, columns - PREFIX - clock.length)
  const { start, head, span } = waveWindow(duration, elapsed, width)
  const height = ease(elapsed, duration)
  const cells: Cells = []
  put(cells, '│'.padEnd(PREFIX), DIM)
  for (let col = 0; col < width; col++) {
    const from = (start + col) * span
    if (col === head) {
      put(cells, '│', BRIGHT)
      continue
    }
    const glyph = from < duration ? bar(columnLevel(levels, from, from + span) * height) : ' '
    put(cells, glyph, col < head ? ACCENT : DIM)
  }
  put(cells, clock, SOFT)
  return pad(cells, columns)
}

/** The one row while the engine makes audio: a dim ripple moving right. */
export function rippleRow(phase: number, queued: number, columns: number): Cells {
  const tail = queued > 0 ? `   ${queued} queued` : ''
  const width = Math.max(8, columns - PREFIX - tail.length)
  const cells: Cells = []
  put(cells, '─ preparing ', DIM)
  const crest = Math.floor(phase * 12) % (width + 8)
  for (let col = 0; col < width; col++) {
    const d = Math.abs(col - crest + 4)
    put(cells, (d < 4 ? BARS[3 - d] : BARS[0]) ?? '▁', d < 4 ? SOFT : DIM)
  }
  put(cells, tail, SOFT)
  return pad(cells, columns)
}

function mix(a: number, b: number, t: number): number {
  const ch = (shift: number) => {
    const x = (a >> shift) & 0xff
    const y = (b >> shift) & 0xff
    return Math.round(x + (y - x) * t) << shift
  }
  return ch(16) | ch(8) | ch(0)
}

/** The one quiet row while idle: a breathing dot, the voice, and the last line for 30 s. */
export function idleRow(s: VoiceStatus, phase: number, nowSeconds: number, columns: number): Cells {
  const breath = (1 - Math.cos((phase / 3) * 2 * Math.PI)) / 2
  const cells: Cells = []
  put(cells, '─ ', DIM)
  put(cells, '◉', mix(DIM, ACCENT, breath))
  put(cells, ` ${s.engine_setting} · ${s.voice} · ${s.speed}x · ready`, SOFT)
  if (s.last && nowSeconds - s.last.at < 30) put(cells, `   "${s.last.text}"`, DIM)
  return pad(cells, columns)
}

/** Packs cells as RasterProps wants them: base64 of little-endian u32 triplets. */
export function encode(cells: Cells): string {
  const words = Uint32Array.from(cells)
  const bytes = new Uint8Array(words.buffer)
  const native = (bytes as Uint8Array & { toBase64?: () => string }).toBase64
  if (native) return native.call(bytes)
  let binary = ''
  for (const byte of bytes) binary += String.fromCharCode(byte)
  return btoa(binary)
}
