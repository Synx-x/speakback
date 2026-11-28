import { expect, test } from 'claude-code/testing'

import type { VoiceStatus } from '../types'
import { bandRows, commandArgvs, isActive, progressBar, statusText } from '../hooks/lib'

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
  band: 'auto',
  voice: 'default',
  engine_setting: 'kokoro',
  speed: 1,
  sentences: 3,
}

const speaking: VoiceStatus = {
  ...idle,
  queued: 1,
  speaking: { text: 'speakback is now live on this machine…', elapsed: 2, duration: 4 },
}

test('progress bar fills by elapsed share', async () => {
  expect(progressBar(2, 4)).toBe('●●●○○')
  expect(progressBar(0, 4)).toBe('○○○○○')
  expect(progressBar(9, 4)).toBe('●●●●●')
  expect(progressBar(1, null)).toBe('')
})

test('speaking shows the kit-style rows with progress, queue and voice', async () => {
  expect(bandRows(speaking)).toEqual([
    '┌ speaking "speakback is now live on this machine…"   ●●●○○ 2s/4s',
    '│ next     1 queued · type to stop',
    '└ voice    kokoro · default · 1x · 3 sentences',
  ])
})

test('idle and healthy hides the band in auto and shows one row when on', async () => {
  expect(bandRows(idle)).toEqual([])
  expect(bandRows({ ...idle, band: 'on' })).toEqual(['─ voice    kokoro · default · 1x · ready'])
  expect(bandRows({ ...speaking, band: 'off' })).toEqual([])
})

test('muted here shows a single muted row', async () => {
  expect(bandRows({ ...idle, muted_here: true })).toEqual([
    '─ muted    this project · /speakback unmute here',
  ])
  expect(statusText({ ...idle, muted_here: true })).toBe('speakback: muted')
})

test('down shows health and fix rows even when the band is off', async () => {
  const down: VoiceStatus = { ...idle, ok: false, down: true, hint: 'daemon not answering', band: 'off' }
  expect(bandRows(down)).toEqual([
    '┌ health   daemon not answering',
    '└ fix      /speakback repair',
  ])
  expect(statusText(down)).toBe('speakback: down')
})

test('status text reports progress while speaking and nothing when idle', async () => {
  expect(statusText(speaking)).toBe('speakback: speaking 2s/4s')
  expect(statusText(idle)).toBeUndefined()
  expect(statusText(null)).toBeUndefined()
})

test('active only while speech plays or queues', async () => {
  expect(isActive(speaking)).toBe(true)
  expect(isActive({ ...idle, queued: 2 })).toBe(true)
  expect(isActive(idle)).toBe(false)
  expect(isActive({ ...speaking, down: true })).toBe(false)
})

test('command arguments map to CLI calls', async () => {
  expect(commandArgvs('')).toEqual([['status']])
  expect(commandArgvs('mute here')).toEqual([['mute', '--here']])
  expect(commandArgvs('unmute')).toEqual([['unmute']])
  expect(commandArgvs('voice am_adam')).toEqual([['config', 'set', 'voice', 'am_adam']])
  expect(commandArgvs('engine f5')).toEqual([['config', 'set', 'engine', 'f5']])
  expect(commandArgvs('length 2 200')).toEqual([
    ['config', 'set', 'sentences', '2'],
    ['config', 'set', 'chars', '200'],
  ])
  expect(commandArgvs('speed 1.2')).toEqual([['config', 'set', 'speed', '1.2']])
  expect(commandArgvs('band on')).toEqual([['config', 'set', 'band', 'on']])
  expect(commandArgvs('doctor')).toEqual([['doctor']])
  expect(commandArgvs('repair')).toEqual([['repair']])
  expect(commandArgvs('dance')).toBeUndefined()
  expect(commandArgvs('voice')).toBeUndefined()
})
