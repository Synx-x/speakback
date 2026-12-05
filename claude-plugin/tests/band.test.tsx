import { expect, mock, test } from 'claude-code/testing'

const SPEAKING = {
  ok: true,
  down: false,
  hint: null,
  queued: 0,
  engine: 'kokoro',
  speaking: { text: 'speakback is now live', elapsed: 1, duration: 4 },
  last: null,
  muted: false,
  muted_here: false,
  config_error: null,
  band: 'auto',
  voice: 'default',
  engine_setting: 'kokoro',
  speed: 1,
  sentences: 3,
}

for (const surface of ['terminal', 'desktop'] as const) {
  test(`/speakback status draws the speaking band on ${surface}`, async ($, on) => {
    const ran: string[][] = []
    on('process.run', (_, e) => {
      ran.push([...e.argv])
      const isJson = e.argv.includes('--json')
      return { value: { exitCode: 0, stdout: isJson ? JSON.stringify(SPEAKING) : 'daemon: running', stderr: '' } } as never
    })
    mock.clock(on)
    on('session.start', (_, e) => ({ value: { cwd: e.cwd }, cwd: e.cwd }) as never)
    on('command.register', (_, e) => ({ value: { command: e.name } }) as never)
    await $.session.start({ cwd: '/tmp', surface: 'terminal', isInteractive: true })
    const { text } = await $.command.run({ command: 'speakback', args: '', origin: { kind: 'composer' }, presentation: {} } as never)
    expect(text).toBe('daemon: running')
    expect(ran[0]).toEqual(['speakback', 'status'])

    const ui = await $.ui.mount({ plugin: 'speakback', surface, component: 'AbovePrompt', props: { hasSurvey: false } as never })
    expect(await ui.find({ text: /^┌ speaking "speakback is now live"   ●○○○○ 1s\/4s$/ })).toBeDefined()
    expect(await ui.find({ text: /^└ voice    kokoro · default · 1x · 3 sentences$/ })).toBeDefined()
    await ui.unmount()
  })
}

test('a missing CLI turns into a down band with an install hint', async ($, on) => {
  on('process.run', () => {
    throw new Error('ENOENT')
  })
  mock.clock(on)
    on('session.start', (_, e) => ({ value: { cwd: e.cwd }, cwd: e.cwd }) as never)
    on('command.register', (_, e) => ({ value: { command: e.name } }) as never)
    await $.session.start({ cwd: '/tmp', surface: 'terminal', isInteractive: true })
  const { text } = await $.command.run({ command: 'speakback', args: 'doctor', origin: { kind: 'composer' }, presentation: {} } as never)
  expect(text).toContain('speakback CLI not found')
  const ui = await $.ui.mount({ plugin: 'speakback', surface: 'terminal', component: 'AbovePrompt', props: { hasSurvey: false } as never })
  expect(await ui.find({ text: /^┌ health   speakback CLI not found/ })).toBeDefined()
  expect(await ui.find({ text: /^└ fix      \/speakback repair$/ })).toBeDefined()
  await ui.unmount()
})

test('a bad subcommand returns usage without running anything', async ($, on) => {
  const ran: string[][] = []
  on('process.run', (_, e) => {
    ran.push([...e.argv])
    return { value: { exitCode: 0, stdout: '{}', stderr: '' } } as never
  })
  mock.clock(on)
    on('session.start', (_, e) => ({ value: { cwd: e.cwd }, cwd: e.cwd }) as never)
    on('command.register', (_, e) => ({ value: { command: e.name } }) as never)
    await $.session.start({ cwd: '/tmp', surface: 'terminal', isInteractive: true })
  const { text } = await $.command.run({ command: 'speakback', args: 'dance', origin: { kind: 'composer' }, presentation: {} } as never)
  expect(text).toContain('Usage: /speakback')
  expect(ran.filter(argv => !argv.includes('--json'))).toEqual([])
})

function stubCli(on: any, current: { value: unknown }) {
  on('process.run', () => ({
    value: { exitCode: 0, stdout: JSON.stringify(current.value), stderr: '' },
  }))
}

