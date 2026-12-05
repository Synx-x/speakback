import type { Clip, PanelControl, VoiceStatus } from '../types'

const LABEL_WIDTH = 9
const BAR_WIDTH = 5

export const USAGE = [
  'Usage: /speakback [status] | panel',
  '  mute [here] | unmute [here]',
  '  voice <name> | engine kokoro|f5',
  '  length <sentences> [chars] | speed <0.5-2.0>',
  '  progress on|off|whole|<sentences> | questions on|off | follow on|off',
  '  band auto|on|off | config | doctor | repair',
].join('\n')

export function progressBar(elapsed: number, duration: number | null): string {
  if (!duration) return ''
  const filled = Math.max(0, Math.min(BAR_WIDTH, Math.round((elapsed / duration) * BAR_WIDTH)))
  return '●'.repeat(filled) + '○'.repeat(BAR_WIDTH - filled)
}

function seconds(value: number): string {
  return `${Math.round(value)}s`
}

function voiceLine(s: VoiceStatus): string {
  return `${s.engine_setting} · ${s.voice} · ${s.speed}x`
}

/** The band copies the harness-kit band: a 9-column label and ┌ │ └ leads. */
function lay(rows: [string, string][]): string[] {
  return rows.map(([label, text], i) => {
    const lead = rows.length === 1 ? '─' : i === 0 ? '┌' : i === rows.length - 1 ? '└' : '│'
    return `${lead} ${label.padEnd(LABEL_WIDTH)}${text}`
  })
}

/**
 * Whether the band shows at all. `auto` shows it while speech is unmuted, `on` always,
 * `off` never. A down daemon shows in every mode, so a broken install is never silent.
 */
export function bandVisible(s: VoiceStatus | null): boolean {
  if (!s) return false
  if (s.down) return true
  if (s.band === 'off') return false
  if (s.band === 'auto' && (s.muted || s.muted_here)) return false
  return true
}

/**
 * The band's text rows. With `raster`, the waveform row above them already shows the clock,
 * the ripple with its queue, the muted dot and the ready dot, so those rows drop out.
 */
export function bandRows(s: VoiceStatus | null, { raster = false } = {}): string[] {
  if (!s || !bandVisible(s)) return []
  if (s.down) {
    return lay([
      ['health', s.hint ?? 'daemon not answering'],
      ['fix', '/speakback repair'],
    ])
  }
  const rows: [string, string][] = []
  if (s.speaking) {
    const { text, elapsed, duration } = s.speaking
    // The waveform row draws its own clock only when the daemon sent levels.
    const waveClock = raster && !!s.speaking.levels?.length
    const timing = duration && !waveClock ? `   ${progressBar(elapsed, duration)} ${seconds(elapsed)}/${seconds(duration)}` : ''
    rows.push(['speaking', `"${text}"${timing}`])
    rows.push(['next', s.queued > 0 ? `${s.queued} queued · type to stop` : 'type to stop'])
  } else if (s.queued > 0 && !(raster && s.generating)) {
    rows.push(['next', `${s.queued} queued · type to stop`])
  }
  if (!raster) {
    if (s.muted) rows.push(['muted', 'everywhere · /speakback unmute'])
    else if (s.muted_here) rows.push(['muted', 'this project · /speakback unmute here'])
  }
  if (s.config_error) rows.push(['config', 'config.toml is invalid, using defaults · /speakback config'])
  if (s.speaking) rows.push(['voice', `${voiceLine(s)} · ${s.sentences} sentences`])
  if (!rows.length && !raster) rows.push(['voice', `${voiceLine(s)} · ready`])
  return lay(rows)
}

export function statusText(s: VoiceStatus | null): string | undefined {
  if (!s) return undefined
  if (s.down) return 'speakback: down'
  if (s.speaking) {
    const { elapsed, duration } = s.speaking
    return duration ? `speakback: speaking ${seconds(elapsed)}/${seconds(duration)}` : 'speakback: speaking'
  }
  if (s.paused) return 'speakback: paused'
  if (s.muted || s.muted_here) return 'speakback: muted'
  return undefined
}

export function isActive(s: VoiceStatus | null): boolean {
  return !!s && !s.down && (!!s.speaking || s.queued > 0)
}

