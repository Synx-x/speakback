# AGENTS.md

speakback is a Python package that makes Claude Code speak a short summary of each reply. This file tells any agent or new contributor how the repo is laid out and how to change it safely.

## Layout

| Path | Holds |
| --- | --- |
| `src/speakback/cli.py` | The `speakback` command and its subcommands. |
| `src/speakback/hooks.py` | The five Claude Code hook handlers, and the per-turn state that keeps them from repeating a sentence. Each one exits 0. |
| `src/speakback/cleaner.py` | Turns a markdown reply into speech text. |
| `src/speakback/protocol.py` | JSON-lines messages over the Unix socket. |
| `src/speakback/daemon.py` | The queue, the worker thread and `serve_daemon`. |
| `src/speakback/history.py` | The kept clips and pending full replies behind the timeline. |
| `src/speakback/timing.py` | Estimated word times for live follow. |
| `src/speakback/lifecycle.py` | Decides when the daemon may exit. |
| `src/speakback/engines/` | The `Engine` interface and the Kokoro CPU engine. |
| `src/speakback/plugins.py` | Entry-point discovery for engines and voice packs. |
| `src/speakback/checks.py` | `doctor`, `repair`, `install` and `uninstall`. |
| `src/speakback/settings.py` | The `settings.json` merge. |
| `plugins/speakback-f5/` | The F5 voice cloning plugin, a separate package. |
| `tests/fixtures/` | Real hook payloads captured from Claude Code, with paths replaced. |

## Commands

```bash
uv sync                                   # set up the dev environment
uv run pytest                             # fast tests
uv run pytest -m slow                     # real Kokoro synthesis on CPU
uv pip install -e plugins/speakback-f5    # then test the plugin
uv run --no-sync pytest plugins/speakback-f5/tests
scripts/clean-room.sh                     # install the wheel in a throwaway HOME
```

## Rules

- A hook must exit 0 within one second, even when the daemon is down. Claude waits for hooks.
- Never edit `settings.json` without a backup. Refuse a file that is not valid JSON.
- Never delete models or user voices. `uninstall` keeps both.
- Write the failing test first. Real hook payloads belong in `tests/fixtures/`.
- Keep the core free of GPU dependencies. GPU work goes in a plugin.
