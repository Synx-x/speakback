export type BandMode = 'auto' | 'on' | 'off'

/** One spoken clip the daemon kept, as `speakback status --json --session` lists it. */
export type Clip = {
  id: string
  session: string
  /** The response it belongs to: every clip spoken between two typed prompts shares it. */
  turn: string
  /** The start of the prompt that began that response. */
  prompt: string
  kind: 'summary' | 'progress' | 'question' | string
  text: string
  voice: string
  duration: number | null
  /** The clip's loudness in 16 values, for its mini wave. Absent from clips kept before it existed. */
  wave?: number[]
  /** The engine that made it, and whether that was a fallback from the one asked for. */
  engine?: string
  fallback?: boolean
  /** Seconds since the epoch when it was made. */
  at: number
  /** True for a whole reply filed as text, made into audio the first time it plays. */
  pending?: boolean
}

export type VoiceStatus = {
  ok: boolean
  down: boolean
  hint: string | null
  queued: number
  engine: string
  speaking: {
    text: string
    elapsed: number
    duration: number | null
    /** Loudness of each 50 ms slice, the loudest scaled to 1. Absent from older daemons. */
    levels?: number[] | null
    /** The kept clip playing, when the daemon keeps a history. */
    id?: string | null
    kind?: string
    /** Each word with its estimated start and end in seconds, for live follow. Absent from older daemons. */
    words?: [string, number, number][]
  } | null
  /** A clip paused part way, until resume plays it on. Absent from older daemons. */
  paused?: { id: string; at: number; text: string } | null
  /** This session's spoken clips, oldest first. Present when status was asked with `--session`. */
  clips?: Clip[]
  /** True while the engine makes the next clip. Absent from older daemons. */
  generating?: boolean
  last: { text: string; at: number } | null
  muted: boolean
  muted_here: boolean
  config_error: string | null
  band: BandMode
  voice: string
  engine_setting: string
  speed: number
  sentences: number
  /** Most characters of a spoken summary. Absent from older CLIs. */
  chars?: number
  /** Whether progress lines are spoken while Claude works. Absent from older CLIs. */
  progress?: boolean
  /** Sentences of each progress line; 0 speaks the whole text. Absent from older CLIs. */
  progress_sentences?: number
  /** Whether questions and their options are read aloud. Absent from older CLIs. */
  questions?: boolean
  /** Whether the pane lights each spoken word and keeps the playing clip in view. Absent from older CLIs. */
  follow?: boolean
  /** Names of the blend profiles in voices.toml. Absent from older CLIs. */
  profiles?: string[]
  /** Voices each plugin engine offers, such as F5's cloned clips. Absent from older CLIs. */
  voices?: Record<string, string[]>
}

/** One control of the settings pane: what it shows and the CLI call it makes. */
export type PanelControl = {
  key: string
  hotkey?: string
  label: string
  value: string
  argv: string[]
}

declare module 'claude-code' {
  interface PluginState {
    speakback: {
      status: Shaped<VoiceStatus | null>
      /** The pane's last action and what the CLI answered. */
      note: Shaped<string>
      /** Which pane sections the person folded shut. */
      folds: Shaped<Record<string, boolean>>
      /** The timeline clip the person picked, or null for the one playing or the newest. */
      selected: Shaped<string | null>
      /** Live follow: the message being spoken, by render id, and the index of its lit word. */
      cursor: Shaped<{ id: string; word: number } | null>
    }
  }
}
