import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import type { VoiceStatus } from '../types'
import { bandRows, commandArgvs, isActive, statusText, USAGE } from './lib'

const status = atom({ plugin: 'speakback', key: 'status' } as const, null, {
  shape: 'status-1',
})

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
    const started = await next(e)
    await $.command.register({
      name: 'speakback',
      description: 'Voice: mute, voice, engine, length, speed, band, doctor, repair',
      argumentHint: 'mute [here] | voice <name> | speed <x> | doctor',
    })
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

  on('command.run', { command: 'speakback' }, async ($, e) => ({ text: await runCommand($, e.args) }))

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    const below = await next(e)
    if (e.props.hasSurvey) return below
    const rows = bandRows(await read($, status))
    if (!rows.length) return below
    const { Box, Text } = $.ui.resolve(e)
    return (
      <Box flexDirection="column">
        {rows.map((row, i) => (
          <Text key={`speakback-${i}`} dimColor>
            {row}
          </Text>
        ))}
        {below}
      </Box>
    )
  })
}
