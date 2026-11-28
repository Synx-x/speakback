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
4. It backs up `~/.claude/settings.json`, then adds four hooks. Your other settings and hooks stay as they are.
5. It starts the daemon and speaks a test sentence.

Open a new Claude Code session. The next reply is spoken.

## How it works

Four Claude Code hooks drive one daemon over a Unix socket.

| Hook | What speakback does |
| --- | --- |
| `SessionStart` | Starts the daemon when it is not running. |
| `Stop` | Speaks up to three sentences of the reply, at most 320 characters. |
| `UserPromptSubmit` | Stops speech when you send a new prompt. |
| `SessionEnd` | Lets the daemon exit two minutes after the last session ends. |

The spoken summary leaves out code blocks, tables, links and URLs. The spoken summary reads a short code span such as `cli.py` as words. The spoken summary drops a long code span. The spoken summary never delays Claude, because every hook exits at once.

## Commands

| Command | What it does |
| --- | --- |
| `speakback install` | Installs or completes the setup, then speaks a test sentence. |
| `speakback doctor` | Checks each part and prints `ok` or `FAIL`. It changes nothing. |
| `speakback repair` | Fixes each failed check it can fix, then checks again. |
| `speakback status` | Shows whether the daemon runs and how much speech is queued. |
| `speakback run` | Runs the daemon in the foreground, for debugging. |
| `speakback uninstall` | Removes the hooks and the unit. Models and voices stay. |

`repair` never deletes models or voices. It refuses to edit a `settings.json` that is not valid JSON, and says why.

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

## Troubleshooting

Run `speakback doctor` first. Each `FAIL` line names the fix. The daemon log is in `journalctl --user -u speakback`.

## License

MIT.
