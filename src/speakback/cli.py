"""Command line entry point for speakback."""
import argparse

COMMANDS = ["install", "repair", "doctor", "run", "status", "uninstall"]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="speakback")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in COMMANDS:
        sub.add_parser(name)
    hook = sub.add_parser("hook")
    hook.add_argument("event")
    return parser


def main(argv: list[str] | None = None) -> int:
    build_parser().parse_args(argv)
    return 0
