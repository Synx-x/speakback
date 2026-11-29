import { atom, read, update } from 'claude-code'
import type { ElementConstructor, EngineInterface, RasterProps, Register, RenderChildren } from 'claude-code'

import type { VoiceStatus } from '../types'
import { encode, rippleRow, waveRow } from './wave'
import {
  bandRows,
  commandArgvs,
  between,
  heading,
  isActive,
  kv,
  legend,
  type Line,
  nowState,
  PALETTE,
  PANE_ID,
  PANE_LEGEND,
  rule,
  PANE_TITLE,
  panelControls,
  sentenceControls,
  statusText,
  USAGE,
  voiceControls,
} from './lib'

const status = atom({ plugin: 'speakback', key: 'status' } as const, null, {
  shape: 'status-1',
})

const note = atom({ plugin: 'speakback', key: 'note' } as const, '', { shape: 'note-1' })

const folds = atom({ plugin: 'speakback', key: 'folds' } as const, {} as Record<string, boolean>, { shape: 'folds-1' })

async function toggleFold($: EngineInterface, id: string): Promise<void> {
  await update($, folds, f => ({ ...f, [id]: !f[id] }))
  // Folding can remove the element that held the focus ring, which drops the pane's
  // focus and its hotkeys. Keep the ring on the heading that was pressed.
  await $.ui.focus({ requestId: PANE_ID, key: `fold-${id}` }).catch(() => undefined)
}

const TEST_LINE = 'This is how replies will sound with these settings.'
const PANE_TICK_MS = 1000

// The pane's own refresh, so its values stay live while it is open.
const pane = { timer: undefined as { cancel: () => void } | undefined }

async function openPane($: EngineInterface): Promise<void> {
  await $.ui.open({ id: PANE_ID, title: PANE_TITLE, focus: true, backgroundColor: 'transparent' })
  if (!pane.timer) pane.timer = $.clock.every(PANE_TICK_MS, () => void poll($).catch(() => undefined))
  await poll($)
}

function closePane(): void {
  pane.timer?.cancel()
  pane.timer = undefined
}

/** Runs one pane control, then refreshes, so the pane redraws with the new value. */
async function act($: EngineInterface, label: string, argv: string[]): Promise<void> {
  const result = await cli($, argv)
  const answer = result ? `${result.stdout}${result.stderr}`.trim().split('\n').pop() : NOT_INSTALLED_HINT
  await update($, note, () => `${label}: ${answer || 'done'}`)
  await poll($)
}

const NOT_INSTALLED_HINT = 'speakback CLI not found · uv tool install speakback, then speakback install'

const NOT_INSTALLED: VoiceStatus = {
  ok: false,
  down: true,
  hint: NOT_INSTALLED_HINT,
  queued: 0,
  speaking: null,
  last: null,
  muted: false,
  muted_here: false,
  config_error: null,
  band: 'auto',
  voice: 'default',
  engine: '',
  engine_setting: 'kokoro',
  speed: 1,
  sentences: 3,
}

// The CLI may be missing from the PATH Claude Code was started with, so the
// second launcher tries the uv tool location through a shell.
const LAUNCHERS: ((args: string[]) => string[])[] = [
  args => ['speakback', ...args],
  args => ['sh', '-c', 'exec "$HOME/.local/bin/speakback" "$@"', 'speakback', ...args],
]

const WATCH_MS = 15000
const TICK_MS = 1000
const DOWN_GRACE_MS = 5000

// Module state starts over on a reload, which only restarts the watch.
const watcher = {
  launcher: undefined as ((args: string[]) => string[]) | undefined,
  timer: undefined as { cancel: () => void } | undefined,
  watchUntil: 0,
  downSince: 0,
  isStatusSet: false,
}

async function cli($: EngineInterface, args: string[]) {
  for (const make of watcher.launcher ? [watcher.launcher] : LAUNCHERS) {
    try {
      const result = await $.process.run(make(args), { timeoutMs: 20000 })
      if (result.exitCode === 127) continue
      watcher.launcher = make
      return result
    } catch {
      continue
    }
  }
  return undefined
}

async function readStatus($: EngineInterface, now: number): Promise<VoiceStatus> {
  const result = await cli($, ['status', '--json'])
  if (!result) return NOT_INSTALLED
  let next: VoiceStatus
  try {
    next = { ...NOT_INSTALLED, down: false, hint: null, ...JSON.parse(result.stdout) } as VoiceStatus
  } catch {
    return { ...NOT_INSTALLED, hint: 'speakback status --json gave no JSON · /speakback doctor' }
  }
  if (!next.down) {
    watcher.downSince = 0
    return next
  }
  watcher.downSince ||= now
  // A daemon that starts with the session answers within a few seconds.
  if (now - watcher.downSince < DOWN_GRACE_MS) return { ...next, down: false, ok: true }
  return { ...next, hint: next.hint ?? 'daemon not answering' }
}

