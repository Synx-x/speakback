import { atom, read, update } from 'claude-code'
import type { ElementConstructor, EngineInterface, RasterProps, Register, RenderChildren } from 'claude-code'

import type { VoiceStatus } from '../types'
import { encode, rippleRow, stateRow, waveRow } from './wave'
import { wordAt } from './follow'
import { alignWords, displayText, findBlock, lineWords } from './transcript'
import {
  bandRows,
  bandVisible,
  type ClipMark,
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
  selectedClip,
  sentenceControls,
  statusText,
  stepClip,
  timelineRows,
  timelineWindow,
  moreLabel,
  railClip,
  railStem,
  railTurn,
  TIMELINE_ROWS,
  USAGE,
  voiceControls,
} from './lib'

const status = atom({ plugin: 'speakback', key: 'status' } as const, null, {
  shape: 'status-1',
})

const note = atom({ plugin: 'speakback', key: 'note' } as const, '', { shape: 'note-1' })

const folds = atom({ plugin: 'speakback', key: 'folds' } as const, {} as Record<string, boolean>, { shape: 'folds-1' })

/** `2 responses · 3 clips`, the timeline heading's badge. */
function timelineBadge(clips: readonly { turn: string }[]): string {
  const responses = new Set(clips.map(c => c.turn)).size
  const plural = (n: number, w: string) => `${n} ${w}${n === 1 ? '' : 's'}`
  return clips.length ? `${plural(responses, 'response')} · ${plural(clips.length, 'clip')}` : 'empty'
}

const selected = atom({ plugin: 'speakback', key: 'selected' } as const, null as string | null, { shape: 'selected-1' })

/** The button key of a timeline clip row, and the clip id back out of one. */
const CLIP_KEY = 'clip-'

/** Picks a clip and moves the focus ring onto its row, so Enter plays it. */
async function pick($: EngineInterface, id: string | undefined): Promise<void> {
  if (!id) return
  await update($, selected, () => id)
  await $.ui.focus({ requestId: PANE_ID, key: `${CLIP_KEY}${id}` }).catch(() => undefined)
}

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

