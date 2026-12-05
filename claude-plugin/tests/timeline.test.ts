import { expect, test } from 'claude-code/testing'

import type { Clip } from '../types'
import { ago, miniWave, moreLabel, railClip, railTurn, SELECTED_BG, selectedClip, stepClip, textWidth, timelineRows, timelineWindow } from '../hooks/lib'

function clip(id: string, turn: string, extra: Partial<Clip> = {}): Clip {
  return { id, session: 's1', turn, prompt: `prompt ${turn}`, kind: 'summary', text: `text ${id}`, voice: 'af_heart', duration: 2.5, at: 1000, ...extra }
}

const CLIPS = [clip('a', 't1'), clip('b', 't1', { kind: 'progress' }), clip('c', 't2'), clip('d', 't3')]

test('the rail runs prompt, stem, clips per response, a stem between, and closes on the last clip', async () => {
  const rows = timelineRows(CLIPS)
  const shape = rows.map(r => (r.kind === 'turn' ? `◆${r.turn}:${r.count}` : r.kind === 'gap' ? '│' : `${r.last ? '╰' : '├'}${r.clip.id}`))
  expect(shape).toEqual(['◆t1:2', '│', '├a', '├b', '│', '◆t2:1', '│', '├c', '│', '◆t3:1', '│', '╰d'])
})

test('the selection falls back to the clip playing, then paused, then the newest', async () => {
  const base = { speaking: null, paused: null } as never
  expect(selectedClip(CLIPS, 'b', base)?.id).toBe('b')
  expect(selectedClip(CLIPS, 'gone', { speaking: { id: 'c' }, paused: null } as never)?.id).toBe('c')
  expect(selectedClip(CLIPS, null, { speaking: null, paused: { id: 'a' } } as never)?.id).toBe('a')
  expect(selectedClip(CLIPS, null, base)?.id).toBe('d')
  expect(selectedClip([], null, base)).toBeUndefined()
})

test('stepping holds at both ends', async () => {
  expect(stepClip(CLIPS, 'a', -1)?.id).toBe('a')
  expect(stepClip(CLIPS, 'a', 1)?.id).toBe('b')
  expect(stepClip(CLIPS, 'd', 1)?.id).toBe('d')
  expect(stepClip(CLIPS, undefined, -1)?.id).toBe('c')
})

test('a long timeline shows a window around the selection and says what lies beyond it', async () => {
  const many = Array.from({ length: 30 }, (_, i) => clip(`c${i}`, `t${Math.floor(i / 3)}`))
  const rows = timelineRows(many)
  const win = timelineWindow(rows, 'c15', 14)
  expect(win.rows.length).toBe(14)
  expect(win.rows.some(r => r.kind === 'clip' && r.clip.id === 'c15')).toBe(true)
  expect(win.above.clips + win.below.clips + win.rows.filter(r => r.kind === 'clip').length).toBe(30)
  expect(win.rows[0]?.kind).toBe('turn')
  expect(moreLabel(win.above, 'earlier')).toMatch(/^\d+ earlier responses$/)
  expect(moreLabel({ clips: 1, responses: 0 }, 'later')).toBe('1 later clip')
  expect(moreLabel({ clips: 0, responses: 0 }, 'later')).toBe('')
  expect(timelineWindow(rows, 'c0', 14).above.clips).toBe(0)
})

test('a clip row draws its branch, node, kind, filled mini wave, length and text at full width', async () => {
  const c = clip('a', 't1', { text: 'x'.repeat(200), wave: [0, 0.2, 0.4, 0.6, 0.8, 1, 1, 0.8, 0.6, 0.4, 0.2, 0, 0, 0.2, 0.4, 0.6] })
  const row = railClip(c, { mark: 'playing', last: false, played: 0.5, isSelected: true }, 56)
  const text = row.map(sp => sp.t).join('')
  expect(text.startsWith(' ├─▶ reply    ')).toBe(true)
  expect(textWidth(row)).toBe(56)
  expect(text.includes('2.5s')).toBe(true)
  expect(row.every(sp => sp.bg === SELECTED_BG)).toBe(true)
  const wave = miniWave(c.wave)
  expect(wave.length).toBe(8)
  expect(row.find(sp => sp.t === wave.slice(0, 4))?.color).toBe('#d77757')
  const plain = railClip({ ...c, fallback: true, engine: 'kokoro' }, { mark: '', last: true, played: 0, isSelected: false }, 56)
  expect(plain.map(sp => sp.t).join('').startsWith(' ╰─○')).toBe(true)
  expect(plain.some(sp => sp.t === 'kokoro ')).toBe(true)
  expect(plain.some(sp => sp.bg)).toBe(false)
  expect(miniWave(undefined)).toBe('▁▁▁▁▁▁▁▁')
})

test('a response row reads diamond, prompt, dotted leader, age', async () => {
  const ln = railTurn({ kind: 'turn', turn: 't1', prompt: 'fix the band', count: 2, at: 1000 }, 1_000_000 + 300_000, 50)
  const text = ln.map(sp => sp.t).join('')
  expect(text.startsWith(' ◆ fix the band ·')).toBe(true)
  expect(text.endsWith(' 5m ago')).toBe(true)
  expect(textWidth(ln)).toBe(50)
  expect(ago(10_000, 9)).toBe('now')
})