test('an idle daemon never touches the status line another plugin owns', async ($, on) => {
  const calls: (string | undefined)[] = []
  on('ui.status', (_, e) => {
    calls.push(e.text)
    return { value: undefined } as never
  })
  mock.clock(on)
  stubCli(on, { value: { ...SPEAKING, speaking: null } })
  on('session.start', (_, e) => ({ value: { cwd: e.cwd }, cwd: e.cwd }) as never)
  on('command.register', (_, e) => ({ value: { command: e.name } }) as never)
  await $.session.start({ cwd: '/tmp', surface: 'terminal', isInteractive: true })
  await $.command.run({ command: 'speakback', args: '', origin: { kind: 'composer' }, presentation: {} } as never)
  expect(calls).toEqual([])
})

test('the entry is set while speaking and cleared once afterwards', async ($, on) => {
  const calls: (string | undefined)[] = []
  on('ui.status', (_, e) => {
    calls.push(e.text)
    return { value: undefined } as never
  })
  mock.clock(on)
  const current = { value: SPEAKING as unknown }
  stubCli(on, current)
  on('session.start', (_, e) => ({ value: { cwd: e.cwd }, cwd: e.cwd }) as never)
  on('command.register', (_, e) => ({ value: { command: e.name } }) as never)
  await $.session.start({ cwd: '/tmp', surface: 'terminal', isInteractive: true })
  const run = () =>
    $.command.run({ command: 'speakback', args: '', origin: { kind: 'composer' }, presentation: {} } as never)
  await run()
  current.value = { ...SPEAKING, speaking: null }
  await run()
  await run()
  const changes = calls.filter((text, i) => i === 0 || text !== calls[i - 1])
  expect(changes).toEqual(['speakback: speaking 1s/4s', undefined])
})

const WITH_LEVELS = {
  ...SPEAKING,
  speaking: { ...SPEAKING.speaking, levels: [0.2, 0.9, 1, 0.4, 0.1, 0.6, 0.8, 0.3] },
}

for (const surface of ['terminal', 'desktop'] as const) {
  test(`a clip with levels draws the waveform on the terminal only (${surface})`, async ($, on) => {
    on('process.run', (_, e) => {
      const isJson = e.argv.includes('--json')
      return { value: { exitCode: 0, stdout: isJson ? JSON.stringify(WITH_LEVELS) : '', stderr: '', isStdoutTruncated: false, isStderrTruncated: false } } as never
    })
    mock.clock(on)
    on('session.start', (_, e) => ({ value: { cwd: e.cwd }, cwd: e.cwd }) as never)
    on('command.register', (_, e) => ({ value: { command: e.name } }) as never)
    await $.session.start({ cwd: '/tmp', surface: 'terminal', isInteractive: true })
    await $.command.run({ command: 'speakback', args: '', origin: { kind: 'composer' }, presentation: {} } as never)
    const ui = await $.ui.mount({ plugin: 'speakback', surface, component: 'AbovePrompt', props: { hasSurvey: false, bodyColumns: 60 } as never })
    const raster = await ui.find({ type: 'Raster' } as never)
    if (surface === 'terminal') {
      expect(raster).toBeDefined()
      expect(await ui.find({ text: /^┌ speaking "speakback is now live"$/ })).toBeDefined()
    } else {
      expect(raster).toBeUndefined()
      expect(await ui.find({ text: /●○○○○ 1s\/4s$/ })).toBeDefined()
    }
    await ui.unmount()
  })
}

const IDLE = { ...SPEAKING, speaking: null }

async function mountBand($: any, on: any, status: unknown, surface: 'terminal' | 'desktop') {
  stubCli(on, { value: status })
  const clock = mock.clock(on) as unknown as { advance: (ms: number) => Promise<void> }
  on('session.start', (_: unknown, e: { cwd: string }) => ({ value: { cwd: e.cwd }, cwd: e.cwd }) as never)
  on('command.register', (_: unknown, e: { name: string }) => ({ value: { command: e.name } }) as never)
  await $.session.start({ cwd: '/tmp', surface: 'terminal', isInteractive: true })
  await $.command.run({ command: 'speakback', args: '', origin: { kind: 'composer' }, presentation: {} } as never)
  const ui = await $.ui.mount({ plugin: 'speakback', surface, component: 'AbovePrompt', props: { hasSurvey: false, bodyColumns: 60 } as never })
  return { ui, clock }
}

