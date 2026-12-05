// Live follow in the transcript: find the assistant message a clip was made from, and map
// each spoken word of the clip onto a word of that message, so its drawing can light it.

/** A word's letters and digits, lower case: the form a clip word and a message word meet in. */
export function norm(word: string): string {
  return word.toLowerCase().replace(/[^a-z0-9]+/g, '')
}

/**
 * A message's markdown as follow draws it: lines kept, emphasis, backticks, heading marks
 * and link targets dropped, so the words read as the clip spoke them.
 */
export function displayText(markdown: string): string {
  return markdown
    .split('\n')
    .filter(line => !/^\s*```/.test(line))
    .map(line =>
      line
        .replace(/^\s{0,3}#{1,6}\s+/, '')
        .replace(/!\[[^\]]*\]\([^)]*\)/g, '')
        .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')
        .replace(/\*\*|__|`/g, ''),
    )
    .join('\n')
}

/** The words of each line, whitespace dropped. */
export function lineWords(display: string): string[][] {
  return display.split('\n').map(line => line.split(/\s+/).filter(Boolean))
}

/**
 * For each clip word, the index of the message word it was read from, in reading order.
 * A clip word with no match keeps the last matched index, so the light never jumps back.
 * The cleaner splits `a_b.py` into `a b py`: those parts all map to the one message word.
 */
export function alignWords(clipWords: readonly string[], messageWords: readonly string[], reach = 8): number[] {
  const keys = messageWords.map(norm)
  const out: number[] = []
  let at = 0
  let last = -1
  for (const word of clipWords) {
    const want = norm(word)
    let found = -1
    if (want) {
      for (let i = at; i < Math.min(keys.length, at + reach); i++) {
        if (keys[i] === want || (keys[i]!.length > want.length && keys[i]!.includes(want))) {
          found = i
          break
        }
      }
    }
    if (found >= 0) {
      last = found
      // A whole-word match moves on. A part of a longer word may match that word again.
      at = keys[found] === want ? found + 1 : found
    }
    out.push(last)
  }
  return out
}

/** How many of a clip's first words must appear in a message for the clip to belong to it. */
const PROBE_WORDS = 6

/**
 * The message a clip was read from: the newest one holding the clip's first words in order.
 * `blocks` maps a message's render id to its display text, oldest first.
 */
export function findBlock(blocks: ReadonlyMap<string, string>, clipText: string): string | undefined {
  const probe = clipText.split(/\s+/).map(norm).filter(Boolean).slice(0, PROBE_WORDS).join(' ')
  if (!probe) return undefined
  let found: string | undefined
  for (const [id, display] of blocks) {
    const words = display.split(/\s+/).map(norm).filter(Boolean).join(' ')
    if (` ${words} `.includes(` ${probe} `)) found = id
  }
  return found
}
