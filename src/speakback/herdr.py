"""herdr support: a live `$speakback` badge on the herdr pane whose chat is speaking.

The daemon calls `HerdrBadges.report` with what plays now. The badge maps the clip's Claude
session to the herdr pane running it, and reports a short-lived `speakback` token on that
pane. herdr's Agent sidebar shows the token where its layout names `$speakback`. The token's
TTL clears it once speech stops or the daemon goes away, so no clearing call is needed.
"""
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

SOURCE = "speakback"
TOKEN = "speakback"
TTL_MS = 1500
# How long a session-to-pane map stays good before herdr is asked again.
MAP_SECONDS = 5.0


def herdr_bin() -> str | None:
    """The herdr CLI: on PATH, or in ~/.local/bin, where a systemd unit's PATH may not look."""
    found = shutil.which("herdr")
    if found:
        return found
    local = Path.home() / ".local" / "bin" / "herdr"
    return str(local) if local.exists() else None


def pane_sessions(herdr: str, run=subprocess.run) -> dict[str, str]:
    """Claude session id to herdr pane id, for every pane herdr knows."""
    try:
        out = run([herdr, "pane", "list"], capture_output=True, text=True, timeout=2).stdout
        panes = json.loads(out)["result"]["panes"]
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired):
        return {}
    found = {}
    for pane in panes:
        session = (pane.get("agent_session") or {}).get("value")
        if session and pane.get("agent") == "claude":
            found[session] = pane["pane_id"]
    return found


def badge_text(speaking: dict | None, paused: dict | None) -> tuple[str, str] | None:
    """(session, badge) for the clip playing or paused, or None when there is nothing to show."""
    if speaking and speaking.get("session"):
        duration = speaking.get("duration") or 0
        return speaking["session"], f"▶ {speaking['elapsed']:.1f}s/{duration:.1f}s"
    if paused and paused.get("session"):
        return paused["session"], f"⏸ {paused['at']:.1f}s"
    return None


class HerdrBadges:
    def __init__(self, herdr: str, run=subprocess.run, clock=time.monotonic) -> None:
        self.herdr = herdr
        self.run = run
        self.clock = clock
        self._map: dict[str, str] = {}
        self._mapped_at = -MAP_SECONDS

    def _pane_for(self, session: str) -> str | None:
        stale = self.clock() - self._mapped_at > MAP_SECONDS
        if stale or session not in self._map:
            self._map = pane_sessions(self.herdr, self.run)
            self._mapped_at = self.clock()
        return self._map.get(session)

    def report(self, speaking: dict | None, paused: dict | None) -> None:
        shown = badge_text(speaking, paused)
        if shown is None:
            return
        session, text = shown
        pane = self._pane_for(session)
        if pane is None:
            return
        try:
            self.run(
                [self.herdr, "pane", "report-metadata", pane, "--source", SOURCE,
                 "--token", f"{TOKEN}={text}", "--ttl-ms", str(TTL_MS)],
                capture_output=True, timeout=2,
            )
        except (OSError, subprocess.TimeoutExpired):
            pass


def active_pane_session() -> tuple[str, str] | None:
    """The (pane, session) herdr's popup was opened over, from `HERDR_ACTIVE_PANE_ID`."""
    pane = os.environ.get("HERDR_ACTIVE_PANE_ID") or os.environ.get("HERDR_TARGET_PANE_ID")
    herdr = herdr_bin()
    if not pane or not herdr:
        return None
    for session, pane_id in pane_sessions(herdr).items():
        if pane_id == pane:
            return pane, session
    return None
