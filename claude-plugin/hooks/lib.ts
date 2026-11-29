import type { PanelControl, VoiceStatus } from '../types'

const LABEL_WIDTH = 9
const BAR_WIDTH = 5

export const USAGE = [
  'Usage: /speakback [status] | panel',
  '  mute [here] | unmute [here]',
  '  voice <name> | engine kokoro|f5',
  '  length <sentences> [chars] | speed <0.5-2.0>',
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

export function bandRows(s: VoiceStatus | null): string[] {
  if (!s) return []
  if (s.down) {
    return lay([
      ['health', s.hint ?? 'daemon not answering'],
      ['fix', '/speakback repair'],
    ])
  }
  if (s.band === 'off') return []
  const rows: [string, string][] = []
  if (s.speaking) {
    const { text, elapsed, duration } = s.speaking
    const timing = duration ? `   ${progressBar(elapsed, duration)} ${seconds(elapsed)}/${seconds(duration)}` : ''
    rows.push(['speaking', `"${text}"${timing}`])
    rows.push(['next', s.queued > 0 ? `${s.queued} queued · type to stop` : 'type to stop'])
  } else if (s.queued > 0) {
    rows.push(['next', `${s.queued} queued · type to stop`])
  }
  if (s.muted) rows.push(['muted', 'everywhere · /speakback unmute'])
  else if (s.muted_here) rows.push(['muted', 'this project · /speakback unmute here'])
  if (s.config_error) rows.push(['config', 'config.toml is invalid, using defaults · /speakback config'])
  if (s.speaking) rows.push(['voice', `${voiceLine(s)} · ${s.sentences} sentences`])
  if (!rows.length && s.band === 'on') rows.push(['voice', `${voiceLine(s)} · ready`])
  return lay(rows)
}

export function statusText(s: VoiceStatus | null): string | undefined {
  if (!s) return undefined
  if (s.down) return 'speakback: down'
  if (s.speaking) {
    const { elapsed, duration } = s.speaking
    return duration ? `speakback: speaking ${seconds(elapsed)}/${seconds(duration)}` : 'speakback: speaking'
  }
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

/** One-press voice picks: the blend profiles first, then a few stock voices. */
export function voiceControls(s: VoiceStatus): PanelControl[] {
  const names = [...(s.profiles ?? []), ...VOICE_PICKS.filter(v => !(s.profiles ?? []).includes(v))]
  return names.map(name => ({
    key: `voice-${name}`,
    label: name,
    value: name === s.voice ? 'on' : '',
    argv: ['config', 'set', 'voice', name],
  }))
}

// ---------- pane look: the harness-kit pane's palette and line shapes ----------

export type Span = { t: string; color?: string; bold?: boolean; dim?: boolean }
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
  return ['idle', PALETTE.dim]
}

/** Each pane section and the key that folds it. Letters only: digits set sentences. */
export const SECTIONS = [
  { id: 'now', hotkey: 'n' }, { id: 'settings', hotkey: 'g' }, { id: 'voice', hotkey: 'o' },
] as const
export type SectionId = (typeof SECTIONS)[number]['id']

export const PANE_LEGEND: [string, string][] = [
  ['n g o', 'fold'],
  ['m', 'mute'], ['p', 'progress'], ['b', 'band'], ['e', 'engine'], ['s f', 'speed'],
  ['1-5', 'sentences'], ['t', 'test'], ['x', 'stop'], ['d', 'doctor'],
]
