import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import type { VoiceStatus } from '../types'
import {
  bandRows,
  commandArgvs,
  isActive,
  PANE_ID,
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

const TEST_LINE = 'This is how replies will sound with these settings.'
const PANE_TICK_MS = 1000

// The pane's own refresh, so its values stay live while it is open.
const pane = { timer: undefined as { cancel: () => void } | undefined }

async function openPane($: EngineInterface): Promise<void> {
  await $.ui.open({ id: PANE_ID, title: PANE_TITLE, focus: true })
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

async function poll($: EngineInterface): Promise<VoiceStatus> {
  const now = await $.clock.now()
  const next = await readStatus($, now)
  await update($, status, () => next)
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
    const s = await read($, status)
    const last = await read($, note)
    if (!s || s.down) {
      return (
        <Box flexDirection="column">
          <Text>daemon down · {s?.hint ?? 'no status yet'}</Text>
          <Button key="repair" hotkey="r" plain onPress={() => act($, 'repair', ['repair'])}>repair</Button>
        </Box>
      )
    }
    const now = s.speaking
      ? `speaking "${s.speaking.text}" ${Math.round(s.speaking.elapsed)}s/${Math.round(s.speaking.duration ?? 0)}s`
      : s.generating
        ? 'preparing audio'
        : 'idle'
    const controls = panelControls(s)
    return (
      <Box flexDirection="column">
        <Text bold>live</Text>
        <Text>  {now} · {s.queued} queued</Text>
        {s.last && <Text dimColor>  last "{s.last.text}"</Text>}
        <Text> </Text>
        <Text bold>settings</Text>
        {controls.filter(c => c.key !== 'slower' && c.key !== 'faster').map(c => (
          <Box key={`row-${c.key}`} flexDirection="row">
            <Button key={c.key} hotkey={c.hotkey} plain onPress={() => act($, c.label, c.argv)}>
              {c.label.padEnd(9)}
            </Button>
            <Text> {c.value}</Text>
          </Box>
        ))}
        <Box key="row-speed" flexDirection="row">
          <Text>speed      {s.speed}x   </Text>
          {controls.filter(c => c.key === 'slower' || c.key === 'faster').map(c => (
            <Box key={`wrap-${c.key}`} flexDirection="row">
              <Button key={c.key} hotkey={c.hotkey} plain onPress={() => act($, 'speed', c.argv)}>
                {c.key}
              </Button>
              <Text>  </Text>
            </Box>
          ))}
        </Box>
        <Box key="row-sentences" flexDirection="row">
          <Text>sentences  </Text>
          {sentenceControls(s).map(c => (
            <Box key={`wrap-${c.key}`} flexDirection="row">
              <Button key={c.key} hotkey={c.hotkey} plain dimColor={!c.value} onPress={() => act($, 'sentences', c.argv)}>
                {c.value ? '●' : '○'}
              </Button>
              <Text> </Text>
            </Box>
          ))}
        </Box>
        <Text> </Text>
        <Text bold>voice  <Text dimColor>{s.voice}</Text></Text>
        <Box key="row-voices" flexDirection="row" flexWrap="wrap">
          {voiceControls(s).map(c => (
            <Button key={c.key} plain dimColor={!c.value} onPress={() => act($, 'voice', c.argv)}>
              {` ${c.label} `}
            </Button>
          ))}
        </Box>
        <Input
          key="voice-field"
          label="any voice or blend "
          placeholder="af_bella:0.5,af_heart:0.5"
          submitLabel="set"
          onSubmit={value => (value.trim() ? act($, 'voice', ['config', 'set', 'voice', value.trim()]) : undefined)}
        />
        <Text> </Text>
        <Box key="row-actions" flexDirection="row">
          <Button key="test" hotkey="t" plain onPress={() => act($, 'test', ['say', TEST_LINE])}>test voice</Button>
          <Text>   </Text>
          <Button key="stop" hotkey="x" plain onPress={() => act($, 'stop', ['stop'])}>stop</Button>
          <Text>   </Text>
          <Button key="doctor" hotkey="d" plain onPress={() => act($, 'doctor', ['doctor'])}>doctor</Button>
        </Box>
        {last && <Text dimColor>{last}</Text>}
      </Box>
    )
  })

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    const below = await next(e)
    if (e.props.hasSurvey) return below
    const rows = bandRows(await read($, status))
    if (!rows.length) return below
    const { Box, Text, Button } = $.ui.resolve(e)
    return (
      <Box flexDirection="column">
        {rows.map((row, i) =>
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
        )}
        {below}
      </Box>
    )
  })
}
