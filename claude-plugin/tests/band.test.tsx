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
