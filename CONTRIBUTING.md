# Contributing

speakback ships three packages from one repo. The first package is the daemon, the hooks and the CLI in `src/speakback/`. The second package is the Claude Code mod in `claude-plugin/`, which draws the band and answers `/speakback`. The third package is `plugins/speakback-f5/`, which adds voice cloning.

## Setup

```bash
git clone https://github.com/Synx-x/speakback
cd speakback
uv sync
```

## Verify

```bash
uv run pytest
uv pip install -e plugins/speakback-f5
uv run --no-sync pytest plugins/speakback-f5/tests
claude plugin test claude-plugin
```

Expect 101 core tests, 10 F5 plugin tests and 14 mod tests to pass. A lower number means a test file failed to load. `uv run pytest -m slow` also runs real Kokoro synthesis on CPU. That test needs the model files from `speakback install`.

## Run

```bash
uv run speakback run
```

`scripts/clean-room.sh` installs the built wheel into a throwaway home directory with no GPU. It then checks that `doctor` passes.

## Branching

- Branch from `main`.
- One concern per branch.
- Write commit messages as `type: summary`, such as `feat:`, `fix:`, `docs:` or `release:`.
- Write the failing test first. Real hook payloads belong in `tests/fixtures/` with paths and IDs replaced.

## Before opening a pull request

- [ ] The tests above pass locally
- [ ] A changelog entry sits under `## [Unreleased]`, if the change is user-visible
- [ ] No secrets, local paths or build output are in the diff
- [ ] The description says what breaks, if anything does
- [ ] A hook still exits 0 within one second when the daemon is down

## Reporting a bug

Include the version from `speakback --help`, the output of `speakback doctor`, and what you expected instead. A reproduction that fails in one paste is worth ten paragraphs of description.
