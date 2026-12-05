import { expect, test } from 'claude-code/testing'

import { wordAt, type Word } from '../hooks/follow'

const words: Word[] = [['The', 0, 0.2], ['quick', 0.3, 0.6], ['fox.', 0.7, 1.0]]

test('wordAt finds the last word started', () => {
  expect(wordAt(words, -1)).toBe(-1)
  expect(wordAt(words, 0.25)).toBe(0)
  expect(wordAt(words, 0.65)).toBe(1)
  expect(wordAt(words, 99)).toBe(2)
  expect(wordAt([], 1)).toBe(-1)
})
