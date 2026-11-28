"""Decide when the daemon may exit: no open session and no running agent."""
import os
import time
from typing import Callable

def _is_claude(argv: list[str]) -> bool:
    """The native binary keeps argv[0] 'claude' but its comm is a version string.
    An npm install runs as node with the claude-code cli.js as its script."""
    if not argv:
        return False
    if os.path.basename(argv[0]) == "claude":
        return True
    return len(argv) > 1 and argv[1].endswith("claude-code/cli.js")


def list_agent_pids(proc_root: str | os.PathLike = "/proc") -> list[int]:
    pids = []
    for entry in os.listdir(proc_root):
        if not entry.isdigit():
            continue
        try:
            with open(os.path.join(proc_root, entry, "cmdline"), "rb") as fh:
                argv = [a.decode(errors="replace") for a in fh.read().split(b"\0") if a]
        except OSError:
            continue
        if _is_claude(argv):
            pids.append(int(entry))
    return pids


class Lifecycle:
    def __init__(
        self,
        list_agent_pids: Callable[[], list[int]] = list_agent_pids,
        grace: float = 120.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._list_agent_pids = list_agent_pids
        self._grace = grace
        self._clock = clock
        self._sessions: set[str] = set()
        self._idle_since = clock()

    def session_start(self, session_id: str) -> None:
        self._sessions.add(session_id)

    def session_end(self, session_id: str) -> None:
        self._sessions.discard(session_id)
        if not self._sessions:
            self._idle_since = self._clock()

    def should_exit(self) -> bool:
        """The process scan is the authority: a session that crashed never sends SessionEnd."""
        if self._list_agent_pids():
            self._idle_since = self._clock()
            return False
        if self._sessions:
            self._sessions.clear()
            self._idle_since = self._clock()
        return self._clock() - self._idle_since >= self._grace
