# Voice band, /speakback command and live config: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add live configuration, a `/speakback` slash command, a status line entry and an auto-hiding voice band above the prompt.

**Architecture:** The daemon rereads `config.toml` on change, and so does the hook. The daemon reports rich status as JSON through `speakback status --json`. The daemon's JSON feeds a Claude Code mod in `claude-plugin/`, which draws the band, the status entry and the command.

**Tech Stack:** Python 3.12 with `tomllib`. A TypeScript hooks module for the Claude Code mod API (`ui.render` on `AbovePrompt`, `$.ui.status`, `$.command.register`, `$.process.run`, `$.clock.every`).

**Spec:** the design approved in chat on 2026-11-28, summarized under Global Constraints.

## Global Constraints

- The config file is `$XDG_CONFIG_HOME/speakback/config.toml`, default `~/.config/speakback/config.toml`.
- The config keys are `muted` (false), `muted_projects` ([]), `engine` ("kokoro"), `voice` ("" means engine default), `sentences` (3), `chars` (320), `speed` (1.0, range 0.5 to 2.0) and `band` ("auto").
- A changed config takes effect on the next reply, with no restart.
- The band copies the kit band look: dim rows, a 9-column label, `┌ │ └` leads, `─` for one row.
- In auto mode the band shows while speech plays or queues, while muted here, or while unhealthy.
- The band never shows more than 48 characters of a reply.
- The status line entry is `speakback: speaking 2s/4s`, `speakback: muted` or `speakback: down`, or nothing when idle.
- The mod polls once a second while speech plays or queues. Otherwise it polls only at turn boundaries.
- Hooks stay in `settings.json`, written by `speakback install`. The mod only draws and configures.

## Review Focus

- `config.toml` holds invalid TOML. The hook speaks with defaults and `/speakback` reports the parse error.
- A muted project path has a trailing slash or a symlink. A reply inside it stays silent.
- `speakback` is not on the PATH the mod sees. The band shows `down` with a hint, and the mod never throws.
- The daemon stops mid-poll. The band switches to `down` within two seconds and the poll timer stops.
- A config value is out of range, such as speed 9. `config set` refuses it and leaves the file unchanged.

---

### Task 1: Config module and `speakback config`

**Files:** Create `src/speakback/config.py` and `tests/test_config.py`. Modify `src/speakback/cli.py`.

**Interfaces:**
- Produces: `DEFAULTS: dict`, `config_path() -> Path`, `load() -> tuple[dict, str | None]` (values, parse error), `set_value(key: str, raw: str) -> dict` (raises `ConfigError`), `mute(project: Path | None)`, `unmute(project: Path | None)` and `is_muted(cfg: dict, cwd: str) -> bool`.
- CLI: `speakback config [get KEY | set KEY VALUE]`, `speakback mute [--here]` and `speakback unmute [--here]`.

- [ ] **Step 1: Write failing tests:** `test_missing_file_gives_defaults`, `test_invalid_toml_gives_defaults_and_error`, `test_set_speed_out_of_range_is_refused_and_file_unchanged`, `test_set_writes_and_load_reads_back`, `test_mute_here_matches_subdirs_and_symlinks`, `test_unknown_key_is_refused`.
- [ ] **Step 2: Run `uv run pytest tests/test_config.py`. Expected: FAIL on import.**
- [ ] **Step 3: Implement.** Write TOML by hand for the flat keys. Store each muted project resolved, and compare with `Path.resolve()` and `is_relative_to`.
- [ ] **Step 4: Run the tests. Expected: PASS.**
- [ ] **Step 5: Commit with `feat: add live config and speakback config, mute and unmute`.**

### Task 2: Hook and daemon honor the config

**Files:** Modify `hooks.py`, `daemon.py`, `engines/kokoro.py`, `engines/base.py` and `tests/conftest.py`. Test in `tests/test_hooks.py` and `tests/test_daemon.py`.

