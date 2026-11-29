# Changelog

All notable changes to speakback are listed here, newest first. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Versions below 1.0.0 may still change their public commands.

## [Unreleased]

### Added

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

[Unreleased]: https://github.com/Synx-x/speakback/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/Synx-x/speakback/releases/tag/v0.1.0
