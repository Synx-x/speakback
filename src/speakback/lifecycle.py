"""Decide when the daemon may exit: no open session and no running agent."""
import os
import time
from typing import Callable

AGENT_PROCESS_NAMES = ("claude",)


def list_agent_pids() -> list[int]:
    pids = []
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        try:
            with open(f"/proc/{entry}/comm", encoding="utf-8") as fh:
                if fh.read().strip() in AGENT_PROCESS_NAMES:
                    pids.append(int(entry))
        except OSError:
            continue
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
        if self._sessions or self._list_agent_pids():
            self._idle_since = self._clock()
            return False
        return self._clock() - self._idle_since >= self._grace
