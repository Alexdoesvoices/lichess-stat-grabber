"""Entry point for lichess-stat-grabber.

By default this opens a small launcher window (Tkinter) where you can set or
change your Lichess username and start/stop the local web server. Pass
``--no-gui`` to run headless instead (first launch prompts on the console).

The built executable (see ``build.py`` / the ``.spec`` file) uses this module as
its entry point.
"""

from __future__ import annotations

import argparse
import os
import sys

import config
from lichess_client import LichessError, collect_stats


def _ensure_std_streams() -> None:
    """Give ``sys.stdout``/``stderr`` somewhere to go in windowed builds.

    PyInstaller's ``--windowed`` mode leaves these as ``None`` on Windows, which
    can upset libraries that log. Point them at the null device.
    """
    if sys.stdout is None or sys.stderr is None:
        devnull = open(os.devnull, "w", encoding="utf-8")
        if sys.stdout is None:
            sys.stdout = devnull
        if sys.stderr is None:
            sys.stderr = devnull


def _try_save_username(username: str) -> str | None:
    """Validate and persist a username, returning the canonical name or None."""
    try:
        user = collect_stats(username, max_age=0)["user"]
    except LichessError as exc:
        print(f"  x {exc}")
        return None
    canonical = user.get("username", username)
    config.set_username(canonical)
    print(f"  OK Using Lichess user '{canonical}'.")
    return canonical


def _confirm_username(username: str) -> str:
    """Validate a username against Lichess, re-prompting until valid."""
    while True:
        canonical = _try_save_username(username)
        if canonical:
            return canonical
        username = input("Lichess username: ").strip()
        if not username:
            print("No username entered. Exiting.")
            sys.exit(1)


def prompt_for_username() -> str:
    """Interactively ask for a new username and persist it (headless mode)."""
    print("No Lichess username is configured yet.")
    print("(Your saved username is stored locally and can be changed later.)\n")
    username = input("Lichess username: ").strip()
    if not username:
        print("No username entered. Exiting.")
        sys.exit(1)
    canonical = _confirm_username(username)
    config.set_username(canonical)
    return canonical


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Lichess stats dashboard + OBS overlays.")
    parser.add_argument("--user", help="Lichess username to use (saved for future launches).")
    parser.add_argument("--host", default="127.0.0.1", help="Host to bind (default: 127.0.0.1).")
    parser.add_argument("--port", type=int, default=5000, help="Port to bind (default: 5000).")
    parser.add_argument(
        "--no-gui",
        action="store_true",
        help="Run the web server headless instead of opening the launcher window.",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Run Flask in debug mode (headless mode only).",
    )
    return parser


def _run_headless(args: argparse.Namespace) -> None:
    """Run the console-only workflow: prompt if needed, then serve."""
    from webapp import create_app

    if args.user:
        _confirm_username(args.user.strip())
    elif not config.get_username():
        prompt_for_username()
    else:
        print(f"Using saved Lichess username '{config.get_username()}'.")

    app = create_app()
    print(f"\nDashboard running at http://{args.host}:{args.port}/")
    print("Press Ctrl+C to stop.\n")
    app.run(host=args.host, port=args.port, debug=args.debug, threaded=True)


def main() -> None:
    _ensure_std_streams()
    args = build_parser().parse_args()

    if args.no_gui:
        _run_headless(args)
        return

    # GUI mode: honour --user (best-effort) then open the launcher window.
    if args.user:
        _try_save_username(args.user.strip())

    from gui import run_gui

    run_gui(host=args.host, port=args.port)


if __name__ == "__main__":
    main()
