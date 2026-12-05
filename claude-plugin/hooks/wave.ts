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
export function rippleRow(phase: number, queued: number, columns: number, label = '─ preparing '): Cells {
  const tail = queued > 0 ? `   ${queued} queued` : ''
  const width = Math.max(8, columns - PREFIX - tail.length)
  const cells: Cells = []
  put(cells, label.padEnd(PREFIX), DIM)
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

/** The idle wave keeps at least this many columns before the last line may join the tail. */
const IDLE_WAVE_MIN = 16

/**
 * The one quiet row while idle: a breathing dot, a low wave that drifts and swells with the
 * breath, then the voice, and the last line for 30 s when it fits.
 */
export function idleRow(s: VoiceStatus, phase: number, nowSeconds: number, columns: number): Cells {
  const breath = (1 - Math.cos((phase / 3) * 2 * Math.PI)) / 2
  const voice = `   ${s.engine_setting} · ${s.voice} · ${s.speed}x`
  const last = s.last && nowSeconds - s.last.at < 30 ? `   "${s.last.text}"` : ''
  const tail = columns - PREFIX - voice.length - last.length >= IDLE_WAVE_MIN ? voice + last : voice
  const width = Math.max(8, columns - PREFIX - tail.length)
  const cells: Cells = []
  put(cells, '─ ', DIM)
  put(cells, '◉', mix(DIM, ACCENT, breath))
  put(cells, ' ready'.padEnd(PREFIX - 3), SOFT)
  for (let col = 0; col < width; col++) {
    const swell = (1 + Math.sin(col * 0.45 - phase * 2)) / 2
    const level = (0.08 + 0.22 * breath) * swell
    put(cells, bar(level), mix(DIM, SOFT, swell * breath))
  }
  put(cells, voice, SOFT)
  if (tail !== voice) put(cells, last, DIM)
  return pad(cells, columns)
}

/** The one flat row of a daemon that cannot speak: down, or muted. A dim line with a dot at rest. */
export function quietRow(label: string, color: number, columns: number): Cells {
  const cells: Cells = []
  put(cells, '─ ', DIM)
  put(cells, '○', color)
  put(cells, ` ${label}`, color)
  return pad(cells, columns)
}

/** The one row of a clip paused part way: the pause mark, where it stopped, and its text. */
export function pausedRow(paused: { at: number; text: string }, columns: number): Cells {
  const cells: Cells = []
  put(cells, '─ ', DIM)
  put(cells, '⏸', ACCENT)
  put(cells, ` paused at ${seconds(paused.at)}`.padEnd(PREFIX + 6), SOFT)
  put(cells, `"${paused.text}"`, DIM)
  return pad(cells, columns)
}

/**
 * The row for every state of the voice, so a pane that is always open always shows something:
 * the wave while speaking, a ripple while the engine makes audio, where a paused clip stopped,
 * a breathing dot over a low wave at rest, and a flat line when muted or down. `elapsed` is the clip position the caller extrapolated.
 */
export function stateRow(s: VoiceStatus | null, now: number, elapsed: number, columns: number): Cells {
  if (!s || s.down) return quietRow('daemon down', 0xff6b80, columns)
  const sp = s.speaking
  if (sp?.levels?.length && sp.duration) {
    return waveRow(sp.levels, Math.min(elapsed, sp.duration), sp.duration, columns)
  }
  if (sp) return rippleRow(now / 1000, s.queued, columns, '─ speaking')
  if (s.generating) return rippleRow(now / 1000, s.queued, columns)
  if (s.paused) return pausedRow(s.paused, columns)
  if (s.muted || s.muted_here) return quietRow(s.muted ? 'muted everywhere' : 'muted in this project', 0xff6b80, columns)
  return idleRow(s, now / 1000, now / 1000, columns)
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
