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
