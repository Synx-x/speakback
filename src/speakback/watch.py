"""`speakback watch`: a small terminal view of one chat's speech, for a herdr popup or any terminal.

It draws the clip playing as a wave with its playhead, then the chat's timeline as a rail of
responses and clips, and takes the keys the Claude Code pane uses. With `--herdr` it follows
the herdr pane that holds focus, so it always shows the chat you are looking at.
"""
import json
import os
import select
import shutil
import subprocess
import sys
import termios
import time
import tty

from speakback import protocol

BARS = "▁▂▃▄▅▆▇█"
TICK = 0.25
ACCENT, ASK, WARN, FG, DIM, SUBTLE, FAINT = "#d77757", "#b1b9f9", "#ffc107", "#e4e1e9", "#9a9a9f", "#56565c", "#323236"
SELECTED_BG = "#2c2c33"
KINDS = {"summary": "reply", "reply": "full", "progress": "working", "question": "question"}


def _rgb(hex_color: str, bg: bool = False) -> str:
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    return f"\x1b[{48 if bg else 38};2;{r};{g};{b}m"


def paint(text: str, color: str, bg: str | None = None, bold: bool = False) -> str:
    return f"{_rgb(color)}{_rgb(bg, True) if bg else ''}{chr(27) + '[1m' if bold else ''}{text}\x1b[0m"


