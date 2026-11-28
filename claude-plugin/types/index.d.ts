export type BandMode = 'auto' | 'on' | 'off'

export type VoiceStatus = {
  ok: boolean
  down: boolean
  hint: string | null
  queued: number
  engine: string
  speaking: { text: string; elapsed: number; duration: number | null } | null
  last: { text: string; at: number } | null
  muted: boolean
  muted_here: boolean
  config_error: string | null
  band: BandMode
  voice: string
  engine_setting: string
  speed: number
  sentences: number
}

declare module 'claude-code' {
  interface PluginState {
    speakback: { status: Shaped<VoiceStatus | null> }
  }
}