export function commandArgvs(args: string): string[][] | undefined {
  const [verb = 'status', ...rest] = args.trim().split(/\s+/).filter(Boolean)
  const one = rest[0]
  switch (verb) {
    case 'panel':
      return rest.length ? undefined : []
    case 'status':
    case 'doctor':
    case 'repair':
    case 'config':
      return rest.length ? undefined : [[verb]]
    case 'mute':
    case 'unmute':
      if (!rest.length) return [[verb]]
      return one === 'here' && rest.length === 1 ? [[verb, '--here']] : undefined
    case 'voice':
    case 'engine':
    case 'speed':
    case 'band':
      return one && rest.length === 1 ? [['config', 'set', verb, one]] : undefined
    case 'progress': {
      if (!one || rest.length !== 1) return undefined
      if (one === 'on' || one === 'off') return [['config', 'set', 'progress', one === 'on' ? 'true' : 'false']]
      if (one === 'whole') return [['config', 'set', 'progress_sentences', '0']]
      return /^\d+$/.test(one) ? [['config', 'set', 'progress_sentences', one]] : undefined
    }
    case 'questions':
    case 'follow':
      return (one === 'on' || one === 'off') && rest.length === 1
        ? [['config', 'set', verb, one === 'on' ? 'true' : 'false']]
        : undefined
    case 'length': {
      if (!one || rest.length > 2) return undefined
      const calls = [['config', 'set', 'sentences', one]]
      if (rest[1]) calls.push(['config', 'set', 'chars', rest[1]])
      return calls
    }
    default:
      return undefined
  }
}

export const PANE_ID = 'speakback'
export const PANE_TITLE = 'speakback'

/** Stock voices offered as one-press picks; any other name or blend goes in the field. */
export const VOICE_PICKS = ['af_heart', 'af_bella', 'af_nova', 'am_echo', 'bf_emma', 'bm_george']

/** The lengths one press of the progress key steps through; 0 is the whole text. */
const PROGRESS_STEPS = [1, 2, 3, 0] as const

export function progressLength(n: number | undefined): string {
  if (n === 0) return 'whole text'
  return !n || n === 1 ? 'first sentence' : `${n} sentences`
}

export function nextProgressSteps(n: number | undefined): string {
  const i = PROGRESS_STEPS.indexOf((n ?? 1) as (typeof PROGRESS_STEPS)[number])
  return String(PROGRESS_STEPS[(i + 1) % PROGRESS_STEPS.length])
}

const BAND_ORDER = ['auto', 'on', 'off'] as const
const SPEED_MIN = 0.5
const SPEED_MAX = 2.0
const SPEED_STEP = 0.1

export function nextBand(mode: string): string {
  const i = BAND_ORDER.indexOf(mode as (typeof BAND_ORDER)[number])
  return BAND_ORDER[(i + 1) % BAND_ORDER.length] ?? 'auto'
}

export function stepSpeed(speed: number, delta: number): string {
  const next = Math.round((speed + delta) * 10) / 10
  return String(Math.max(SPEED_MIN, Math.min(SPEED_MAX, next)))
}

/** Every setting the pane edits, in the order it draws them. Each press runs one CLI call. */
export function panelControls(s: VoiceStatus): PanelControl[] {
  const progress = s.progress ?? true
  return [
    {
      key: 'mute', hotkey: 'm', label: 'speech',
      value: s.muted ? 'muted' : 'on',
      argv: [s.muted ? 'unmute' : 'mute'],
    },
    {
      key: 'progress', hotkey: 'p', label: 'progress',
      value: progress ? 'spoken while working' : 'off',
      argv: ['config', 'set', 'progress', progress ? 'false' : 'true'],
    },
    {
      key: 'length', hotkey: 'l', label: 'progress length',
      value: progressLength(s.progress_sentences),
      argv: ['config', 'set', 'progress_sentences', nextProgressSteps(s.progress_sentences)],
    },
    {
      key: 'questions', hotkey: 'q', label: 'questions',
      value: (s.questions ?? true) ? 'read aloud' : 'off',
      argv: ['config', 'set', 'questions', (s.questions ?? true) ? 'false' : 'true'],
    },
    {
      key: 'follow', hotkey: 'u', label: 'follow',
      value: (s.follow ?? true) ? 'lights each word' : 'off',
      argv: ['config', 'set', 'follow', (s.follow ?? true) ? 'false' : 'true'],
    },
    {
      key: 'band', hotkey: 'b', label: 'band',
      value: s.band,
      argv: ['config', 'set', 'band', nextBand(s.band)],
    },
    {
      key: 'engine', hotkey: 'e', label: 'engine',
      value: s.engine_setting,
      argv: ['config', 'set', 'engine', s.engine_setting === 'kokoro' ? 'f5' : 'kokoro'],
    },
    {
      key: 'slower', hotkey: 's', label: 'speed',
      value: `${s.speed}x  (s slower · f faster)`,
      argv: ['config', 'set', 'speed', stepSpeed(s.speed, -SPEED_STEP)],
    },
    {
      key: 'faster', hotkey: 'f', label: 'faster',
      value: '',
      argv: ['config', 'set', 'speed', stepSpeed(s.speed, SPEED_STEP)],
    },
  ]
}