def bars(levels: list[float] | None, cells: int) -> str:
    """`cells` bars from a list of loudness values, each the mean of its share. Flat with none."""
    if not levels:
        return BARS[0] * cells
    out = []
    for i in range(cells):
        a = i * len(levels) // cells
        part = levels[a:max(a + 1, (i + 1) * len(levels) // cells)]
        level = sum(part) / len(part)
        out.append(BARS[round(max(0.0, min(1.0, level)) * (len(BARS) - 1))])
    return "".join(out)


def ago(at: float, now: float) -> str:
    s = max(0, round(now - at))
    if s < 60:
        return "now"
    if s < 3600:
        return f"{s // 60}m ago"
    if s < 86400:
        return f"{s // 3600}h ago"
    return f"{s // 86400}d ago"


def cut(text: str, width: int) -> str:
    return text if len(text) <= width else text[: max(0, width - 1)] + "…"


def herdr_focus(last: tuple[str, str] | None) -> tuple[str, str] | None:
    """The focused herdr pane running Claude, as (pane id, session id). Keeps `last` while focus sits elsewhere."""
    try:
        out = subprocess.run(["herdr", "pane", "list"], capture_output=True, text=True, timeout=2).stdout
        panes = json.loads(out)["result"]["panes"]
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired):
        return last
    for pane in panes:
        session = (pane.get("agent_session") or {}).get("value")
        if pane.get("focused") and pane.get("agent") == "claude" and session:
            return pane["pane_id"], session
    return last


class Watch:
    """The view's state: which chat, which clip is picked, and the last status read."""

    def __init__(self, session: str | None, follow_herdr: bool) -> None:
        self.session = session
        self.follow = follow_herdr
        self.focus: tuple[str, str] | None = None
        self.picked: str | None = None
        self.status: dict = {}
        self.clips: list[dict] = []
        self.note = ""
        # The pane a herdr popup opened over: None until looked up, False when there is none.
        self.pinned: tuple[str, str] | bool | None = None

    def refresh(self) -> None:
        if self.follow:
            from speakback.herdr import active_pane_session

            # A popup opened over a pane stays on that pane. Without one, follow herdr's focus.
            if self.pinned is None:
                self.pinned = active_pane_session() or False
            self.focus = self.pinned or herdr_focus(self.focus)
            if self.focus and self.focus[1] != self.session:
                self.session, self.picked = self.focus[1], None
        try:
            self.status = protocol.send({"cmd": "status"})
            self.clips = protocol.send({"cmd": "history", "session": self.session}).get("clips", []) if self.session else []
        except protocol.DaemonUnavailable:
            self.status, self.clips = {"down": True}, []

    def chosen(self) -> dict | None:
        ids = {c["id"]: c for c in self.clips}
        speaking = (self.status.get("speaking") or {}).get("id")
        paused = (self.status.get("paused") or {}).get("id")
        for clip_id in (self.picked, speaking, paused):
            if clip_id in ids:
                return ids[clip_id]
        return self.clips[-1] if self.clips else None

    def step(self, delta: int) -> None:
        chosen = self.chosen()
        if not chosen:
            return
        i = next(i for i, c in enumerate(self.clips) if c["id"] == chosen["id"])
        self.picked = self.clips[max(0, min(len(self.clips) - 1, i + delta))]["id"]

    def send(self, command: dict, done: str) -> None:
        try:
            reply = protocol.send(command)
        except protocol.DaemonUnavailable:
            self.note = "daemon not running"
            return
        self.note = done if reply.get("ok") else reply.get("error", "refused")

    def key(self, ch: str) -> bool:
        """Handle one key. False means quit."""
        chosen = self.chosen()
        clip_id = chosen["id"] if chosen else None
        if ch in ("q", "\x03"):
            return False
        if ch == "j":
            self.step(-1)
        elif ch == "k":
            self.step(1)
        elif ch in ("\r", "\n", "c") and clip_id:
            self.picked = clip_id
            self.send({"cmd": "play", "id": clip_id, "follow": True}, "playing from here")
        elif ch == "a" and clip_id:
            self.send({"cmd": "play", "id": clip_id}, "playing again")
        elif ch == "w" and clip_id:
            from speakback.cli import _voice_fields

            self.send({"cmd": "regen", "id": clip_id, **_voice_fields()}, "making it again")
        elif ch == "z" and clip_id:
            self.step(1 if self.clips[-1]["id"] != clip_id else -1)
            self.send({"cmd": "forget", "id": clip_id}, "removed")
        elif ch in (" ", "h"):
            if self.status.get("paused"):
                self.send({"cmd": "resume"}, "resumed")
            else:
                self.send({"cmd": "pause"}, "paused")
        elif ch == "x":
            self.send({"cmd": "stop"}, "stopped")
        return True

    def draw(self, columns: int, rows: int) -> list[str]:
        now = time.time()
        lines = []
        where = f"follows {self.focus[0]}" if self.follow and self.focus else "this chat"
        if self.status.get("down"):
            return [paint(" speakback", FG, bold=True) + paint("  daemon down · speakback repair", "#ff6b80")]
        speaking, paused = self.status.get("speaking"), self.status.get("paused")
        mine = {c["id"] for c in self.clips}
        if speaking and speaking.get("id") in mine:
            clock = f"▶ {speaking['elapsed']:.1f}s / {(speaking.get('duration') or 0):.1f}s"
        elif paused and paused.get("id") in mine:
            clock = f"⏸ paused at {paused['at']:.1f}s"
        elif speaking:
            clock = "▶ another chat is speaking"
        else:
            clock = "◉ ready"
        head = f" speakback · {where}"
        lines.append(paint(head, FG, bold=True) + " " * max(1, columns - len(head) - len(clock) - 1) + paint(clock, ACCENT if "▶" in clock else DIM))
        width = max(8, columns - 2)
        if speaking and speaking.get("levels") and speaking.get("duration"):
            wave = bars(speaking["levels"], width)
            head_at = min(width - 1, int(width * speaking["elapsed"] / speaking["duration"]))
            lines.append(" " + paint(wave[:head_at], ACCENT) + paint("│", FG, bold=True) + paint(wave[head_at + 1:], SUBTLE))
        else:
            lines.append(" " + paint(BARS[0] * width, FAINT))
        lines.append("")
        lines.extend(self.rail(columns, max(3, rows - 6), now))
        lines.append("")
        legend = "↑↓ j k pick · ⏎ from here · a again · ␣ pause · w redo · z remove · esc close"
        lines.append(paint(" " + cut(legend, columns - 2), SUBTLE))
        if self.note:
            lines.append(paint(" " + cut(self.note, columns - 2), DIM))
        return lines[:rows]

    def rail(self, columns: int, height: int, now: float) -> list[str]:
        if not self.session:
            return [paint("   focus a Claude pane to watch its speech", DIM)]
        if not self.clips:
            return [paint("   nothing spoken in this chat yet", DIM)]
        chosen = self.chosen()
        speaking = (self.status.get("speaking") or {})
        paused = (self.status.get("paused") or {})
        rows: list[tuple[str, str]] = []
        turn = None
        for i, clip in enumerate(self.clips):
            if clip["turn"] != turn or not clip["turn"]:
                if turn is not None:
                    rows.append(("gap", paint(" │", SUBTLE)))
                turn = clip["turn"]
                age = f" {ago(clip['at'], now)}"
                prompt = cut(clip["prompt"] or "(no prompt)", columns - len(age) - 6)
                lead = "·" * max(1, columns - 4 - len(prompt) - len(age))
                rows.append(("turn", paint(" ◆ ", ASK, bold=True) + paint(prompt, ASK) + paint(f" {lead}", FAINT) + paint(age, SUBTLE)))
            last = i == len(self.clips) - 1
            is_chosen = chosen and clip["id"] == chosen["id"]
            node, color = ("▶", ACCENT) if clip["id"] == speaking.get("id") else ("⏸", WARN) if clip["id"] == paused.get("id") else ("●", FG) if is_chosen else ("○", SUBTLE)
            length = f"{clip['duration']:.1f}s" if clip.get("duration") else "?"
            tag = f"{clip.get('engine')} " if clip.get("fallback") else ""
            fixed = 3 + 1 + 10 + 8 + 9
            body = cut(tag + clip["text"], max(6, columns - fixed - 1))
            bg = SELECTED_BG if is_chosen else None
            text = (paint(f" {'╰─' if last else '├─'}", SUBTLE, bg) + paint(node, color, bg, bold=True)
                    + paint(f" {KINDS.get(clip['kind'], clip['kind']):<8} ", FG if is_chosen else DIM, bg)
                    + paint(bars(clip.get("wave"), 8), FG if is_chosen else SUBTLE, bg)
                    + paint(f"  {length:>5}  ", DIM, bg) + paint(body.ljust(max(0, columns - fixed - 1)), FG if is_chosen else DIM, bg))
            rows.append(("clip:" + clip["id"], text))
        at = next((i for i, (kind, _) in enumerate(rows) if chosen and kind == "clip:" + chosen["id"]), len(rows) - 1)
        start = max(0, min(len(rows) - height, at - height // 2))
        shown = [text for _, text in rows[start:start + height]]
        if start > 0:
            shown[0] = paint(f"      ↑ {sum(1 for k, _ in rows[:start] if k.startswith('clip'))} earlier · j", SUBTLE)
        if start + height < len(rows):
            shown[-1] = paint(f"      ↓ {sum(1 for k, _ in rows[start + height:] if k.startswith('clip'))} later · k", SUBTLE)
        return shown


ARROWS = {"\x1b[A": "j", "\x1b[B": "k", "\x1bOA": "j", "\x1bOB": "k"}


def read_key(fd: int) -> str:
    """One key: an arrow becomes j or k, a lone Escape becomes q, other sequences are dropped."""
    ch = os.read(fd, 1).decode(errors="ignore")
    if ch != "\x1b":
        return ch
    ready, _, _ = select.select([fd], [], [], 0.03)
    if not ready:
        return "q"
    seq = ch + os.read(fd, 8).decode(errors="ignore")
    return ARROWS.get(seq, "")


def run(session: str | None, follow_herdr: bool) -> int:
    if not sys.stdin.isatty():
        print("speakback watch needs a terminal", file=sys.stderr)
        return 2
    view = Watch(session or os.environ.get("SPEAKBACK_SESSION"), follow_herdr)
    fd = sys.stdin.fileno()
    saved = termios.tcgetattr(fd)
    out = sys.stdout
    try:
        tty.setcbreak(fd)
        out.write("\x1b[?1049h\x1b[?25l")
        last_refresh = 0.0
        while True:
            if time.monotonic() - last_refresh > TICK:
                view.refresh()
                last_refresh = time.monotonic()
            size = shutil.get_terminal_size((60, 16))
            frame = view.draw(size.columns, size.lines)
            out.write("\x1b[H\x1b[2J" + "\r\n".join(frame))
            out.flush()
            ready, _, _ = select.select([sys.stdin], [], [], TICK)
            if ready:
                if not view.key(read_key(fd)):
                    break
                last_refresh = 0.0
    finally:
        out.write("\x1b[?25h\x1b[?1049l")
        out.flush()
        termios.tcsetattr(fd, termios.TCSADRAIN, saved)
    return 0
