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
        sub.add_parser(name)
    hook = sub.add_parser("hook")
    hook.add_argument("event")
    return parser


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
    daemon.serve_daemon(daemon.Daemon(engine, MpvPlayer(), fallback=fallback))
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
        return _status()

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
