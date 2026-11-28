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

    from speakback.daemon import Daemon, serve_daemon
    from speakback.engines.kokoro import KokoroEngine
    from speakback.player import MpvPlayer

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    serve_daemon(Daemon(KokoroEngine(), MpvPlayer()))
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "hook":
        return run_hook(args.event, _read_payload())
    if args.command == "run":
        return _run_daemon()
    return 0