/** Sentences per summary, pressed with a digit. */
export function sentenceControls(s: VoiceStatus): PanelControl[] {
  return [1, 2, 3, 4, 5].map(n => ({
    key: `sentences-${n}`,
    hotkey: String(n),
    label: String(n),
    value: n === s.sentences ? 'on' : '',
    argv: ['config', 'set', 'sentences', String(n)],
  }))
}

/** One-press voice picks: the engine's own voices when it has them, else the blend profiles and a few stock voices. */
export function voiceControls(s: VoiceStatus): PanelControl[] {
  const own = s.voices?.[s.engine_setting]
  const names = own?.length ? own : [...(s.profiles ?? []), ...VOICE_PICKS.filter(v => !(s.profiles ?? []).includes(v))]
  return names.map(name => ({
    key: `voice-${name}`,
    label: name,
    value: name === s.voice ? 'on' : '',
    argv: ['config', 'set', 'voice', name],
  }))
}

// ---------- pane look: the harness-kit pane's palette and line shapes ----------

export type Span = { t: string; color?: string; bold?: boolean; dim?: boolean; bg?: string }
export type Line = Span[]

/** The kit pane's palette (harness-kit mod/kit_pane/lib.ts), so both panes read as one family. */
export const PALETTE = {
  fg: '#e4e1e9', dim: '#9a9a9f', subtle: '#56565c', faint: '#323236', ok: '#4eba65', warn: '#ffc107',
  err: '#ff6b80', ask: '#b1b9f9', claude: '#d77757',
} as const

export function textWidth(line: Line): number {
  return line.reduce((n, s) => n + s.t.length, 0)
}

export function trunc(text: string, width: number): string {
  return text.length > width ? `${text.slice(0, Math.max(0, width - 1))}…` : text
}

/** Left spans, then right spans against the right edge. */
export function between(left: Line, right: Line, columns: number): Line {
  return [...left, { t: ' '.repeat(Math.max(1, columns - textWidth(left) - textWidth(right))) }, ...right]
}

export function rule(columns: number): Span {
  return { t: '─'.repeat(Math.max(0, columns)), color: PALETTE.faint }
}

/** A section heading: `▾ name badge extra ─────`, as the kit draws its sections. */
export function heading(name: string, badge: string, badgeColor: string, extra: string, columns: number, isFolded = false): Line {
  const left: Line = [{ t: `${isFolded ? '▸' : '▾'} ${name}`, bold: true }, { t: ' ' }, { t: badge, color: badgeColor, bold: true }]
  if (extra) left.push({ t: `  ${extra}`, color: PALETTE.dim })
  return [...left, { t: ' ' }, rule(columns - textWidth(left) - 1)]
}

/** A row: a dim 10-column key, then the value. */
export function kv(key: string, value: string, columns: number, color?: string): Line {
  return [{ t: `   ${key.padEnd(10)}`, color: PALETTE.dim }, { t: trunc(value, Math.max(4, columns - 13)), ...(color ? { color } : {}) }]
}

/** A compact key legend: `m mute · p progress`. */
export function legend(keys: readonly [string, string][]): Line {
  return keys.flatMap(([k, label], i) => [
    ...(i ? [{ t: ' · ', color: PALETTE.faint }] : []),
    { t: k, color: PALETTE.claude, bold: true }, { t: ` ${label}`, color: PALETTE.subtle },
  ])
}

/** What the daemon is doing now, its word and colour. */
export function nowState(s: VoiceStatus): [string, string] {
  if (s.muted || s.muted_here) return ['muted', PALETTE.err]
  if (s.speaking) return ['speaking', PALETTE.warn]
  if (s.generating) return ['preparing', PALETTE.ask]
  if (s.paused) return ['paused', PALETTE.warn]
  return ['idle', PALETTE.dim]
}

