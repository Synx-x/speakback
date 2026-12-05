import { expect, test } from 'claude-code/testing'

import { alignWords, displayText, findBlock, lineWords } from '../hooks/transcript'

test('displayText drops emphasis, backticks, heading marks, link targets and fences', () => {
  const md = '## Done\n\n**Fixed** the `new_film.py` [script](https://x.y).\n```sh\nls\n```'
  expect(displayText(md)).toBe('Done\n\nFixed the new_film.py script.\nls')
  expect(lineWords('a  b\n\nc')).toEqual([['a', 'b'], [], ['c']])
})

test('alignWords maps clip words onto message words, split code names onto one word', () => {
  const message = ['Fixed', 'the', 'new_film.py', 'script.', 'It', 'runs.']
  expect(alignWords(['Fixed', 'the', 'new', 'film', 'py', 'script.', 'It', 'runs.'], message)).toEqual([0, 1, 2, 2, 2, 3, 4, 5])
})

test('a clip word with no match keeps the light where it was', () => {
  expect(alignWords(['Fixed', 'zzz', 'it.'], ['Fixed', 'it.'])).toEqual([0, 0, 1])
  expect(alignWords(['zzz'], ['a'])).toEqual([-1])
})

test('findBlock picks the newest message holding the clip opening', () => {
  const blocks = new Map([
    ['m1', 'Reading the wave code now.'],
    ['m2', 'Live follow lights each spoken word. The rows scroll.'],
    ['m3', 'Something else entirely.'],
  ])
  expect(findBlock(blocks, 'Live follow lights each spoken word.')).toBe('m2')
  expect(findBlock(blocks, 'Not in any message at all here.')).toBeUndefined()
  expect(findBlock(blocks, '')).toBeUndefined()
  blocks.set('m4', 'Live follow lights each spoken word, again.')
  expect(findBlock(blocks, 'Live follow lights each spoken word.')).toBe('m4')
})

test('a repeated word lights each copy in turn', () => {
  expect(alignWords(['the', 'the', 'end.'], ['the', 'the', 'end.'])).toEqual([0, 1, 2])
})