**Interfaces:**
- The `speak` command gains `engine: str` and `speed: float`.
- `Engine.synthesize(text, voice, speed=1.0) -> Path`.
- `Daemon(..., resolve: Callable[[str], Engine] | None = None)` resolves the engine named per request. It falls back to `self.engine`.

- [ ] **Step 1: Write failing tests:** `test_stop_is_silent_when_muted`, `test_stop_is_silent_in_a_muted_project`, `test_stop_uses_configured_length_voice_and_speed`, `test_daemon_resolves_engine_per_request`.
- [ ] **Step 2: Run them. Expected: FAIL.**
- [ ] **Step 3: Implement.** The hook reads `config.load()` and skips speech when `is_muted`. It passes `sentences`, `chars`, `voice`, `engine` and `speed`.
- [ ] **Step 4: Run the full suite. Expected: PASS.**
- [ ] **Step 5: Commit with `feat: hook and daemon follow the live config`.**

### Task 3: Rich status and `speakback status --json`

**Files:** Modify `daemon.py` and `cli.py`. Test in `tests/test_daemon.py` and `tests/test_cli.py`.

**Interfaces:**
- The `status` reply holds `ok`, `engine`, `queued`, `speaking` (`{text, elapsed, duration}` or null) and `last` (`{text, at}` or null).
- `speakback status --json` prints that reply plus `muted_here: bool` and `config_error: str | None`. When the daemon is down it prints `{"ok": false, "down": true, ...}` and exits 0.

- [ ] **Step 1: Write failing tests:** `test_status_reports_current_speech_and_progress`, `test_status_reports_last_spoken`, `test_status_json_when_daemon_down`.
- [ ] **Step 2: Run them. Expected: FAIL.**
- [ ] **Step 3: Implement.** Read the WAV duration with the `wave` module, falling back to `soundfile.info`. Truncate `text` to 48 characters in the daemon.
- [ ] **Step 4: Run the full suite. Expected: PASS.**
- [ ] **Step 5: Commit with `feat: rich daemon status and status --json`.**

### Task 4: The Claude Code mod

**Files:** Create `claude-plugin/.claude-plugin/plugin.json`, `claude-plugin/hooks/hooks.json`, `claude-plugin/hooks/register.tsx`, `claude-plugin/hooks/lib.ts`, `claude-plugin/types/index.d.ts` and `claude-plugin/hooks/lib.test.ts`.

**Interfaces:**
- `lib.ts` exports `bandRows(status: VoiceStatus, mode: BandMode): string[]`, `statusText(status): string | undefined` and `parseArgs(args: string): string[]`.
- `register.tsx` registers `/speakback`, polls with `$.process.run`, renders `AbovePrompt` and sets `$.ui.status`.

- [ ] **Step 1: Write failing tests in `lib.test.ts`.** Cover speaking rows with a progress bar, the muted row, and down rows with `/speakback repair`. Cover an empty list when idle in auto, and reply text cut at 48 characters.
- [ ] **Step 2: Run `claude plugin test claude-plugin`. Expected: FAIL.**
- [ ] **Step 3: Implement `lib.ts`, then `register.tsx`.** The command maps `mute`, `unmute`, `voice`, `engine`, `length`, `speed`, `doctor`, `repair` and `band` to `speakback` CLI calls. It tries `speakback` on PATH, then `$HOME/.local/bin/speakback`.
- [ ] **Step 4: Run `claude plugin validate claude-plugin`, `tsc -p claude-plugin` and `claude plugin test claude-plugin`. Expected: all clean.**
- [ ] **Step 5: Commit with `feat: add the speakback Claude Code mod with voice band and /speakback`.**

### Task 5: Load it live and document it

- [ ] **Step 1:** Link the mod into this session's dev-mods folder. Wait for the load notice.
- [ ] **Step 2:** Trigger speech. Check the band shows the speaking rows and the status entry, then hides after playback.
- [ ] **Step 3:** Run `/speakback mute here`. Check the muted row shows and the next reply is silent.
- [ ] **Step 4:** Add a README section and `.claude-plugin/marketplace.json`. Commit with `docs: document the voice band and /speakback`.