/** Each pane section and the key that folds it. Letters only: digits set sentences. */
export const SECTIONS = [
  { id: 'now', hotkey: 'n' }, { id: 'timeline', hotkey: 'i' }, { id: 'settings', hotkey: 'g' }, { id: 'voice', hotkey: 'o' },
] as const
export type SectionId = (typeof SECTIONS)[number]['id']

export const PANE_LEGEND: [string, string][] = [
  ['n i g o', 'fold'],
  ['m', 'mute'], ['p', 'progress'], ['l', 'length'], ['q', 'questions'], ['u', 'follow'], ['b', 'band'], ['e', 'engine'], ['s f', 'speed'],
  ['1-5', 'sentences'], ['h', 'pause'], ['t', 'test'], ['x', 'stop'], ['d', 'doctor'],
]

// ---------- timeline: every clip this chat spoke, grouped by the response it belongs to ----------

/** Rows the timeline shows at once; the selection stays inside them. */
export const TIMELINE_ROWS = 14
/** Cells of each clip's mini wave. */
export const MINI_WAVE = 8

export type TimelineRow =
  | { kind: 'turn'; turn: string; prompt: string; count: number; at: number }
  | { kind: 'gap'; id: string }
  | { kind: 'clip'; clip: Clip; last: boolean }

/**
 * The rail, oldest first: per response a `◆` row with its prompt, a stem, then a branch per clip,
 * and a stem between responses. The very last clip closes the rail.
 */
export function timelineRows(clips: readonly Clip[]): TimelineRow[] {
  const rows: TimelineRow[] = []
  let header: Extract<TimelineRow, { kind: 'turn' }> | undefined
  clips.forEach((clip, i) => {
    if (!header || header.turn !== clip.turn || !clip.turn) {
      if (header) rows.push({ kind: 'gap', id: `gap-${clip.id}` })
      header = { kind: 'turn', turn: clip.turn, prompt: clip.prompt, count: 0, at: clip.at }
      rows.push(header, { kind: 'gap', id: `stem-${clip.id}` })
    }
    header.count++
    rows.push({ kind: 'clip', clip, last: i === clips.length - 1 })
  })
  return rows
}

/** The clip the timeline acts on: the one picked, else the one playing or paused, else the newest. */
export function selectedClip(clips: readonly Clip[], picked: string | null, s: VoiceStatus | null): Clip | undefined {
  const byId = (id: string | null | undefined) => (id ? clips.find(c => c.id === id) : undefined)
  return byId(picked) ?? byId(s?.speaking?.id) ?? byId(s?.paused?.id) ?? clips[clips.length - 1]
}

/** The clip `delta` places from `id`, held at the ends. */
export function stepClip(clips: readonly Clip[], id: string | undefined, delta: number): Clip | undefined {
  if (!clips.length) return undefined
  const i = clips.findIndex(c => c.id === id)
  const from = i < 0 ? clips.length - 1 : i
  return clips[Math.max(0, Math.min(clips.length - 1, from + delta))]
}

/**
 * The rows that fit, centred on the selected clip, with how many clips and responses sit outside.
 * The window starts on a response's `◆` row where it can, so the first clip shown keeps its prompt.
 */
export function timelineWindow(rows: readonly TimelineRow[], selectedId: string | undefined, size = TIMELINE_ROWS) {
  const at = Math.max(0, rows.findIndex(r => r.kind === 'clip' && r.clip.id === selectedId))
  let start = Math.max(0, Math.min(rows.length - size, at - Math.floor(size / 2)))
  for (let back = start; back > Math.max(0, start - 2); back--) {
    if (rows[back - 1]?.kind === 'turn' && at - (back - 1) < size) { start = back - 1; break }
  }
  const shown = rows.slice(start, start + size)
  const count = (part: readonly TimelineRow[], kind: 'clip' | 'turn') => part.filter(r => r.kind === kind).length
  const before = rows.slice(0, start)
  const after = rows.slice(start + size)
  return {
    rows: shown,
    above: { clips: count(before, 'clip'), responses: count(before, 'turn') },
    below: { clips: count(after, 'clip'), responses: count(after, 'turn') },
  }
}

/** `↑ 2 earlier responses`, or clips when the cut falls inside one response. */
export function moreLabel(n: { clips: number; responses: number }, way: 'earlier' | 'later'): string {
  if (!n.clips) return ''
  const [count, noun] = n.responses ? [n.responses, 'response'] : [n.clips, 'clip']
  return `${count} ${way} ${noun}${count === 1 ? '' : 's'}`
}

