export type BandMode = 'auto' | 'on' | 'off'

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
  } | null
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
  /** Names of the blend profiles in voices.toml. Absent from older CLIs. */
  profiles?: string[]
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
    }
  }
}
