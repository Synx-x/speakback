import type { VoiceStatus } from '../types'

const LABEL_WIDTH = 9
const BAR_WIDTH = 5

export const USAGE = [
  'Usage: /speakback [status]',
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