const KIND_TAG: Record<string, string> = { summary: 'reply', reply: 'full', progress: 'working', question: 'question' }

export function kindTag(kind: string): string {
  return KIND_TAG[kind] ?? kind
}

/** `4m ago`, `2h ago`: how long since a clip was made. */
export function ago(nowMs: number, atSeconds: number): string {
  const s = Math.max(0, Math.round(nowMs / 1000 - atSeconds))
  if (s < 60) return 'now'
  if (s < 3600) return `${Math.floor(s / 60)}m ago`
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`
  return `${Math.floor(s / 86400)}d ago`
}

const BARS = '▁▂▃▄▅▆▇█'

/** A clip's mini wave in `cells` bars, from its 16-value sketch; flat when it has none. */
export function miniWave(wave: readonly number[] | undefined, cells = MINI_WAVE): string {
  if (!wave?.length) return BARS[0]!.repeat(cells)
  let out = ''
  for (let i = 0; i < cells; i++) {
    const part = wave.slice(Math.floor((i * wave.length) / cells), Math.max(Math.floor((i * wave.length) / cells) + 1, Math.floor(((i + 1) * wave.length) / cells)))
    const level = part.reduce((a, b) => a + b, 0) / part.length
    out += BARS[Math.round(Math.max(0, Math.min(1, level)) * (BARS.length - 1))]
  }
  return out
}

export type ClipMark = 'playing' | 'paused' | 'selected' | ''

/** The background band under the selected clip's row. */
export const SELECTED_BG = '#2c2c33'

/**
 * One clip's row on the rail: its branch, a node that says playing, paused or picked, its kind,
 * its mini wave filled orange as far as it has played, its length, then its text.
 * A clip the fallback engine made says so, since it is not in the voice that was asked for.
 */
export function railClip(clip: Clip, opts: { mark: ClipMark; last: boolean; played: number; isSelected: boolean }, columns: number): Line {
  const node: Record<ClipMark, Span> = {
    playing: { t: '▶', color: PALETTE.claude, bold: true },
    paused: { t: '⏸', color: PALETTE.warn, bold: true },
    selected: { t: '●', color: PALETTE.fg, bold: true },
    '': { t: '○', color: PALETTE.subtle },
  }
  const wave = miniWave(clip.wave)
  const filled = Math.round(Math.max(0, Math.min(1, opts.played)) * wave.length)
  const length = clip.duration ? `${clip.duration.toFixed(1)}s` : '?'
  const spans: Line = [
    { t: ` ${opts.last ? '╰─' : '├─'}`, color: PALETTE.subtle },
    node[opts.mark],
    { t: ` ${kindTag(clip.kind).padEnd(8)} `, color: opts.isSelected ? PALETTE.fg : PALETTE.dim },
    { t: wave.slice(0, filled), color: PALETTE.claude },
    { t: wave.slice(filled), color: opts.isSelected ? PALETTE.fg : PALETTE.subtle },
    { t: `  ${length.padStart(5)}  `, color: PALETTE.dim },
  ]
  if (clip.fallback) spans.push({ t: `${clip.engine || 'fallback'} `, color: PALETTE.warn })
  spans.push({ t: trunc(clip.text, Math.max(6, columns - textWidth(spans))), color: opts.mark === 'playing' || opts.isSelected ? PALETTE.fg : PALETTE.dim })
  const rest = columns - textWidth(spans)
  if (rest > 0) spans.push({ t: ' '.repeat(rest) })
  return opts.isSelected ? spans.map(sp => ({ ...sp, bg: SELECTED_BG })) : spans
}

/** A response's `◆` row: the prompt that started it, a dotted leader, its age. */
export function railTurn(row: Extract<TimelineRow, { kind: 'turn' }>, nowMs: number, columns: number): Line {
  const age = ` ${ago(nowMs, row.at)}`
  const prompt = trunc(row.prompt || '(no prompt)', Math.max(8, columns - age.length - 6))
  const lead = Math.max(1, columns - 3 - prompt.length - age.length - 1)
  return [
    { t: ' ◆ ', color: PALETTE.ask, bold: true },
    { t: prompt, color: PALETTE.ask },
    { t: ` ${'·'.repeat(lead)}`, color: PALETTE.faint },
    { t: age, color: PALETTE.subtle },
  ]
}

/** The rail's stem between a response's prompt and its clips, and between responses. */
export function railStem(): Line {
  return [{ t: ' │', color: PALETTE.subtle }]
}
