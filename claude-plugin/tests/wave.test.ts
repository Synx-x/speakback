import { expect, test } from 'claude-code/testing'

import type { VoiceStatus } from '../types'
import { idleRow, PREFIX, stateRow, type Cells } from '../hooks/wave'

const idle: VoiceStatus = {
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
  voice: 'af_heart',
  engine_setting: 'kokoro',
  speed: 1,
  sentences: 3,
}

const WAVE = /[▁▂▃]/

function text(cells: Cells): string {
  let out = ''
  for (let i = 0; i < cells.length; i += 3) out += String.fromCodePoint(cells[i] ?? 32)
  return out.trimEnd()
}

test('the idle row draws the dot, a wave across the band, and the voice', async () => {
  const row = text(idleRow(idle, 1.5, 0, 60))
  expect(row.startsWith('─ ◉ ready')).toBe(true)
  expect(row.endsWith('   kokoro · af_heart · 1x')).toBe(true)
  const wave = row.slice(PREFIX, row.length - '   kokoro · af_heart · 1x'.length)
  expect(wave.length).toBeGreaterThan(16)
  expect([...wave].every(ch => WAVE.test(ch))).toBe(true)
})

test('the idle wave moves between frames and stays low', async () => {
  const a = text(idleRow(idle, 1.5, 0, 60))
  const b = text(idleRow(idle, 1.9, 0, 60))
  expect(a).not.toBe(b)
  expect(/[▄▅▆▇█]/.test(a + b)).toBe(false)
})

test('the last line joins the idle row for 30 s only when the wave keeps room', async () => {
  const last = { text: 'hello there', at: 100 }
  expect(text(idleRow({ ...idle, last }, 1.5, 110, 80)).endsWith('"hello there"')).toBe(true)
  expect(text(idleRow({ ...idle, last }, 1.5, 140, 80)).includes('hello there')).toBe(false)
  expect(text(idleRow({ ...idle, last }, 1.5, 110, 50)).includes('hello there')).toBe(false)
})

test('an idle, unmuted voice gets the idle wave from stateRow', async () => {
  expect(WAVE.test(text(stateRow(idle, 1500, 0, 60)).slice(PREFIX))).toBe(true)
  expect(text(stateRow({ ...idle, muted: true }, 1500, 0, 60))).toBe('─ ○ muted everywhere')
})
