"""Program folders: where they live, who may open them, what they hold."""

import json
import os
import re
import shutil
import sys
import time
import tomllib
from collections import deque
from pathlib import Path

from koala.scope import Program, ScopeError, mask
from koala.ui import BOLD, DIM, GREEN, RED, YELLOW, ask, interactive, paint, switch

# Program sheets, results and notes; word lists live beside them.
ROOT = Path(os.environ.get("KOALA_DATA", "/data"))
DATA = ROOT / "programs"
WORDLISTS = ROOT / "wordlists"


def folder(name):
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", name):
        raise ScopeError("program name: lowercase letters, digits and dashes")

    return DATA / name


def load(name):
    file = folder(name) / "program.toml"

    if not file.exists():
        raise ScopeError(f"unknown program, run: koala new {name}")

    program = Program(file)

    if os.environ.get("KOALA_AGENT") and not program.ai_allowed:
        raise ScopeError(f"ai_allowed = false in {name}/program.toml")

    return program


def automated(name):
    program = load(name)

    if not program.automation_allowed:
        raise ScopeError(f"automation_allowed = false in {name}/program.toml")

    return program


def visible():
    """(name, sheet, error) of each program; an agent only sees those open to AI."""
    agent = os.environ.get("KOALA_AGENT")

    for file in sorted(DATA.glob("*/program.toml")):
        try:
            program, error = Program(file), None
        except (ScopeError, tomllib.TOMLDecodeError) as invalid:
            program, error = None, invalid
        if not agent or (program and program.ai_allowed):
            yield file.parent.name, program, error


def programs(*_):
    for name, program, error in visible():
        if not program:
            print(paint(name, BOLD), paint(f"invalid sheet: {error}", RED))
            continue

        switches = f"automation {switch(program.automation_allowed)}"
        switches += f"  AI {switch(program.ai_allowed)}"
        scope = f"{len(program.include)} in scope, {len(program.exclude)} excluded"

        print(f"{paint(name, BOLD)}  {switches}  {paint(scope, DIM)}")


def info(args):
    program = load(args.program)
    print(f"{paint(args.program, BOLD, GREEN)} {paint(program.url, DIM)}".rstrip())
    switches = f"automation {switch(program.automation_allowed)}"
    print(f"  {switches}  AI {switch(program.ai_allowed)}  {program.rate} req/s")

    for title, values in (
        ("in scope", program.include),
        ("out of scope", program.exclude),
        ("allowed (what the pages need, not targets)", program.allowed),
        ("ignored (no longer proposed by koala allow)", program.ignored),
        ("headers", [f"{name}: {value}" for name, value in program.headers.items()]),
    ):
        print(paint(f"  {title}", BOLD) + ("" if values else paint(" none", DIM)))
        for value in values:
            print(f"    {getattr(value, 'entry', value)}")

    counts = (
        len(list((folder(args.program) / kind).glob("*")))
        for kind in ("runs", "notes", "captures")
    )

    print("  {} result file(s), {} note(s), {} capture(s)".format(*counts))


def gate(args):
    load(args.program)


def check(args):
    ok = load(args.program).in_scope(args.target)

    print(
        paint("✔ in scope", BOLD, GREEN) if ok else paint("✘ OUT OF SCOPE", BOLD, RED)
    )

    return 0 if ok else 1


def remove(args):
    """Deletes everything koala holds on a program; only a person may."""
    directory = folder(args.program)

    if not interactive():
        raise ScopeError("only a person at a terminal can remove a program")
    if not (directory / "program.toml").exists():
        raise ScopeError(f"unknown program: {args.program}")

    count = sum(1 for path in directory.rglob("*") if path.is_file())
    warning = f"This deletes {args.program}: sheet, results and notes, {count} file(s)."
    print(paint(warning, YELLOW))

    if ask("Type the program name to confirm") != args.program:
        raise ScopeError("not removed")

    shutil.rmtree(directory)
    print(paint(f"✔ removed {args.program}", BOLD, GREEN))


def files(args, kind):
    """A program's notes or runs: list them, show one, or write one from stdin."""
    load(args.program)

    directory = folder(args.program) / kind
    directory.mkdir(exist_ok=True)
    file = getattr(args, "file", None)
    listing = f"see: koala {kind} list {args.program}"

    if file is None:
        names = sorted(path.name for path in directory.iterdir())

        if not names:
            print(paint(f"nothing in {kind} yet", DIM), file=sys.stderr)

        print(*names, sep="\n", end="\n" if names else "")
    elif Path(file).name != file:
        raise ScopeError(f"{file!r} is a path, give a file name, {listing}")
    elif args.action in ("add", "write"):
        with (directory / file).open({"add": "a", "write": "w"}[args.action]) as note:
            note.write(sys.stdin.read())
    elif not (directory / file).is_file():
        raise ScopeError(f"no {file!r} in {kind}, {listing}")
    else:
        sys.stdout.write((directory / file).read_text())


def log(args):
    """The proxy log, readable: when, what the proxy did, the request."""
    load(args.program)
    file = folder(args.program) / "runs" / "proxy.jsonl"

    if not file.exists():
        raise ScopeError("the proxy has logged nothing for this program yet")

    def show(line):
        entry = json.loads(line)
        status = str(entry["status"])
        style = (BOLD, RED) if status == "blocked" else ()
        clock = time.strftime("%H:%M:%S", time.localtime(entry["time"]))
        note = "allowed" if entry.get("via") else entry.get("error", "")
        request = f"{entry['method']:7} {mask(entry['url'])}"
        print(
            paint(clock, DIM), paint(f"{status:7}", *style), request, paint(note, DIM)
        )

    with file.open() as lines:
        for line in deque(lines, 30):
            show(line)

        pending = ""
        while args.follow:
            pending += lines.readline()

            if pending.endswith("\n"):
                show(pending)
                pending = ""
            else:
                time.sleep(0.5)


def runs(args):
    files(args, "runs")


def notes(args):
    """Notes and findings: stdin extends (add) or replaces (write) a file."""
    files(args, "notes")
