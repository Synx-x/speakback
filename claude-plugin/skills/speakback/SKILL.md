---
name: speakback
description: Use when the user asks to mute or unmute spoken replies, change the voice, engine, speed or spoken length, check why Claude is not speaking, or repair the speakback install.
---

# speakback

speakback speaks a short summary of each reply through a local daemon. The `/speakback` command and the `speakback` shell command change its settings and check its health.

## Settings

Run these in a shell, or as `/speakback ...` inside Claude Code. A change applies to the next reply.

| Goal | Command |
| --- | --- |
| Mute everywhere | `speakback mute` |
| Mute this project only | `speakback mute --here` |
| Turn speech back on | `speakback unmute` or `speakback unmute --here` |
| Pick a voice | `speakback config set voice <name>` |
| Blend Kokoro voices | `speakback config set voice af_bella:0.5,af_heart:0.5`, or a profile name from `~/.config/speakback/voices.toml` |
| Pick an engine | `speakback config set engine kokoro` or `f5` |
| Speak fewer or more sentences | `speakback config set sentences 2` |
| Change the rate | `speakback config set speed 1.2` |
| Show or hide the band | `speakback config set band auto` or `on` or `off` |

`speakback config` with no arguments prints every setting.

## When nothing is spoken

1. Run `speakback doctor`. Each `FAIL` line names the problem.
2. Run `speakback repair` to fix what it can. Repair never deletes models or voices.
3. Check `speakback status`. The daemon starts with the next Claude Code session when it is not running.
4. Check `speakback config get muted` and `speakback config get muted_projects`.

## Limits

speakback speaks the reply text. It does not remove secrets from speech. Never turn on speech for a session that prints secrets.
