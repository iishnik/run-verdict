"""Command line: ``runverdict classify`` and ``runverdict run``."""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from .core import EXIT_CODES, SKIPPED, TIMEOUT, Verdict, classify, extract_result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="runverdict", description="Say what a headless `claude -p` run really did.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("classify", help="classify a saved result (file or stdin)")
    c.add_argument("file", nargs="?", help="result file; default is stdin")
    c.add_argument("--exit-code", type=int, help="exit code of the process that produced it")
    c.add_argument("--json", action="store_true", help="print the verdict as JSON")

    r = sub.add_parser("run", help="run a command, then classify its output", usage="runverdict run [options] -- claude -p ... --output-format json")
    r.add_argument("--timeout", type=float, default=0, help="wall-clock limit in seconds, 0 = none")
    r.add_argument("--lock", help="lock file; if another run holds it, exit 20 without running")
    r.add_argument("--ledger", help="append one JSON line per run to this file")
    r.add_argument("--name", default="", help="label stored in the ledger")
    r.add_argument("--on-fail", help="shell command run when the verdict is not ok (env: RUNVERDICT_STATUS, RUNVERDICT_REASON, RUNVERDICT_NAME)")
    r.add_argument("command", nargs=argparse.REMAINDER)

    args = parser.parse_args(argv)
    if args.cmd == "classify":
        return _classify(args)
    return _run(args)


def _classify(args: argparse.Namespace) -> int:
    text = Path(args.file).read_text() if args.file else sys.stdin.read()
    verdict = classify(extract_result(text), args.exit_code)
    print(json.dumps(verdict.as_dict(), indent=2) if args.json else _line(verdict))
    return verdict.exit_code


def _run(args: argparse.Namespace) -> int:
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        print("runverdict run: no command given (put it after --)", file=sys.stderr)
        return 2

    lock_handle = None
    if args.lock:
        lock_handle = open(args.lock, "a+")
        try:
            fcntl.flock(lock_handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            verdict = Verdict(SKIPPED, "another run holds the lock")
            _finish(args, verdict, 0.0)
            return verdict.exit_code

    started = time.monotonic()
    try:
        output, code, timed_out = _execute(command, args.timeout)
    except OSError as exc:
        print(f"runverdict run: cannot start {command[0]!r}: {exc.strerror or exc}", file=sys.stderr)
        return 127
    elapsed = time.monotonic() - started

    sys.stdout.write(output)
    if timed_out:
        verdict = Verdict(TIMEOUT, f"killed after {args.timeout:g}s wall-clock limit")
    else:
        verdict = classify(extract_result(output), code)
    _finish(args, verdict, elapsed)
    return verdict.exit_code


def _execute(command: list[str], timeout: float) -> tuple[str, int | None, bool]:
    proc = subprocess.Popen(
        command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=sys.stderr,
        text=True, start_new_session=True,
    )
    try:
        out, _ = proc.communicate(timeout=timeout or None)
        return out, proc.returncode, False
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGTERM)
        try:
            out, _ = proc.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            out, _ = proc.communicate()
        return out or "", None, True


def _finish(args: argparse.Namespace, verdict: Verdict, elapsed: float) -> None:
    print(_line(verdict), file=sys.stderr)
    if args.ledger:
        entry = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "name": args.name,
                 "seconds": round(elapsed, 1), **verdict.as_dict()}
        with open(args.ledger, "a") as fh:
            fh.write(json.dumps(entry) + "\n")
    if args.on_fail and not verdict.ok and verdict.status != SKIPPED:
        env = dict(os.environ, RUNVERDICT_STATUS=verdict.status, RUNVERDICT_REASON=verdict.reason, RUNVERDICT_NAME=args.name)
        subprocess.run(args.on_fail, shell=True, env=env, check=False)


def _line(verdict: Verdict) -> str:
    return f"runverdict: {verdict.status.upper()} (exit {EXIT_CODES[verdict.status]}): {verdict.reason}"


if __name__ == "__main__":
    sys.exit(main())
