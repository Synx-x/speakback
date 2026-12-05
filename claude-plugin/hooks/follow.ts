// Live follow: which word of the playing clip is spoken now.

/** One word with its estimated start and end in seconds, as the daemon sends it. */
export type Word = [string, number, number]

/** The word spoken at `elapsed` seconds: the last one started, or -1 before the first. */
export function wordAt(words: readonly Word[], elapsed: number): number {
  let found = -1
  for (let i = 0; i < words.length; i++) {
    if (words[i]![1] > elapsed) break
    found = i
  }
  return found
}
