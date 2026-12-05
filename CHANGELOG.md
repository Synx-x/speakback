# Changelog

All notable changes to speakback are listed here, newest first. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Versions below 1.0.0 may still change their public commands.

## [Unreleased]

## [0.2.0] - 2026-12-05

### Fixed

- The F5 plugin is now 0.1.1, carrying the server fix below. Reinstall it with `uv pip install -e plugins/speakback-f5`, then restart the F5 server.
- The F5 server runs a long reply's chunks one at a time and clears its text cache before each request. Chunks that ran in parallel overwrote one cache, and one crash then failed every later F5 request, so speech fell back to Kokoro's default voice until the model unloaded.
- F5 speech has a waveform. Its float WAVs are now read for loudness, where only 16-bit PCM was read before.
- A request that fell back to Kokoro no longer pins that engine for the daemon's life. Start the F5 server late and the next request uses F5.

### Changed

- The band stays visible unless you mute speech. Its terminal row shows the voice state: idle, preparing, speaking or down. `band auto` now hides the band only on mute, and `band on` keeps it on mute too. The band's waveform animates without the settings pane open. A visible band polls the daemon every 2 seconds, so speech that starts mid-turn or from `speakback say` shows too.
- A settings pane edits every setting live and shows what is speaking. Open it with `/speakback panel`, or with the band's `v: voice` button. The help skill is now `speakback-help`, so `/speakback` always reaches the command. `speakback say` and `speakback stop` back its test and stop buttons.
- speakback speaks while Claude works. A new `PostToolUse` hook speaks the first sentence of each line Claude writes between tools, and the summary skips what was already said. `speakback config set progress false` turns it off. Run `speakback repair` to add the hook.
- A summary ends on a whole sentence instead of a cut word.
- Task notices and hook feedback no longer stop speech. Only a typed prompt does.
- The status carries `levels` (loudness per 50 ms) while speaking and `generating` while the engine works.

### Added

- Live follow. The reply being spoken lights each word in the chat as the voice reads it, the timeline selection moves to each clip that starts, and playing from the timeline scrolls the chat to that reply. `u` in the pane or `speakback config set follow false` turns it off. The status carries `words`, each word with its estimated start and end.
- The timeline keeps every response whole. Beside the summary spoken live, the Stop hook files the full reply as a `full` entry, made into audio the first time it plays. Follow playback stays on the track it starts on. The daemon takes a new `keep` command.
- A herdr add-on in `herdr-plugin/`. `prefix+s` opens `speakback watch` in a popup over the focused pane: the clip playing as a wave and the chat's timeline, with the pane's keys. The daemon badges the herdr pane whose chat is speaking with a `$speakback` sidebar token, such as `▶ 3.1s/6.0s`.
- A timeline in the pane. Every clip this chat spoke sits on a rail under the prompt that started its response, with a waveform of its audio. Pick a clip to play from it through the rest of the chat, play it alone, make it again with the current voice, or remove it. Speech pauses and resumes where it stopped. The daemon keeps the last 300 clips in `~/.cache/speakback/history/`, and records the engine and voice that made each one. New commands: `speakback history`, `play`, `pause`, `resume`, `regen` and `forget`.
- Questions are read aloud. A `PreToolUse` hook for `AskUserQuestion` speaks the question and its numbered options, and `PostToolUse` reads back the answer. `speakback config set questions false` turns it off. Run `speakback repair` to add the hook. The engine draws the dialog itself and gives plugins no hover event, so the options are read when the dialog opens, not as the highlight moves.
- Progress length. `speakback config set progress_sentences N` speaks N sentences of each progress line, and `0` speaks the whole text. The pane steps through first sentence, 2, 3 and whole text with `l`, and `q` toggles question reading.
- The pane draws the waveform in every state: the live wave while speaking, a ripple while the engine makes audio, a breathing dot over a low drifting wave at rest, and a flat line when muted or down.
- The status lists the voices each plugin engine offers, so the pane shows F5's cloned clips (such as `maria_clone`) when the engine is `f5`.
- Kokoro voice blends. The voice setting takes an inline blend such as `af_bella:0.5,af_heart:0.5`, or a profile name from `~/.config/speakback/voices.toml`. Weights are scaled to sum to 1.

## [0.1.0] - 2026-11-28

First release. speakback makes a Claude Code session speak a short summary of each reply.

### Added

- The `speakback` command with `install`, `repair`, `doctor`, `status`, `run` and `uninstall`.
- Four Claude Code hooks: `SessionStart` starts the daemon, `Stop` speaks, `UserPromptSubmit` stops speech, and `SessionEnd` lets the daemon exit.
- A daemon that exits two minutes after the last Claude Code process ends, even when a session crashed without a `SessionEnd`.
- Kokoro on CPU as the default engine, with checksum-verified model downloads.
- `speakback-f5`, a plugin that clones a voice with F5-TTS on an NVIDIA GPU with at least 4 GB.
- Live settings in `~/.config/speakback/config.toml`, edited with `speakback config`, `mute` and `unmute`. A change applies to the next reply.
- A Claude Code mod in `claude-plugin/` with a voice band above the prompt, a status line entry, the `/speakback` command and a skill that explains the settings.
- `speakback status --json` for tools that draw status.

[Unreleased]: https://github.com/Synx-x/speakback/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/Synx-x/speakback/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/Synx-x/speakback/releases/tag/v0.1.0