test('an idle unmuted band draws the waveform row on the terminal and animates without the pane', async ($, on) => {
  const blits: string[] = []
  on('ui.blit', (_: unknown, e: { requestId: string }) => {
    blits.push(e.requestId)
    return { value: {} } as never
  })
  const { ui, clock } = await mountBand($, on, IDLE, 'terminal')
  expect(await ui.find({ type: 'Raster' } as never)).toBeDefined()
  expect(await ui.find({ text: /ready$/ })).toBeUndefined()
  expect(await ui.find({ text: /voice/, type: 'Button' } as never)).toBeDefined()
  await clock.advance(300)
  expect(blits.length).toBeGreaterThan(0)
  expect(blits.every(id => id !== 'speakback')).toBe(true)
  await ui.unmount()
})

test('an idle unmuted band shows the ready row on desktop', async ($, on) => {
  const { ui } = await mountBand($, on, IDLE, 'desktop')
  expect(await ui.find({ type: 'Raster' } as never)).toBeUndefined()
  expect(await ui.find({ text: /^─ voice    kokoro · default · 1x · ready$/ })).toBeDefined()
  await ui.unmount()
})

for (const surface of ['terminal', 'desktop'] as const) {
  test(`a muted band in auto draws nothing and stops animating (${surface})`, async ($, on) => {
    let blits = 0
    on('ui.blit', () => {
      blits++
      return { value: {} } as never
    })
    const { ui, clock } = await mountBand($, on, { ...IDLE, muted: true }, surface)
    expect(await ui.find({ type: 'Raster' } as never)).toBeUndefined()
    expect(await ui.find({ text: /muted|ready/ })).toBeUndefined()
    await clock.advance(300)
    expect(blits).toBe(0)
    await ui.unmount()
  })
}

test('a muted band set to on still draws its waveform row on the terminal', async ($, on) => {
  const { ui } = await mountBand($, on, { ...IDLE, muted: true, band: 'on' }, 'terminal')
  expect(await ui.find({ type: 'Raster' } as never)).toBeDefined()
  await ui.unmount()
})

async function pollingBand($: any, on: any, current: { value: unknown }) {
  const polls = { count: 0 }
  on('process.run', (_: unknown, e: { argv: string[] }) => {
    if (e.argv.includes('--json')) polls.count++
    return { value: { exitCode: 0, stdout: JSON.stringify(current.value), stderr: '' } } as never
  })
  const clock = mock.clock(on) as unknown as { advance: (ms: number) => Promise<void> }
  on('session.start', (_: unknown, e: { cwd: string }) => ({ value: { cwd: e.cwd }, cwd: e.cwd }) as never)
  on('command.register', (_: unknown, e: { name: string }) => ({ value: { command: e.name } }) as never)
  await $.session.start({ cwd: '/tmp', surface: 'terminal', isInteractive: true })
  const ui = await $.ui.mount({ plugin: 'speakback', surface: 'terminal', component: 'AbovePrompt', props: { hasSurvey: false, bodyColumns: 60 } as never })
  // Past the 15 s watch that follows session start.
  await clock.advance(20000)
  return { ui, clock, polls }
}

test('a visible band keeps polling while idle, so speech that starts elsewhere shows', async ($, on) => {
  const current = { value: IDLE as unknown }
  const { ui, clock, polls } = await pollingBand($, on, current)
  const before = polls.count
  current.value = WITH_LEVELS
  await clock.advance(5000)
  expect(polls.count).toBeGreaterThan(before)
  expect(await ui.find({ text: /^┌ speaking "speakback is now live"$/ })).toBeDefined()
  await ui.unmount()
})

test('a hidden band stops polling once the watch ends', async ($, on) => {
  const current = { value: { ...IDLE, muted: true } as unknown }
  const { ui, clock, polls } = await pollingBand($, on, current)
  const before = polls.count
  await clock.advance(10000)
  expect(polls.count).toBe(before)
  await ui.unmount()
})