function closePane($: EngineInterface): void {
  pane.timer?.cancel()
  pane.timer = undefined
  wave.targets.delete(PANE_ID)
  void read($, status).then(s => (s ? syncWave($, s, Date.now()) : undefined)).catch(() => undefined)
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
/** How often a visible band polls between watches, to notice speech that starts elsewhere. */
const IDLE_TICK_MS = 2000
const DOWN_GRACE_MS = 5000

// Module state starts over on a reload, which only restarts the watch.
const watcher = {
  launcher: undefined as ((args: string[]) => string[]) | undefined,
  timer: undefined as { cancel: () => void } | undefined,
  /** The running timer's period, or 0 when no timer runs. */
  timerMs: 0,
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

/** This chat's id, which files its clips; empty where the engine gives none. A /clear brings a new one. */
async function sessionId($: EngineInterface): Promise<string> {
  try {
    return (await $.session.id()) ?? ''
  } catch {
    return ''
  }
}

async function readStatus($: EngineInterface, now: number): Promise<VoiceStatus> {
  const session = await sessionId($)
  const result = await cli($, ['status', '--json', ...(session ? ['--session', session] : [])])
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

// The waveform: drawn once as a Raster, then repainted by blit between polls. The band draws it
// while speech is on the way; the pane draws it in every state, from idle to speaking.
const WAVE_KEY = 'wave'
const WAVE_TICK_MS = 50
type WaveTarget = { columns: number; always: boolean }
const wave = {
  targets: new Map<string, WaveTarget>(),
  timer: undefined as { cancel: () => void } | undefined,
  // The last polled clip position, and the clock reading it was polled at.
  elapsed: 0,
  at: 0,
  // The band's current request. A new render can bring a new id, and the old id leaves the targets.
  bandId: undefined as string | undefined,
}

// Live follow: the assistant message a clip was read from is redrawn with the spoken word lit.
// `blocks` keeps each drawn message's display text by render id, oldest first.
const BLOCK_LIMIT = 200
const FIND_RETRY_MS = 500
const blocks = new Map<string, string>()
const reading = {
  // The playing clip the timeline selection last moved to, so a new clip pulls it along once.
  followed: undefined as string | undefined,
  // The clip the cursor follows, the message it was found in, and clip word to message word.
  clip: undefined as string | undefined,
  block: undefined as string | undefined,
  map: [] as number[],
  triedAt: -Infinity,
  // The cursor last written, as `id:word` or empty for none. Unknown after a load, so the
  // first tick writes and clears any highlight the state kept from before.
  lit: undefined as string | undefined,
}

/** Which message word is lit: the message's render id and the word's index in it. */
const cursor = atom({ plugin: 'speakback', key: 'cursor' } as const, null as { id: string; word: number } | null, {
  shape: 'cursor-1',
})

function rememberBlock(id: string, display: string): void {
  blocks.delete(id)
  blocks.set(id, display)
  if (blocks.size > BLOCK_LIMIT) blocks.delete(blocks.keys().next().value!)
}

/** Moves the cursor to the word the playing clip speaks now, or clears it. */
async function followTick($: EngineInterface, s: VoiceStatus | null, at: number): Promise<void> {
  const sp = s?.speaking
  let next: { id: string; word: number } | null = null
  if (s && (s.follow ?? true) && sp?.words?.length) {
    const clip = sp.id ?? sp.text
    if (reading.clip !== clip) {
      reading.clip = clip
      reading.block = undefined
      reading.triedAt = -Infinity
    }
    // The message may draw after its clip starts, so a miss is tried again now and then.
    if (!reading.block && at - reading.triedAt >= FIND_RETRY_MS) {
      reading.triedAt = at
      const words = sp.words.map(w => w[0])
      reading.block = findBlock(blocks, words.join(' '))
      reading.map = reading.block ? alignWords(words, lineWords(blocks.get(reading.block)!).flat()) : []
    }
    const i = wordAt(sp.words, elapsedNow(sp, at))
    if (reading.block && i >= 0 && (reading.map[i] ?? -1) >= 0) next = { id: reading.block, word: reading.map[i]! }
  } else {
    reading.clip = undefined
  }
  // The cursor is written only when the lit word changes, so an idle tick costs no state read.
  const key = next ? `${next.id}:${next.word}` : ''
  if (key === reading.lit) return
  reading.lit = key
  await update($, cursor, () => next)
}

/** Scrolls the transcript to the message a clip was read from. Only a press may scroll it. */
async function revealClip($: EngineInterface, text: string | undefined): Promise<void> {
  const block = text ? findBlock(blocks, text) : undefined
  if (block) await $.ui.scroll({ to: { requestId: block }, block: 'center' }).catch(() => undefined)
}

/** Columns the `v: voice` button takes beside the waveform row: three spaces, `v: `, `voice`. */
const BUTTON_COLUMNS = 12

/** Points the repaint loop at the band's current request, or takes the band out of it. */
function setBandTarget(requestId: string | undefined, columns = 0): void {
  if (wave.bandId && wave.bandId !== requestId) wave.targets.delete(wave.bandId)
  wave.bandId = requestId
  if (requestId) wave.targets.set(requestId, { columns, always: true })
}

function elapsedNow(sp: NonNullable<VoiceStatus['speaking']>, now: number): number {
  return wave.at ? wave.elapsed + (now - wave.at) / 1000 : sp.elapsed
}

function waveCells(s: VoiceStatus | null, now: number, columns: number, always = false): string | null {
  if (always) return encode(stateRow(s, now, s?.speaking ? elapsedNow(s.speaking, now) : 0, columns))
  if (!s || s.down) return null
  const sp = s.speaking
  if (sp && sp.levels && sp.levels.length && sp.duration) {
    return encode(waveRow(sp.levels, Math.min(elapsedNow(sp, now), sp.duration), sp.duration, columns))
  }
  if (!sp && s.generating) return encode(rippleRow(now / 1000, s.queued, columns))
  return null
}

function syncWave($: EngineInterface, s: VoiceStatus, now: number): void {
  if (s.speaking) {
    wave.elapsed = s.speaking.elapsed
    wave.at = now
  }
  const paneOpen = [...wave.targets.values()].some(t => t.always)
  const following = (s.follow ?? true) && !!s.speaking?.words?.length
  const drawing = paneOpen || !!s.speaking?.levels?.length || (!s.speaking && !!s.generating)
  const animate = (wave.targets.size > 0 && drawing) || following
  if (animate && !wave.timer) {
    wave.timer = $.clock.every(WAVE_TICK_MS, () => {
      void (async () => {
        const current = await read($, status)
        const at = await $.clock.now()
        for (const [requestId, target] of wave.targets) {
          const cells = waveCells(current, at, target.columns, target.always)
          if (cells) await $.ui.blit({ requestId, key: WAVE_KEY, cells })
        }
        await followTick($, current, at)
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
  await followTick($, next, now)
  // With follow on, each clip that starts playing becomes the timeline's selection.
  const playingId = next.speaking?.id ?? undefined
  if ((next.follow ?? true) && playingId && playingId !== reading.followed) {
    reading.followed = playingId
    await update($, selected, () => playingId)
  }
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
  // A visible band shows the voice state at any time, so speech that starts outside a
  // watch (progress lines mid-turn, `speakback say`) must still reach it.
  const interval = keepWatching ? TICK_MS : bandVisible(next) ? IDLE_TICK_MS : 0
  if (interval !== watcher.timerMs) {
    watcher.timer?.cancel()
    watcher.timer = interval ? $.clock.every(interval, () => void poll($).catch(() => undefined)) : undefined
    watcher.timerMs = interval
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

  // The timeline acts on the clip whose row holds the focus ring, however the ring got there.
  on('ui.focus', { requestId: PANE_ID }, async ($, e, next) => {
    const id = e.element?.startsWith(CLIP_KEY) ? e.element.slice(CLIP_KEY.length) : undefined
    if (id) await update($, selected, () => id)
    return next(e)
  })

  on('ui.close', async ($, e, next) => {
    if (e.id === PANE_ID) closePane($)
    return next(e)
  })

  on('ui.render', { component: 'Pane', requestId: PANE_ID }, async ($, e) => {
    const { Box, Text, Button, Input } = $.ui.resolve(e)
    const Raster = ($.ui.resolve(e) as unknown as { Raster?: ElementConstructor<RasterProps> }).Raster
    const columns = Math.max(28, ((e.props as { bodyColumns?: number }).bodyColumns ?? 48) - 1)
    const bodyRows = (e.props as { scroll?: { bodyRows?: number } }).scroll?.bodyRows ?? 40
    const s = await read($, status)
    // The wave row shows in every state while the pane is open, so it is drawn for a down daemon too.
    let waveEl: ReturnType<typeof h> | null = null
    if (Raster) {
      const at = await $.clock.now()
      wave.targets.set(PANE_ID, { columns, always: true })
      if (s) syncWave($, s, at)
      waveEl = <Raster key={WAVE_KEY} columns={columns} rows={1} cells={waveCells(s, at, columns, true) ?? ''} />
    }
    const last = await read($, note)
    const folded = await read($, folds)
    const picked = await read($, selected)
    const nowMs = await $.clock.now()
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
          <Text key={`${k}-${i}`} {...(sp.color ? { color: sp.color } : {})} {...(sp.bg ? { backgroundColor: sp.bg } : {})} {...(sp.bold ? { bold: true } : {})} {...(sp.dim ? { dimColor: true } : {})}>
            {sp.t}
          </Text>
        ))}
      </Text>
    )
    // A row as a Button: the terminal draws its hotkey as `m: ` before the row.
    const pressable = (ln: Line, k: string, onPress: () => void, hotkey?: string) => (
      <Button key={k} plain onPress={onPress} {...(hotkey ? { hotkey } : {})}>
        {ln.map((sp, i) => (
          <Text key={`${k}-${i}`} {...(sp.color ? { color: sp.color } : {})} {...(sp.bg ? { backgroundColor: sp.bg } : {})} {...(sp.bold ? { bold: true } : {})}>
            {sp.t}
          </Text>
        ))}
      </Button>
    )
    const header = (right: string) => [
      line(between([{ t: '▌ ', color: PALETTE.claude }, { t: 'speakback', bold: true }, { t: ' 0.2.0', color: PALETTE.dim }],
        [{ t: right, color: PALETTE.claude, bold: true }], columns), 'h0'),
    ]

    if (!s || s.down) {
      return (
        <Box flexDirection="column">
          {header('VOICE PANE')}
          {line([{ t: '▌ ', color: PALETTE.claude }, { t: 'daemon down', color: PALETTE.err, bold: true }], 'h1')}
          {waveEl}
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
    const sp = s.speaking
    const clips = s.clips ?? []
    const chosen = selectedClip(clips, picked, s)
    const markOf = (id: string): ClipMark =>
      s.speaking?.id === id ? 'playing' : s.paused?.id === id ? 'paused' : chosen?.id === id ? 'selected' : ''
    // How far through each clip the rail fills its mini wave: the playing one live, a paused one where it stopped.
    const playedOf = (c: { id: string; duration: number | null }) => {
      if (!c.duration) return 0
      if (s.speaking?.id === c.id) return s.speaking.elapsed / c.duration
      if (s.paused?.id === c.id) return s.paused.at / c.duration
      return 0
    }
    const playFrom = (id: string) => {
      void update($, selected, () => id)
      void revealClip($, clips.find(c => c.id === id)?.text)
      return act($, 'play from here', ['play', id, '--follow'])
    }
    const remove = async (id: string) => {
      const next = stepClip(clips, id, 1)
      const after = next?.id === id ? stepClip(clips, id, -1) : next
      await update($, selected, () => (after && after.id !== id ? after.id : null))
      await act($, 'remove', ['forget', id])
    }
    // The rail: a window of responses and their clips around the selection, then the clip controls.
    const timeline = (): RenderChildren => {
      if (!clips.length) return [line(kv('clips', 'nothing spoken in this chat yet', columns, PALETTE.dim), 'tl-empty')]
      // The window fits the rows the pane has left, so its ↓ line and the controls stay on screen.
      const nowRows = folded.now ? 1 : 2 + (s.last ? 1 : 0) + (last ? 1 : 0)
      const above = 4 + nowRows + 1 + 1
      const below = 2 + 1 + 2
      const win = timelineWindow(timelineRows(clips), chosen?.id, Math.max(5, Math.min(TIMELINE_ROWS, bodyRows - above - below)))
      const id = chosen?.id
      const up = moreLabel(win.above, 'earlier')
      const down = moreLabel(win.below, 'later')
      const width = columns - 2
      return [
        up ? line([{ t: `      ↑ ${up} · j`, color: PALETTE.subtle }], 'tl-up') : null,
        ...win.rows.map(r => {
          if (r.kind === 'turn') return line(railTurn(r, nowMs, width), `tl-turn-${r.turn}-${r.at}`)
          if (r.kind === 'gap') return line(railStem(), `tl-${r.id}`)
          const ln = railClip(r.clip, { mark: markOf(r.clip.id), last: r.last, played: playedOf(r.clip), isSelected: r.clip.id === id }, width)
          return pressable(ln, `${CLIP_KEY}${r.clip.id}`, () => playFrom(r.clip.id))
        }),
        down ? line([{ t: `      ↓ ${down} · k`, color: PALETTE.subtle }], 'tl-down') : null,
        <Text key="tl-space"> </Text>,
        <Box key="tl-actions" flexDirection="row" flexWrap="wrap" columnGap={2}>
          {pressable([{ t: '◀', color: PALETTE.fg }], 'tl-prev', () => pick($, stepClip(clips, id, -1)?.id), 'j')}
          {pressable([{ t: '▶', color: PALETTE.fg }], 'tl-next', () => pick($, stepClip(clips, id, 1)?.id), 'k')}
          {pressable([{ t: '⏎ play from here', color: PALETTE.claude }], 'tl-from', () => (id ? playFrom(id) : undefined), 'c')}
          {pressable([{ t: 'again', color: PALETTE.fg }], 'tl-again', () => {
            if (!id) return undefined
            void revealClip($, chosen?.text)
            return act($, 'again', ['play', id])
          }, 'a')}
          {pressable([{ t: 'redo', color: PALETTE.fg }], 'tl-redo', () => (id ? act($, 'redo', ['regen', id]) : undefined), 'w')}
          {pressable([{ t: 'remove', color: PALETTE.dim }], 'tl-remove', () => (id ? remove(id) : undefined), 'z')}
        </Box>,
      ]
    }
    const clock = sp ? `${Math.round(sp.elapsed)}s/${Math.round(sp.duration ?? 0)}s` : ''
    const playing = sp
      ? `"${sp.text}"  ${clock}`
      : s.generating ? 'making audio…' : s.paused ? `paused at ${s.paused.at.toFixed(1)}s · h resumes` : 'nothing playing'

    return (
      <Box flexDirection="column">
        {header('VOICE PANE')}
        {line([{ t: '▌ ', color: PALETTE.claude }, { t: `daemon running · ${s.engine || s.engine_setting}`, color: PALETTE.dim }], 'h1')}
        {waveEl}
        <Text> </Text>

        {section('now', 'n', f => heading('now', state, stateColor, s.queued ? `${s.queued} queued` : '', columns - 3, f), () => [
          line(kv('playing', playing, columns, s.speaking ? PALETTE.fg : PALETTE.dim), 'now-0'),
          sp && (s.follow ?? true)
            ? line(kv('follow', reading.block ? `lit in chat · ${blocks.size} messages seen` : `message not found · ${blocks.size} seen`,
                columns, reading.block ? PALETTE.ok : PALETTE.dim), 'now-follow')
            : null,
          s.last ? line(kv('last', `"${s.last.text}"`, columns, PALETTE.dim), 'now-1') : null,
          // The last action's answer sits at the top, where a short pane still shows it.
          last ? line(kv('result', last, columns, PALETTE.dim), 'note') : null,
        ])}

        {section('timeline', 'i', f => heading('timeline', timelineBadge(clips), PALETTE.claude,
          s.paused ? `paused at ${s.paused.at.toFixed(1)}s` : '', columns - 3, f), timeline)}

        {section('settings', 'g', f => heading('settings', s.muted ? 'muted' : 'on', s.muted ? PALETTE.err : PALETTE.ok, '', columns - 3, f), () => [
          setting('mute', 'speech', s.muted ? 'muted' : 'on', s.muted ? PALETTE.err : PALETTE.ok),
          setting('progress', 'progress', progress ? 'spoken while working' : 'off', onOff(progress)),
          setting('length', 'speaks', by('length').value, progress ? PALETTE.fg : PALETTE.dim),
          setting('questions', 'questions', by('questions').value, onOff(s.questions ?? true)),
          setting('follow', 'follow', by('follow').value, onOff(s.follow ?? true)),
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
          {s.paused
            ? pressable([{ t: 'resume', color: PALETTE.warn }], 'pause', () => act($, 'resume', ['resume']), 'h')
            : pressable([{ t: 'pause', color: s.speaking ? PALETTE.fg : PALETTE.dim }], 'pause', () => act($, 'pause', ['pause']), 'h')}
          {pressable([{ t: 'test voice', color: PALETTE.claude }], 'test', () => act($, 'test', ['say', TEST_LINE]), 't')}
          {pressable([{ t: 'stop', color: PALETTE.fg }], 'stop', () => act($, 'stop', ['stop']), 'x')}
          {pressable([{ t: 'doctor', color: PALETTE.fg }], 'doctor', () => act($, 'doctor', ['doctor']), 'd')}
        </Box>
        <Text> </Text>
        {line([rule(columns - 2)], 'fr')}
        {line(legend(PANE_LEGEND), 'legend')}
      </Box>
    )
  })

  // Live follow: the message being spoken is drawn as plain lines with the spoken word lit.
  on('ui.render', { component: 'AssistantMessage' }, async ($, e, next) => {
    const display = displayText(e.props.text)
    rememberBlock(e.requestId, display)
    const lit = await read($, cursor)
    if (!lit || lit.id !== e.requestId) return next(e)
    const { Box, Text } = $.ui.resolve(e)
    let n = 0
    // The engine opens a reply with a bullet and indents its rows two columns: keep that shape.
    return (
      <Box flexDirection="row">
        <Text>{e.props.isFirstOfReply ? '● ' : '  '}</Text>
        <Box flexDirection="column" flexShrink={1}>
        {lineWords(display).map((words, li) => (
          <Text key={`follow-${li}`}>
            {words.length === 0 ? ' ' : words.map((w, wi) => {
              const i = n++
              const isLit = i === lit.word
              return (
                <Text key={`follow-${li}-${wi}`}>
                  {wi ? ' ' : ''}
                  <Text key={isLit ? 'follow-lit' : `follow-w-${i}`}
                    {...(isLit ? { color: '#1e1e1e', backgroundColor: PALETTE.claude } : i > lit.word ? { dimColor: true } : {})}>{w}</Text>
                </Text>
              )
            })}
          </Text>
        ))}
        </Box>
      </Box>
    )
  })

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    const below = await next(e)
    if (e.props.hasSurvey) return below
    const current = await read($, status)
    const now = await $.clock.now()
    if (!bandVisible(current)) {
      // Muted in auto, or off: no band, and no repaint loop left running for it.
      setBandTarget(undefined)
      if (current) syncWave($, current, now)
      return below
    }
    const columns = Math.max(24, Math.min(512, (e.props as { bodyColumns?: number }).bodyColumns ?? 80))
    // The terminal draws the waveform row in every state. Other surfaces keep the text rows.
    const isTerminal = e.surface === 'terminal'
    const rows = bandRows(current, { raster: isTerminal })
    // With no text row to carry it, the voice button sits beside a narrower waveform row.
    const rasterColumns = rows.length ? columns : Math.max(24, columns - BUTTON_COLUMNS)
    const cells = isTerminal ? waveCells(current, now, rasterColumns, true) : null
    if (cells) {
      setBandTarget(e.requestId, rasterColumns)
      if (current) syncWave($, current, now)
    }
    if (!rows.length && !cells) return below
    const { Box, Text, Button } = $.ui.resolve(e)
    // Raster exists on the terminal table alone, which `cells` already requires.
    const Raster = ($.ui.resolve(e) as unknown as { Raster: ElementConstructor<RasterProps> }).Raster
    const waveEl = cells ? <Raster key={WAVE_KEY} columns={rasterColumns} rows={1} cells={cells} /> : null
    const voiceButton = (
      <Button key="open-panel" hotkey="v" plain dimColor onPress={() => openPane($)}>
        voice
      </Button>
    )
    if (!rows.length) {
      return (
        <Box flexDirection="column">
          <Box key="speakback-wave" flexDirection="row">
            {waveEl}
            <Text>   </Text>
            {voiceButton}
          </Box>
          {below}
        </Box>
      )
    }
    const speaking = !!current?.speaking
    return (
      <Box flexDirection="column">
        {!speaking && waveEl}
        {rows.flatMap((row, i) => [
          i === rows.length - 1 ? (
            <Box key={`speakback-${i}`} flexDirection="row">
              <Text dimColor>{row}</Text>
              <Text>   </Text>
              {voiceButton}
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