// The band's waveform: drawn once as a Raster, then repainted by blit between polls.
const WAVE_KEY = 'wave'
const WAVE_TICK_MS = 50
const wave = {
  requestId: '',
  columns: 0,
  timer: undefined as { cancel: () => void } | undefined,
  // The last polled clip position, and the clock reading it was polled at.
  elapsed: 0,
  at: 0,
  phase: 0,
}

function waveCells(s: VoiceStatus | null, now: number, columns: number): string | null {
  if (!s || s.down) return null
  const sp = s.speaking
  if (sp && sp.levels && sp.levels.length && sp.duration) {
    const elapsed = wave.at ? wave.elapsed + (now - wave.at) / 1000 : sp.elapsed
    return encode(waveRow(sp.levels, Math.min(elapsed, sp.duration), sp.duration, columns))
  }
  if (!sp && s.generating) return encode(rippleRow(now / 1000, s.queued, columns))
  return null
}

function syncWave($: EngineInterface, s: VoiceStatus, now: number): void {
  if (s.speaking) {
    wave.elapsed = s.speaking.elapsed
    wave.at = now
  }
  const animate = !!wave.requestId && (!!s.speaking?.levels?.length || (!s.speaking && !!s.generating))
  if (animate && !wave.timer) {
    wave.timer = $.clock.every(WAVE_TICK_MS, () => {
      void (async () => {
        const cells = waveCells(await read($, status), await $.clock.now(), wave.columns)
        if (cells) await $.ui.blit({ requestId: wave.requestId, key: WAVE_KEY, cells })
      })().catch(() => undefined)
    })
  } else if (!animate && wave.timer) {
    wave.timer.cancel()
    wave.timer = undefined
  }
}

async function poll($: EngineInterface): Promise<VoiceStatus> {
  const now = await $.clock.now()
  const next = await readStatus($, now)
  await update($, status, () => next)
  syncWave($, next, now)
  // The status line is shared: write only our own text, and clear only what we wrote.
  const text = statusText(next)
  if (text !== undefined) {
    $.ui.status(text)
    watcher.isStatusSet = true
  } else if (watcher.isStatusSet) {
    $.ui.status(undefined)
    watcher.isStatusSet = false
  }
  const settling = watcher.downSince > 0 && !next.down
  const keepWatching = isActive(next) || now < watcher.watchUntil || settling
  if (keepWatching && !watcher.timer) {
    watcher.timer = $.clock.every(TICK_MS, () => void poll($).catch(() => undefined))
  } else if (!keepWatching && watcher.timer) {
    watcher.timer.cancel()
    watcher.timer = undefined
  }
  return next
}

async function watch($: EngineInterface): Promise<void> {
  watcher.watchUntil = (await $.clock.now()) + WATCH_MS
  await poll($)
}

