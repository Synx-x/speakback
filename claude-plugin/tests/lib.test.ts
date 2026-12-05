import { expect, test } from 'claude-code/testing'

import type { VoiceStatus } from '../types'
import { bandRows, bandVisible, commandArgvs, isActive, nextProgressSteps, progressBar, progressLength, statusText } from '../hooks/lib'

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

test('idle and unmuted shows the ready row in auto and on, and nothing when off', async () => {
  expect(bandRows(idle)).toEqual(['─ voice    kokoro · default · 1x · ready'])
  expect(bandRows({ ...idle, band: 'on' })).toEqual(['─ voice    kokoro · default · 1x · ready'])
  expect(bandRows({ ...speaking, band: 'off' })).toEqual([])
})

test('muted hides the band in auto and shows a single muted row when on', async () => {
  expect(bandRows({ ...idle, muted_here: true })).toEqual([])
  expect(bandRows({ ...idle, muted: true })).toEqual([])
  expect(bandRows({ ...idle, muted_here: true, band: 'on' })).toEqual([
    '─ muted    this project · /speakback unmute here',
  ])
  expect(statusText({ ...idle, muted_here: true })).toBe('speakback: muted')
})

test('band visibility follows mute in auto, always in on, never in off, except a down daemon', async () => {
  expect(bandVisible(null)).toBe(false)
  expect(bandVisible(idle)).toBe(true)
  expect(bandVisible({ ...idle, muted: true })).toBe(false)
  expect(bandVisible({ ...idle, muted_here: true })).toBe(false)
  expect(bandVisible({ ...idle, muted: true, band: 'on' })).toBe(true)
  expect(bandVisible({ ...idle, band: 'off' })).toBe(false)
  expect(bandVisible({ ...idle, band: 'off', down: true })).toBe(true)
})

test('with the waveform row, text rows drop what the waveform already shows', async () => {
  const raster = { raster: true }
  expect(bandRows(idle, raster)).toEqual([])
  expect(bandRows({ ...idle, generating: true, queued: 2 }, raster)).toEqual([])
  expect(bandRows({ ...idle, muted: true, band: 'on' }, raster)).toEqual([])
  const withLevels = { ...speaking, speaking: { ...speaking.speaking!, levels: [0.4, 1, 0.6] } }
  expect(bandRows(withLevels, raster)).toEqual([
    '┌ speaking "speakback is now live on this machine…"',
    '│ next     1 queued · type to stop',
    '└ voice    kokoro · default · 1x · 3 sentences',
  ])
  // An older daemon sends no levels, so the waveform row has no clock and the text row keeps it.
  expect(bandRows(speaking, raster)[0]).toBe('┌ speaking "speakback is now live on this machine…"   ●●●○○ 2s/4s')
  expect(bandRows({ ...idle, config_error: 'bad' }, raster)).toEqual([
    '─ config   config.toml is invalid, using defaults · /speakback config',
  ])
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

test('progress and question commands map to CLI calls', async () => {
  expect(commandArgvs('progress whole')).toEqual([['config', 'set', 'progress_sentences', '0']])
  expect(commandArgvs('progress 2')).toEqual([['config', 'set', 'progress_sentences', '2']])
  expect(commandArgvs('progress off')).toEqual([['config', 'set', 'progress', 'false']])
  expect(commandArgvs('questions off')).toEqual([['config', 'set', 'questions', 'false']])
  expect(commandArgvs('progress soon')).toBeUndefined()
  expect(commandArgvs('questions')).toBeUndefined()
})

test('the progress length key steps first sentence, 2, 3, whole text, then around', async () => {
  expect([1, 2, 3, 0].map(n => nextProgressSteps(n))).toEqual(['2', '3', '0', '1'])
  expect(nextProgressSteps(undefined)).toBe('2')
  expect([1, 2, 0].map(progressLength)).toEqual(['first sentence', '2 sentences', 'whole text'])
})
