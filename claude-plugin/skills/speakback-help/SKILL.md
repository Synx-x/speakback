---
name: speakback-help
description: Use when the user asks to mute or unmute spoken replies, change the voice, engine, speed or spoken length, check why Claude is not speaking, or repair the speakback install.
---

# speakback

speakback speaks progress lines while Claude works, then a short summary of each reply, through a local daemon. The `/speakback` command and the `speakback` shell command change its settings and check its health.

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
| Turn progress lines off or on | `speakback config set progress false` or `true` |
| Speak more of each progress line | `speakback config set progress_sentences 2`, or `0` for the whole text |
| Read questions and options aloud | `speakback config set questions true` or `false` |
| Light each spoken word in the chat | `speakback config set follow true` or `false`, or `u` in the pane |
| Change the rate | `speakback config set speed 1.2` |
| Show or hide the band | `speakback config set band auto` (while unmuted), `on` (always) or `off` (never) |

`speakback config` with no arguments prints every setting.

The settings pane edits all of them live: run `/speakback panel`, or focus the band with `ctrl+x tab` and press `v`. In the pane, `m` mutes, `p` toggles progress lines, `l` steps the progress length, `q` toggles question reading, `u` toggles live follow, `b` cycles the band, `e` switches engine, `s` and `f` change speed, `1` to `5` set sentences, `t` plays a test line, `h` pauses and resumes, `x` stops speech and `d` runs doctor. The field takes any voice or blend.

The pane's timeline lists this chat's spoken clips by response. `j` and `k` pick a clip, Enter or `c` plays from it through the rest of the chat, `a` plays it alone, `w` makes it again with the current voice and `z` removes it. A `full` entry is the whole reply, made into audio the first time it plays. From a shell, `speakback history`, `play ID [--follow]`, `pause`, `resume`, `regen ID` and `forget ID` do the same. A clip marked with an engine name was made by a fallback engine, not the voice that was asked for: check the F5 server with `journalctl --user -u f5-tts-server`.

## When nothing is spoken

1. Run `speakback doctor`. Each `FAIL` line names the problem.
2. Run `speakback repair` to fix what it can. Repair never deletes models or voices.
3. Check `speakback status`. The daemon starts with the next Claude Code session when it is not running.
4. Check `speakback config get muted` and `speakback config get muted_projects`.

## Limits

speakback speaks the reply text. It does not remove secrets from speech. Never turn on speech for a session that prints secrets.