async function runCommand($: EngineInterface, args: string): Promise<string> {
  const calls = commandArgvs(args)
  if (!calls) return USAGE
  const out: string[] = []
  for (const argv of calls) {
    const result = await cli($, argv)
    if (!result) {
      await poll($)
      return NOT_INSTALLED_HINT
    }
    const text = `${result.stdout}${result.stderr}`.trim()
    if (text) out.push(text)
    if (result.exitCode !== 0) break
  }
  await poll($)
  return out.join('\n') || 'done'
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    const registered = await $.command.register({
      name: 'speakback',
      description: 'Voice: panel, mute, voice, engine, length, speed, band, doctor, repair',
      argumentHint: 'panel | mute [here] | voice <name> | speed <x> | doctor',
    })
    if (registered && 'deny' in registered && registered.deny) {
      await update($, note, () => `/speakback not registered: ${String(registered.deny)}`)
    }
    const started = await next(e)
    void watch($).catch(() => undefined)
    return started
  })

  on('turn.complete', async ($, e, next) => {
    const done = await next(e)
    void watch($).catch(() => undefined)
    return done
  })

  on('prompt.submit', async ($, e, next) => {
    const sent = await next(e)
    void poll($).catch(() => undefined)
    return sent
  })

  on('command.run', { command: 'speakback' }, async ($, e) => {
    if (e.args.trim() === 'panel') {
      await openPane($)
      return { text: 'speakback panel opened.' }
    }
    return { text: await runCommand($, e.args) }
  })

  on('ui.close', async ($, e, next) => {
    if (e.id === PANE_ID) closePane()
    return next(e)
  })

  on('ui.render', { component: 'Pane', requestId: PANE_ID }, async ($, e) => {
    const { Box, Text, Button, Input } = $.ui.resolve(e)
    const columns = Math.max(28, ((e.props as { bodyColumns?: number }).bodyColumns ?? 48) - 1)
    const s = await read($, status)
    const last = await read($, note)
    const folded = await read($, folds)
    // A section heading is a toggle: pressing it, or its key, folds the body away.
    const section = (id: string, hotkey: string, ln: (isFolded: boolean) => Line, body: () => RenderChildren) => (
      <Box key={`sec-${id}`} flexDirection="column" marginBottom={1}>
        {pressable(ln(!!folded[id]), `fold-${id}`, () => toggleFold($, id), hotkey)}
        {folded[id] ? null : body()}
      </Box>
    )

    const line = (ln: Line, k: string) => (
      <Text key={k}>
        {ln.length === 0 ? ' ' : ln.map((sp, i) => (
          <Text key={`${k}-${i}`} {...(sp.color ? { color: sp.color } : {})} {...(sp.bold ? { bold: true } : {})} {...(sp.dim ? { dimColor: true } : {})}>
            {sp.t}
          </Text>
        ))}
      </Text>
    )
    // A row as a Button: the terminal draws its hotkey as `m: ` before the row.
    const pressable = (ln: Line, k: string, onPress: () => void, hotkey?: string) => (
      <Button key={k} plain onPress={onPress} {...(hotkey ? { hotkey } : {})}>
        {ln.map((sp, i) => (
          <Text key={`${k}-${i}`} {...(sp.color ? { color: sp.color } : {})} {...(sp.bold ? { bold: true } : {})}>
            {sp.t}
          </Text>
        ))}
      </Button>
    )
    const header = (right: string) => [
      line(between([{ t: '▌ ', color: PALETTE.claude }, { t: 'speakback', bold: true }, { t: ' 0.1.0', color: PALETTE.dim }],
        [{ t: right, color: PALETTE.claude, bold: true }], columns), 'h0'),
    ]

    if (!s || s.down) {
      return (
        <Box flexDirection="column">
          {header('VOICE PANE')}
          {line([{ t: '▌ ', color: PALETTE.claude }, { t: 'daemon down', color: PALETTE.err, bold: true }], 'h1')}
          <Text> </Text>
          {line(kv('reason', s?.hint ?? 'no status yet', columns), 'why')}
          {pressable([{ t: 'run speakback repair', color: PALETTE.claude }], 'repair', () => act($, 'repair', ['repair']), 'r')}
          <Text> </Text>
          {line([rule(columns - 2)], 'fr')}
          {line(legend([['r', 'repair']]), 'legend')}
        </Box>
      )
    }

    const [state, stateColor] = nowState(s)
    const controls = panelControls(s)
    const by = (key: string) => controls.find(c => c.key === key)!
    const onOff = (isOn: boolean) => (isOn ? PALETTE.ok : PALETTE.dim)
    const setting = (key: string, label: string, value: string, color: string) => {
      const c = by(key)
      return pressable([{ t: label.padEnd(10), color: PALETTE.dim }, { t: value, color }], c.key, () => act($, c.label, c.argv), c.hotkey)
    }
    const progress = s.progress ?? true
    const playing = s.speaking
      ? `"${s.speaking.text}"  ${Math.round(s.speaking.elapsed)}s/${Math.round(s.speaking.duration ?? 0)}s`
      : s.generating ? 'making audio…' : 'nothing playing'

    return (
      <Box flexDirection="column">
        {header('VOICE PANE')}
        {line([{ t: '▌ ', color: PALETTE.claude }, { t: `daemon running · ${s.engine || s.engine_setting}`, color: PALETTE.dim }], 'h1')}
        <Text> </Text>

        {section('now', 'n', f => heading('now', state, stateColor, s.queued ? `${s.queued} queued` : '', columns - 3, f), () => [
          line(kv('playing', playing, columns, s.speaking ? PALETTE.fg : PALETTE.dim), 'now-0'),
          s.last ? line(kv('last', `"${s.last.text}"`, columns, PALETTE.dim), 'now-1') : null,
        ])}

        {section('settings', 'g', f => heading('settings', s.muted ? 'muted' : 'on', s.muted ? PALETTE.err : PALETTE.ok, '', columns - 3, f), () => [
          setting('mute', 'speech', s.muted ? 'muted' : 'on', s.muted ? PALETTE.err : PALETTE.ok),
          setting('progress', 'progress', progress ? 'spoken while working' : 'off', onOff(progress)),
          setting('band', 'band', s.band, s.band === 'off' ? PALETTE.dim : PALETTE.fg),
          setting('engine', 'engine', s.engine_setting, PALETTE.fg),
          <Box key="row-speed" flexDirection="row" columnGap={2}>
            {pressable([{ t: 'slower', color: PALETTE.dim }], 'slower', () => act($, 'speed', by('slower').argv), 's')}
            {line([{ t: `${s.speed}x`, color: PALETTE.fg, bold: true }], 'speed-v')}
            {pressable([{ t: 'faster', color: PALETTE.dim }], 'faster', () => act($, 'speed', by('faster').argv), 'f')}
          </Box>,
          <Box key="row-sentences" flexDirection="row" columnGap={1}>
            {line([{ t: '   sentences ', color: PALETTE.dim }], 'sent-l')}
            {sentenceControls(s).map(c =>
              pressable([{ t: c.value ? '●' : '○', color: c.value ? PALETTE.claude : PALETTE.subtle }], c.key, () => act($, 'sentences', c.argv), c.hotkey),
            )}
          </Box>,
        ])}

        {section('voice', 'o', f => heading('voice', s.voice, PALETTE.claude, '', columns - 3, f), () => [
          <Box key="row-voices" flexDirection="row" flexWrap="wrap" columnGap={2}>
            {voiceControls(s).map(c =>
              pressable([{ t: c.value ? `● ${c.label}` : `○ ${c.label}`, color: c.value ? PALETTE.claude : PALETTE.dim }], c.key, () => act($, 'voice', c.argv)),
            )}
          </Box>,
          <Input
            key="voice-field"
            label="blend "
            placeholder="af_bella:0.5,af_heart:0.5"
            submitLabel="set"
            onSubmit={value => (value.trim() ? act($, 'voice', ['config', 'set', 'voice', value.trim()]) : undefined)}
          />,
        ])}

        <Box key="row-actions" flexDirection="row" columnGap={3}>
          {pressable([{ t: 'test voice', color: PALETTE.claude }], 'test', () => act($, 'test', ['say', TEST_LINE]), 't')}
          {pressable([{ t: 'stop', color: PALETTE.fg }], 'stop', () => act($, 'stop', ['stop']), 'x')}
          {pressable([{ t: 'doctor', color: PALETTE.fg }], 'doctor', () => act($, 'doctor', ['doctor']), 'd')}
        </Box>
        {last ? line(kv('result', last, columns, PALETTE.dim), 'note') : null}
        <Text> </Text>
        {line([rule(columns - 2)], 'fr')}
        {line(legend(PANE_LEGEND), 'legend')}
      </Box>
    )
  })

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    const below = await next(e)
    if (e.props.hasSurvey) return below
    const current = await read($, status)
    const columns = Math.max(24, Math.min(512, (e.props as { bodyColumns?: number }).bodyColumns ?? 80))
    const now = await $.clock.now()
    // The terminal draws the waveform; other surfaces, and daemons without levels, keep the text bar.
    const cells = e.surface === 'terminal' ? waveCells(current, now, columns) : null
    if (cells) {
      wave.requestId = e.requestId
      wave.columns = columns
      if (current) syncWave($, current, now)
    }
    const shown = cells && current?.speaking ? { ...current, speaking: { ...current.speaking, duration: null } } : current
    let rows = bandRows(shown)
    if (cells && current && !current.speaking) rows = rows.filter(r => !r.includes('queued'))
    if (!rows.length && !cells) return below
    const { Box, Text, Button } = $.ui.resolve(e)
    // Raster exists on the terminal table alone, which `cells` already requires.
    const Raster = ($.ui.resolve(e) as unknown as { Raster: ElementConstructor<RasterProps> }).Raster
    const waveEl = cells ? <Raster key={WAVE_KEY} columns={columns} rows={1} cells={cells} /> : null
    const speaking = !!current?.speaking
    return (
      <Box flexDirection="column">
        {!speaking && waveEl}
        {rows.flatMap((row, i) => [
          i === rows.length - 1 ? (
            <Box key={`speakback-${i}`} flexDirection="row">
              <Text dimColor>{row}</Text>
              <Text>   </Text>
              <Button key="open-panel" hotkey="v" plain dimColor onPress={() => openPane($)}>
                voice
              </Button>
            </Box>
          ) : (
            <Text key={`speakback-${i}`} dimColor>
              {row}
            </Text>
          ),
          ...(speaking && i === 0 && waveEl ? [waveEl] : []),
        ])}
        {below}
      </Box>
    )
  })
}
