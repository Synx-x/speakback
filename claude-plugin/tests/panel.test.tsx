import { expect, mock, test } from 'claude-code/testing'

import { stepSpeed } from '../hooks/lib'

const BASE = {
  ok: true,
  down: false,
  hint: null,
  queued: 0,
  engine: 'kokoro',
  speaking: null,
  last: null,
  muted: false,
  muted_here: false,
  config_error: null,
  band: 'on',
  voice: 'crisp_warm_blend',
  engine_setting: 'kokoro',
  speed: 1,
  sentences: 3,
  chars: 320,
  progress: true,
  profiles: ['crisp_warm_blend'],
}

const PANE = {
  plugin: 'speakback',
  component: 'Pane',
  requestId: 'speakback',
  props: {
    title: 'speakback',
    isFocused: true,
    bodyColumns: 60,
    placement: 'dock',
    scroll: { offset: 0, bodyRows: 30 },
    view: {},
  },
} as const

/** A fake CLI that keeps settings in memory, so presses change what status returns. */
function fakeCli(on: any) {
  const state: Record<string, unknown> = { ...BASE }
  const ran: string[][] = []
  const opened: string[] = []
  const backgrounds: unknown[] = []
  on('process.run', (_: unknown, e: { argv: string[] }) => {
    const argv = [...e.argv]
    ran.push(argv)
    const [cmd, , key, value] = argv.slice(1)
    if (cmd === 'config' && key) {
      state[key] = value === 'true' ? true : value === 'false' ? false : Number.isNaN(Number(value)) ? value : Number(value)
      if (key === 'engine') state.engine_setting = value
    }
    if (cmd === 'mute') state.muted = true
    if (cmd === 'unmute') state.muted = false
    const stdout = cmd === 'status' ? JSON.stringify(state) : `${key ?? cmd} = ${value ?? ''}`
    return { value: { exitCode: 0, stdout, stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
  })
  on('ui.open', (_: unknown, e: { id: string; backgroundColor?: unknown }) => {
    opened.push(e.id)
    backgrounds.push(e.backgroundColor)
    return { value: { isPlaced: true } }
  })
  mock.clock(on)
  on('session.start', (_: unknown, e: { cwd: string }) => ({ value: { cwd: e.cwd }, cwd: e.cwd }))
  on('command.register', (_: unknown, e: { name: string }) => ({ value: { command: e.name } }))
  return { state, ran, opened, backgrounds }
}

for (const surface of ['terminal', 'desktop'] as const) {
  test(`the band's v: voice button opens the panel on ${surface}`, async ($, on) => {
    const cli = fakeCli(on)
    await $.session.start({ cwd: '/tmp', surface: 'terminal', isInteractive: true })
    await $.command.run({ command: 'speakback', args: '', origin: { kind: 'composer' }, presentation: {} } as never)
    const band = await $.ui.mount({ plugin: 'speakback', surface, component: 'AbovePrompt', props: { hasSurvey: false } as never })
    expect(await band.find({ text: /voice/, type: 'Button' } as never)).toBeDefined()
    await band.press({ key: 'open-panel' } as never)
    expect(cli.opened).toEqual(['speakback'])
    await band.unmount()
  })

  test(`a panel press changes the setting and the panel redraws it on ${surface}`, async ($, on) => {
    const cli = fakeCli(on)
    await $.session.start({ cwd: '/tmp', surface: 'terminal', isInteractive: true })
    await $.command.run({ command: 'speakback', args: 'panel', origin: { kind: 'composer' }, presentation: {} } as never)
    const ui = await $.ui.mount({ ...PANE, surface } as never)
    expect(await ui.find({ text: /spoken while working/ })).toBeDefined()

    await ui.press({ key: 'progress' } as never)
    expect(cli.ran).toContainEqual(['speakback', 'config', 'set', 'progress', 'false'])
    expect(await ui.find({ text: /progress\s+off/ })).toBeDefined()

    await ui.press({ key: 'faster' } as never).catch(() => undefined)
    await ui.press({ key: 'sentences-1' } as never)
    expect(cli.ran).toContainEqual(['speakback', 'config', 'set', 'sentences', '1'])

    await ui.input({ key: 'voice-field', text: 'af_bella:0.5,af_heart:0.5' } as never)
    expect(cli.ran).toContainEqual(['speakback', 'config', 'set', 'voice', 'af_bella:0.5,af_heart:0.5'])
    await ui.unmount()
  })
}

test('speed stops at its limits', async () => {
  expect(stepSpeed(2.0, 0.1)).toBe('2')
  expect(stepSpeed(0.5, -0.1)).toBe('0.5')
  expect(stepSpeed(1.0, 0.1)).toBe('1.1')
})

test('a down daemon shows repair instead of settings', async ($, on) => {
  on('process.run', () => ({ value: { exitCode: 127, stdout: '', stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }))
  on('ui.open', () => ({ value: { isPlaced: true } }))
  mock.clock(on)
  on('session.start', (_: unknown, e: { cwd: string }) => ({ value: { cwd: e.cwd }, cwd: e.cwd }))
  on('command.register', (_: unknown, e: { name: string }) => ({ value: { command: e.name } }))
  await $.session.start({ cwd: '/tmp', surface: 'terminal', isInteractive: true })
  await $.command.run({ command: 'speakback', args: 'panel', origin: { kind: 'composer' }, presentation: {} } as never)
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal' } as never)
  expect(await ui.find({ text: /daemon down/ })).toBeDefined()
  expect(await ui.find({ text: /spoken while working/ })).toBeUndefined()
  await ui.unmount()
})

test('a section heading folds its body away and back, and the pane opens transparent', async ($, on) => {
  const cli = fakeCli(on)
  await $.session.start({ cwd: '/tmp', surface: 'terminal', isInteractive: true })
  await $.command.run({ command: 'speakback', args: 'panel', origin: { kind: 'composer' }, presentation: {} } as never)
  expect(cli.backgrounds).toEqual(['transparent'])
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal' } as never)
  expect(await ui.find({ text: /progress\s+spoken while working/ })).toBeDefined()
  expect(await ui.find({ text: /^▾ settings/ })).toBeDefined()

  await ui.press({ key: 'fold-settings' } as never)
  expect(await ui.find({ text: /^▸ settings/ })).toBeDefined()
  expect(await ui.find({ text: /progress\s+spoken while working/ })).toBeUndefined()
  expect(await ui.find({ text: /playing/ })).toBeDefined()

  await ui.press({ key: 'fold-settings' } as never)
  expect(await ui.find({ text: /^▾ settings/ })).toBeDefined()
  expect(await ui.find({ text: /progress\s+spoken while working/ })).toBeDefined()
  await ui.unmount()
})

for (const [name, status] of [
  ['idle', {}],
  ['preparing', { generating: true }],
  ['speaking', { speaking: { text: 'hi', elapsed: 1, duration: 4, levels: [0.2, 0.9, 1, 0.4] } }],
  ['muted', { muted: true }],
] as const) {
  test(`the pane draws the waveform row while ${name}`, async ($, on) => {
    on('process.run', () => ({ value: { exitCode: 0, stdout: JSON.stringify({ ...BASE, ...status }), stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }) as never)
    on('ui.open', () => ({ value: { isPlaced: true } }))
    mock.clock(on)
    on('session.start', (_: unknown, e: { cwd: string }) => ({ value: { cwd: e.cwd }, cwd: e.cwd }))
    on('command.register', (_: unknown, e: { name: string }) => ({ value: { command: e.name } }))
    await $.session.start({ cwd: '/tmp', surface: 'terminal', isInteractive: true })
    await $.command.run({ command: 'speakback', args: 'panel', origin: { kind: 'composer' }, presentation: {} } as never)
    const ui = await $.ui.mount({ ...PANE, surface: 'terminal' } as never)
    expect(await ui.find({ type: 'Raster' } as never)).toBeDefined()
    await ui.unmount()
  })
}

test('the progress length and questions rows change their settings', async ($, on) => {
  const cli = fakeCli(on)
  await $.session.start({ cwd: '/tmp', surface: 'terminal', isInteractive: true })
  await $.command.run({ command: 'speakback', args: 'panel', origin: { kind: 'composer' }, presentation: {} } as never)
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal' } as never)
  expect(await ui.find({ text: /speaks\s+first sentence/ })).toBeDefined()
  await ui.press({ key: 'length' } as never)
  expect(cli.ran).toContainEqual(['speakback', 'config', 'set', 'progress_sentences', '2'])
  expect(await ui.find({ text: /speaks\s+2 sentences/ })).toBeDefined()
  await ui.press({ key: 'questions' } as never)
  expect(cli.ran).toContainEqual(['speakback', 'config', 'set', 'questions', 'false'])
  await ui.unmount()
})

const CLIPS = [
  { id: 'c1', session: 's1', turn: 't1', prompt: 'fix the band', kind: 'summary', text: 'Fixed the band.', voice: 'af_heart', duration: 2, at: 1 },
  { id: 'c2', session: 's1', turn: 't2', prompt: 'add a timeline', kind: 'progress', text: 'Reading the pane.', voice: 'af_heart', duration: 1.5, at: 2 },
  { id: 'c3', session: 's1', turn: 't2', prompt: 'add a timeline', kind: 'summary', text: 'Added the timeline.', voice: 'af_heart', duration: 3, at: 3 },
]

test('the timeline lists the chat by response and its keys replay, redo and resume', async ($, on) => {
  const cli = fakeCli(on)
  cli.state.clips = CLIPS
  await $.session.start({ cwd: '/tmp', surface: 'terminal', isInteractive: true })
  await $.command.run({ command: 'speakback', args: 'panel', origin: { kind: 'composer' }, presentation: {} } as never)
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal' } as never)
  expect(await ui.find({ text: /◆ / })).toBeDefined()
  expect(await ui.find({ text: /fix the band/ })).toBeDefined()
  expect(await ui.find({ text: /add a timeline/ })).toBeDefined()
  expect(await ui.find({ text: /2 responses · 3 clips/ })).toBeDefined()

  await ui.press({ key: 'clip-c2' } as never)
  expect(cli.ran).toContainEqual(['speakback', 'play', 'c2', '--follow'])

  await ui.press({ key: 'tl-prev' } as never)
  await ui.press({ key: 'tl-again' } as never)
  expect(cli.ran).toContainEqual(['speakback', 'play', 'c1'])
  // A paused clip shows once a press polls the daemon, as the pane's own timer does each second.
  cli.state.paused = { id: 'c3', at: 1.2, text: 'Added the timeline.' }
  await ui.press({ key: 'tl-redo' } as never)
  expect(cli.ran).toContainEqual(['speakback', 'regen', 'c1'])
  expect(await ui.find({ text: /paused at 1\.2s/ })).toBeDefined()
  await ui.press({ key: 'pause' } as never)
  expect(cli.ran).toContainEqual(['speakback', 'resume'])
  await ui.unmount()
})

test('an empty timeline says nothing was spoken yet', async ($, on) => {
  fakeCli(on)
  await $.session.start({ cwd: '/tmp', surface: 'terminal', isInteractive: true })
  await $.command.run({ command: 'speakback', args: 'panel', origin: { kind: 'composer' }, presentation: {} } as never)
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal' } as never)
  expect(await ui.find({ text: /nothing spoken in this chat yet/ })).toBeDefined()
  await ui.unmount()
})

test('a short pane sizes the timeline to fit, keeping its later-clips line and an action result on screen', async ($, on) => {
  const cli = fakeCli(on)
  cli.state.clips = Array.from({ length: 30 }, (_, i) => ({
    id: `k${i}`, session: 's1', turn: `t${Math.floor(i / 3)}`, prompt: `response ${Math.floor(i / 3)}`, kind: 'summary',
    text: `clip ${i}`, voice: 'af_heart', duration: 2, at: 1, wave: [0.5],
  }))
  await $.session.start({ cwd: '/tmp', surface: 'terminal', isInteractive: true })
  await $.command.run({ command: 'speakback', args: 'panel', origin: { kind: 'composer' }, presentation: {} } as never)
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal', props: { ...PANE.props, scroll: { offset: 0, bodyRows: 24 } } } as never)
  for (let i = 0; i < 12; i++) await ui.press({ key: 'tl-prev' } as never)
  expect(await ui.find({ text: /↓ \d+ later/ })).toBeDefined()
  expect(await ui.find({ text: /↑ \d+ earlier/ })).toBeDefined()
  await ui.press({ key: 'tl-again' } as never)
  expect(await ui.find({ text: /result\s+again:/ })).toBeDefined()
  await ui.unmount()
})

test('the timeline files a whole reply as a full entry, and the follow row toggles live follow', async ($, on) => {
  const cli = fakeCli(on)
  cli.state.clips = [
    ...CLIPS,
    { id: 'r3', session: 's1', turn: 't2', prompt: 'add a timeline', kind: 'reply', text: 'Added the timeline. It reads.', voice: '', duration: null, at: 3, pending: true },
  ]
  await $.session.start({ cwd: '/tmp', surface: 'terminal', isInteractive: true })
  await $.command.run({ command: 'speakback', args: 'panel', origin: { kind: 'composer' }, presentation: {} } as never)
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal' } as never)
  expect(await ui.find({ text: /full/ })).toBeDefined()
  expect(await ui.find({ text: /follow\s+lights each word/ })).toBeDefined()
  await ui.press({ key: 'follow' } as never)
  expect(cli.ran).toContainEqual(['speakback', 'config', 'set', 'follow', 'false'])
  await ui.unmount()
})

/** The words a message draws with a background: the word live follow lights. */
async function litWords(ui: any): Promise<string[]> {
  const texts = (await ui.findAll({ type: 'Text' })) as { props?: { backgroundColor?: string }; text?: string }[]
  return texts.filter(t => t.props?.backgroundColor).map(t => t.text ?? '')
}

const MESSAGE = {
  plugin: 'speakback',
  component: 'AssistantMessage',
  requestId: 'msg-1',
  props: { text: 'Fixed the **band**. It works now.', isFirstOfReply: true },
} as const

test('live follow lights the spoken word in the transcript message it was read from', async ($, on) => {
  const cli = fakeCli(on)
  await $.session.start({ cwd: '/tmp', surface: 'terminal', isInteractive: true })
  const msg = await $.ui.mount({ ...MESSAGE, surface: 'terminal' } as never)
  cli.state.speaking = {
    id: 'c1', kind: 'summary', text: 'Fixed the band.', elapsed: 0.7, duration: 2, levels: [0.5],
    words: [['Fixed', 0, 0.5], ['the', 0.6, 0.8], ['band.', 0.9, 1.5]],
  }
  await $.command.run({ command: 'speakback', args: 'panel', origin: { kind: 'composer' }, presentation: {} } as never)
  expect(await litWords(msg)).toEqual(['the'])
  await msg.unmount()
})

test('a message no clip was read from draws as the engine draws it', async ($, on) => {
  const cli = fakeCli(on)
  cli.state.speaking = { id: 'c9', kind: 'summary', text: 'Other words.', elapsed: 0.2, duration: 2, words: [['Other', 0, 0.5], ['words.', 0.6, 1]] }
  await $.session.start({ cwd: '/tmp', surface: 'terminal', isInteractive: true })
  const msg = await $.ui.mount({ ...MESSAGE, surface: 'terminal' } as never)
  await $.command.run({ command: 'speakback', args: 'panel', origin: { kind: 'composer' }, presentation: {} } as never)
  expect(await litWords(msg)).toEqual([])
  await msg.unmount()
})
