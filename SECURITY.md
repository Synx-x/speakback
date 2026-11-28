# Security

## Reporting a vulnerability

Do not open a public issue for a vulnerability. Report it privately through GitHub's [private advisory form](https://github.com/Synx-x/speakback/security/advisories/new).

Include the version, the steps to reproduce, and what an attacker gains. Expect an acknowledgement within a few days. Credit is given in the release notes unless you ask otherwise.

## Scope

In scope:

- The `settings.json` merge, which edits a file that controls what Claude Code runs.
- The Unix socket, which accepts commands from local processes.
- Model downloads, which fetch files from the network.

Out of scope:

- Speech of the reply text. speakback speaks what the model returned, including anything an attacker got into it.
- Another local user who already has your account.

## Deploy checklist

Before running speakback on a machine that other people can log in to:

- [ ] The runtime directory is private. The socket lives in `$XDG_RUNTIME_DIR` and is created with mode 0600.
- [ ] You trust the model URLs. Downloads are checked against SHA-256 values pinned in the source, and a mismatch is deleted.
- [ ] You reviewed the four hook entries that `speakback install` adds to `~/.claude/settings.json`. A backup of the file sits beside it.
- [ ] You know where the daemon logs. The log is in the journal: `journalctl --user -u speakback`.

## Known limitations

- A second daemon refuses to start while a live one owns the socket. A local process running as the same user can still send commands to the daemon.
- Speech text is not filtered for secrets. A reply that includes a token in plain text can be spoken aloud.
- The F5 plugin reads reference clips and transcripts from the voices directory. Only clone a voice you have permission to use.
