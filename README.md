# speakback

speakback makes a Claude Code session speak a short summary of each reply. It runs on Linux and needs no GPU. Speech stops as soon as you type the next prompt.

The core ships one engine, Kokoro on CPU. Plugins add more engines and voices. The `speakback-f5` plugin adds voice cloning with F5-TTS on an NVIDIA GPU.

## Requirements

- Linux with systemd user services.
- [uv](https://docs.astral.sh/uv/) and Python 3.12 or newer.
- `mpv` for playback.
- About 400 MB of disk for the Kokoro model and voices.

## Install

```bash
uv tool install git+https://github.com/Synx-x/speakback
speakback install
```

`speakback install` runs these steps. Each step is safe to run again.

1. It checks for `mpv`, `systemctl` and `speakback` on `PATH`.
2. It downloads the Kokoro model and voices and verifies their SHA-256 checksums.
3. It writes the systemd user unit `speakback.service`.
4. It backs up `~/.claude/settings.json`, then adds five hooks. Your other settings and hooks stay as they are.
5. It starts the daemon and speaks a test sentence.

Open a new Claude Code session. The next reply is spoken.

## How it works

Five Claude Code hooks drive one daemon over a Unix socket.

| Hook | What speakback does |
| --- | --- |
| `SessionStart` | Starts the daemon when it is not running. |
| `PostToolUse` | Speaks the first sentence of each new line Claude writes between tools. At most two such lines wait at once, so speech keeps pace. |
| `Stop` | Speaks up to three whole sentences of the reply, at most 320 characters, and skips the sentences already spoken. |
| `UserPromptSubmit` | Stops speech when you type a new prompt. Task notices and hook feedback do not stop it. |
| `SessionEnd` | Lets the daemon exit two minutes after the last session ends. |

The spoken summary leaves out code blocks, tables, links and URLs. The spoken summary reads a short code span such as `cli.py` as words. The spoken summary drops a long code span. The spoken summary never delays Claude, because every hook exits at once.

```mermaid
flowchart LR
    C[Claude Code] -->|hook JSON on stdin| H[speakback hook]
    H -->|speak, stop, session| S[(Unix socket)]
    S --> D[Daemon]
    D --> E[Engine: Kokoro or plugin]
    E --> W[WAV file]
    W --> P[mpv]
    M[Claude Code mod] -->|status --json| D
    CFG[(config.toml)] --> H
    CFG --> D
```

### Repository map

```text
.
├── src/speakback/          the package: CLI, hooks, daemon, checks
│   └── engines/            the Engine interface and the Kokoro CPU engine
├── claude-plugin/          the Claude Code mod: band, status entry, /speakback, skill
├── plugins/speakback-f5/   the F5 voice cloning plugin, a separate package
├── tests/                  core tests, with real hook payloads in fixtures/
├── scripts/                clean-room.sh, an install test in a throwaway home
├── .claude-plugin/         the marketplace entry for the mod
├── .github/workflows/      CI: tests and the clean-room install
├── CHANGELOG.md            what changed in each release
└── LICENSE                 MIT
```

## Commands

| Command | What it does |
| --- | --- |
| `speakback install` | Installs or completes the setup, then speaks a test sentence. |
| `speakback doctor` | Checks each part and prints `ok` or `FAIL`. It changes nothing. |
| `speakback repair` | Fixes each failed check it can fix, then checks again. |
| `speakback status` | Shows whether the daemon runs and how much speech is queued. |
| `speakback run` | Runs the daemon in the foreground, for debugging. |
| `speakback uninstall` | Removes the hooks and the unit. Models and voices stay. |
| `speakback history [--session ID]` | Lists the spoken clips the daemon kept. |
| `speakback play ID [--follow] [--at S]` | Plays a kept clip again. `--follow` goes on through every later clip of that session. |
| `speakback pause` / `resume` | Pauses speech where it is, then plays on from there. |
| `speakback regen ID` | Makes a kept clip again with the current voice, then plays it. |
| `speakback forget ID` | Removes a kept clip. |
| `speakback watch [--session ID] [--herdr]` | Shows one chat's speech and timeline in a terminal. `--herdr` takes the chat of the herdr pane it opens over. |

`repair` never deletes models or voices. It refuses to edit a `settings.json` that is not valid JSON, and says why.

## Voice band and /speakback

The `claude-plugin/` folder is a Claude Code mod. The mod draws a band above the prompt while speech plays, and a short entry in the status line. The mod also adds the `/speakback` command. Install it inside Claude Code:

```text
/plugin install speakback --marketplace Synx-x/speakback
```

The band shows unless you mute speech, in the same style as other bands. On the terminal, the band's top row shows the voice state. The band draws a breathing dot over a low drifting wave at rest and a ripple while the engine makes audio. The band draws a live waveform while speech plays and a red line when the daemon is down. During speech, the band adds text rows for the reply and the queue:

```text
┌ speaking "speakback is now live on this machine…"   ●●●○○ 2s/4s
│ next     1 queued · type to stop
└ voice    kokoro · af_heart · 1x · 3 sentences
```

| Command | What it does |
| --- | --- |
| `/speakback` | Shows whether the daemon runs. |
| `/speakback panel` | Opens the settings pane. The band's `v: voice` button opens it too: press `ctrl+x tab` to focus the band, then `v`. |
| `/speakback mute [here]` | Mutes speech everywhere, or only in this project. |
| `/speakback unmute [here]` | Turns speech back on. |
| `/speakback voice <name>` | Picks a voice for the current engine. |
| `/speakback engine kokoro\|f5` | Picks the engine. |
| `/speakback length <sentences> [chars]` | Sets how much of each reply is spoken. |
| `/speakback speed <0.5-2.0>` | Sets the speaking rate. |
| `/speakback band auto\|on\|off` | Shows the band while unmuted, always, or never. A down daemon shows in every mode. |
| `/speakback doctor` / `repair` | Checks the install, or fixes it. |

### Timeline

The pane's timeline lists every clip this chat spoke. Clips are grouped under the prompt that started each response, on a rail:

```text
 ◆ fix the idle waveform ························ 2m ago
 │
 ├─○ working  ▁▁▄▅▆▆▁▃   1.2s  Reading the wave code.
 ├─● reply    ▁▅▆▅▅▅▂▂   2.6s  The idle row now draws a…
 │
 ◆ add a timeline to the pane ··················· 1m ago
 │
 ╰─▶ reply    ▁▂▄▄▃▅▅▃   1.6s  The pane has a timeline …
```

Each clip shows its kind, a waveform of its audio, its length and its text. `▶` marks the clip playing, and its waveform fills orange as it plays. `⏸` marks a paused clip, and `●` the picked one. A clip that a fallback engine made names that engine, because it is not in the voice you asked for.

Press `j` and `k` to pick a clip. Press Enter or `c` to play from that clip through the rest of the chat. Press `a` to play only that clip, `w` to make it again with the current voice, and `z` to remove it. `h` pauses and resumes. The daemon keeps the last 300 clips in `~/.cache/speakback/history/`.

Each response also gets a `full` entry: the whole reply, not only the summary spoken live. A full entry is text until you first play it, and then the daemon makes and keeps its audio, with the voice and engine set when the reply came. Playing from a full entry goes on through the later full entries, and playing from a live clip goes on through the later live clips.

### Live follow

With live follow on, the reply being spoken lights each word in the chat itself, as the voice reads it. Words still to come are dimmed. Each clip that starts playing also becomes the timeline's selection, and pressing play from the timeline scrolls the chat to that reply. Claude Code scrolls the chat for a mod only while it answers a press, so follow cannot scroll the chat by itself as speech goes on. Word times are estimated from syllables, pauses at punctuation and the clip's quiet ends, because the engines give no timestamps. Press `u` in the pane, or run `speakback config set follow false`, to turn it off.

### herdr

The `herdr-plugin/` folder adds a speakback watcher to herdr. Press `prefix+s` and a popup opens over the focused pane, with the clip playing and that chat's timeline. The daemon also badges the pane whose chat is speaking. See `herdr-plugin/README.md` to install it.

The same settings live in `~/.config/speakback/config.toml`. The `speakback config`, `speakback mute` and `speakback unmute` commands edit them from a shell. A change applies to the next reply.

### Voice blends

Kokoro mixes stock voices by weight. Set the voice to an inline blend:

```
speakback config set voice af_bella:0.5,af_heart:0.25,af_nicole:0.25
```

Or name the blend in `~/.config/speakback/voices.toml` and set the voice to that name:

```toml
[crisp_warm_blend]
af_bella = 0.5
af_heart = 0.25
af_nicole = 0.25
```

speakback scales the weights to sum to 1, so any positive numbers work. When a blend names an unknown voice, Kokoro refuses it, the daemon log names the voice, and that reply stays silent.

## Plugins

An engine plugin registers a class in the `speakback.engines` entry-point group. The class has a `name`, an `available()` method that returns `(ok, reason)`, and `synthesize(text, voice)`, which returns a WAV path. When a plugin engine is unavailable, speakback falls back to Kokoro.

A voice pack registers a function in `speakback.voices`. The function returns `{engine_name: [voice, ...]}`.

### F5 voice cloning

`plugins/speakback-f5` clones a voice from a 5 to 10 second clip. It needs an NVIDIA GPU with at least 4 GB of memory.

```bash
uv tool install --with "speakback-f5[server] @ git+https://github.com/Synx-x/speakback#subdirectory=plugins/speakback-f5" \
    git+https://github.com/Synx-x/speakback
```

Put each voice in `~/.local/share/speakback/voices` as a pair of files with one name: `<name>.wav` and `<name>.txt`. The text file holds the exact words of the clip. Only clone a voice you have permission to use.

Start the F5 server with `speakback-f5-server`. Then select the engine for the daemon:

```bash
systemctl --user edit speakback.service    # add: [Service] Environment=SPEAKBACK_ENGINE=f5
systemctl --user restart speakback.service
```

## Environment variables

Every variable is optional. `.env.example` lists them with their defaults.

| Variable | Effect |
| --- | --- |
| `SPEAKBACK_ENGINE` | Sets the engine the daemon starts with, `kokoro` or a plugin engine such as `f5`. |
| `SPEAKBACK_VOICES` | Sets the folder of cloned voices for the F5 plugin. |
| `XDG_DATA_HOME` | Sets the base folder for downloaded models. |
| `XDG_CONFIG_HOME` | Sets the base folder for `config.toml`. |
| `XDG_RUNTIME_DIR` | Sets the folder for the daemon socket and temporary audio. |

## Limitations

- Linux with systemd user services is the only supported platform.
- speakback speaks the reply text. It does not filter secrets out of speech.
- A table without outer pipes, or an unclosed code fence, is spoken as text.
- Headless `claude -p` runs also trigger speech.
- The public commands may change before 1.0.0.

## Troubleshooting

Run `speakback doctor` first. Each `FAIL` line names the fix. The daemon log is in `journalctl --user -u speakback`.

## License

MIT.
