"""Command line entry point for speakback."""
import argparse
import json
import sys

from speakback.hooks import run_hook

COMMANDS = ["install", "repair", "doctor", "run", "status", "uninstall"]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="speakback")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in COMMANDS:
        cmd = sub.add_parser(name)
        if name == "status":
            cmd.add_argument("--json", action="store_true", help="machine-readable status for the band")
            cmd.add_argument("--session", help="with --json, add this session's spoken clips")
    hook = sub.add_parser("hook")
    hook.add_argument("event")
    cfg = sub.add_parser("config", help="show or change settings")
    cfg.add_argument("action", nargs="?", choices=["get", "set"], default="get")
    cfg.add_argument("key", nargs="?")
    cfg.add_argument("value", nargs="?")
    say = sub.add_parser("say", help="speak a line now with the current settings")
    say.add_argument("text", nargs="+")
    sub.add_parser("stop", help="stop speech and clear the queue")
    play = sub.add_parser("play", help="play a spoken clip again")
    play.add_argument("id")
    play.add_argument("--follow", action="store_true", help="then every later clip of its session")
    play.add_argument("--at", type=float, default=0.0, help="start this many seconds in")
    sub.add_parser("pause", help="pause speech where it is")
    sub.add_parser("resume", help="resume paused speech")
    history = sub.add_parser("history", help="list spoken clips")
    history.add_argument("--session", help="only this session's clips")
    history.add_argument("--json", action="store_true")
    forget = sub.add_parser("forget", help="remove a clip from the history")
    forget.add_argument("id")
    regen = sub.add_parser("regen", help="make a clip again with the current voice, then play it")
    regen.add_argument("id")
    watch = sub.add_parser("watch", help="a terminal view of one chat's speech and timeline")
    watch.add_argument("--session", help="the chat to watch; defaults to $SPEAKBACK_SESSION")
    watch.add_argument("--herdr", action="store_true", help="follow the herdr pane that holds focus")
    for name in ("mute", "unmute"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--here", action="store_true", help="only this project directory")
    return parser


def _config_command(args) -> int:
    from speakback import config

    try:
        if args.action == "set":
            if not args.key or args.value is None:
                raise config.ConfigError("usage: speakback config set KEY VALUE")
            values = config.set_value(args.key, args.value)
            print(f"{args.key} = {values[args.key]}")
            return 0
        values, error = config.load()
        if error:
            print(f"config error, using defaults: {error}", file=sys.stderr)
        if args.key:
            if args.key not in values:
                raise config.ConfigError(f"unknown setting: {args.key}")
            print(f"{args.key} = {values[args.key]}")
        else:
            for key, value in values.items():
                print(f"{key} = {value}")
        return 0
    except config.ConfigError as exc:
        print(f"speakback: {exc}", file=sys.stderr)
        return 2


def _mute_command(args) -> int:
    import os
    from pathlib import Path

    from speakback import config

    project = Path(os.getcwd()) if args.here else None
    try:
        (config.mute if args.command == "mute" else config.unmute)(project)
    except config.ConfigError as exc:
        print(f"speakback: {exc}", file=sys.stderr)
        return 2
    where = f"in {project}" if project else "everywhere"
    print(f"speakback {args.command}d {where}")
    return 0


def _read_payload() -> dict:
    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        return {}
    return payload if isinstance(payload, dict) else {}


def _run_daemon() -> int:
    import logging
    import os

    from speakback import daemon, plugins
    from speakback.player import MpvPlayer

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    from speakback.engines.kokoro import KokoroEngine

    engine = plugins.select_engine(os.environ.get("SPEAKBACK_ENGINE"))
    fallback = None if isinstance(engine, KokoroEngine) else KokoroEngine()
    cache = {engine.name: engine, "kokoro": fallback or engine}

    def resolve(name: str):
        if name in cache:
            return cache[name]
        chosen = plugins.select_engine(name)
        # A fallback is not kept: the engine may come up later, and then it should be used.
        if chosen.name == name:
            cache[name] = chosen
        return chosen

    from speakback.herdr import HerdrBadges, herdr_bin
    from speakback.history import History

    herdr = herdr_bin()
    badges = HerdrBadges(herdr) if herdr else None
    daemon.serve_daemon(
        daemon.Daemon(engine, MpvPlayer(), fallback=fallback, resolve=resolve, history=History(), badges=badges)
    )
    return 0


def _status_json(session: str | None = None) -> int:
    import os

    from speakback import config, protocol

    values, error = config.load()
    try:
        data = protocol.send({"cmd": "status"})
        if session:
            data["clips"] = protocol.send({"cmd": "history", "session": session}).get("clips", [])
    except protocol.DaemonUnavailable:
        data = {"ok": False, "down": True, "speaking": None, "last": None, "queued": 0}
    data.update({
        "muted": values["muted"],
        "muted_here": config.is_muted(values, os.getcwd()),
        "config_error": error,
        "band": values["band"],
        "voice": values["voice"] or "default",
        "engine_setting": values["engine"],
        "speed": values["speed"],
        "sentences": values["sentences"],
        "chars": values["chars"],
        "progress": values["progress"],
        "progress_sentences": values["progress_sentences"],
        "questions": values["questions"],
        "follow": values["follow"],
        "profiles": _profile_names(),
        "voices": _engine_voices(),
    })
    print(json.dumps(data))
    return 0


def _engine_voices() -> dict[str, list[str]]:
    """Voices each plugin engine offers, such as the cloned clips of F5."""
    from speakback import plugins

    found: dict[str, list[str]] = {}
    try:
        for name, engine in plugins.discover_engines().items():
            names = getattr(engine, "voices", None)
            if callable(names):
                found[name] = list(names())
    except Exception:
        pass
    return found


def _profile_names() -> list[str]:
    from speakback import voices

    try:
        return sorted(voices.load_profiles())
    except voices.VoiceError:
        return []


def _say(text: str) -> int:
    from speakback import config, protocol

    values, _error = config.load()
    try:
        protocol.send({
            "cmd": "speak",
            "text": text,
            "voice": values["voice"] or None,
            "engine": values["engine"],
            "speed": values["speed"],
        })
    except protocol.DaemonUnavailable:
        print("daemon: not running")
        return 1
    print("speaking")
    return 0


def _stop_speech() -> int:
    from speakback import protocol

    try:
        protocol.send({"cmd": "stop"})
    except protocol.DaemonUnavailable:
        print("daemon: not running")
        return 1
    print("stopped")
    return 0


def _voice_fields() -> dict:
    from speakback import config

    values, _error = config.load()
    return {"voice": values["voice"] or None, "engine": values["engine"], "speed": values["speed"]}


def _send(command: dict, done: str) -> int:
    """Send one playback command and print what the daemon answered."""
    from speakback import protocol

    try:
        reply = protocol.send(command)
    except protocol.DaemonUnavailable:
        print("daemon: not running")
        return 1
    if not reply.get("ok"):
        print(f"speakback: {reply.get('error', 'refused')}", file=sys.stderr)
        return 2
    print(done)
    return 0


def _history(args) -> int:
    from speakback import protocol

    try:
        clips = protocol.send({"cmd": "history", "session": args.session}).get("clips", [])
    except protocol.DaemonUnavailable:
        print("daemon: not running")
        return 1
    if args.json:
        print(json.dumps(clips))
        return 0
    for clip in clips:
        length = f"{clip['duration']}s" if clip.get("duration") else "?"
        print(f"{clip['id']}  {clip['kind']:<8} {length:>6}  {clip['text'][:60]}")
    return 0


def _status() -> int:
    from speakback import protocol

    try:
        reply = protocol.send({"cmd": "status"})
    except protocol.DaemonUnavailable:
        print("daemon: not running (it starts with the next Claude Code session)")
        return 0
    print(f"daemon: running, engine {reply.get('engine')}, {reply.get('queued', 0)} queued")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "hook":
        return run_hook(args.event, _read_payload())
    if args.command == "run":
        return _run_daemon()
    if args.command == "status":
        return _status_json(args.session) if args.json else _status()
    if args.command == "play":
        command = {"cmd": "play", "id": args.id, "follow": args.follow, "at": args.at}
        return _send(command, "playing from here" if args.follow else "playing")
    if args.command == "pause":
        return _send({"cmd": "pause"}, "paused")
    if args.command == "resume":
        return _send({"cmd": "resume"}, "resumed")
    if args.command == "forget":
        return _send({"cmd": "forget", "id": args.id}, "removed")
    if args.command == "regen":
        return _send({"cmd": "regen", "id": args.id, **_voice_fields()}, "making it again")
    if args.command == "history":
        return _history(args)
    if args.command == "watch":
        from speakback import watch

        return watch.run(args.session, args.herdr)
    if args.command == "config":
        return _config_command(args)
    if args.command == "say":
        return _say(" ".join(args.text))
    if args.command == "stop":
        return _stop_speech()
    if args.command in ("mute", "unmute"):
        return _mute_command(args)

    from speakback import checks

    env = checks.Env()
    if args.command == "doctor":
        return checks.doctor(checks.all_checks(env))
    if args.command == "repair":
        return checks.repair(checks.all_checks(env))
    if args.command == "install":
        if checks.repair(checks.all_checks(env)) != 0:
            print("install incomplete: fix the FAIL lines above, then run speakback repair")
            return 1
        if checks.speak_test(env):
            print("installed. You should hear a test sentence now.")
        return 0
    if args.command == "uninstall":
        for change in checks.uninstall(env):
            print(change)
        print("models and voices were kept")
        return 0
    return 0
