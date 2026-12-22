"""Program folders: where they live, who may open them, what they hold."""

import os
import re
import shutil
import sys
import tomllib
from pathlib import Path

from koala.scope import Program, ScopeError
from koala.ui import BOLD, DIM, GREEN, RED, YELLOW, ask, interactive, paint, switch
from koala.ui import pick as menu

DATA = Path(os.environ.get("KOALA_DATA", "/data"))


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


def pick(answer):
    """Lets a person choose a program; the launcher reads the answer file back."""
    names = [name for name, _, _ in visible()]
    if not interactive():
        raise ScopeError("give a program, see: koala list")
    if not names:
        raise ScopeError("no program yet, run: koala new <program>")
    if not re.fullmatch(r"\.pick-\d+", answer):
        raise ScopeError("pick is run by the launcher")
    (DATA / answer).write_text(menu("Which program?", names))


def info(args):
    program = load(args.program)
    print(f"{paint(args.program, BOLD, GREEN)} {paint(program.url, DIM)}".rstrip())
    switches = f"automation {switch(program.automation_allowed)}"
    print(f"  {switches}  AI {switch(program.ai_allowed)}  {program.rate} req/s")
    for title, values in (
        ("in scope", program.include),
        ("out of scope", program.exclude),
        ("assets (read only, not targets)", program.assets),
        ("services (any method, not targets)", program.services),
        ("headers", [f"{name}: {value}" for name, value in program.headers.items()]),
    ):
        print(paint(f"  {title}", BOLD) + ("" if values else paint(" none", DIM)))
        for value in values:
            print(f"    {getattr(value, 'entry', value)}")
    counts = (
        len(list((folder(args.program) / kind).glob("*"))) for kind in ("runs", "notes")
    )
    print("  {} result file(s), {} note(s)".format(*counts))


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
    load(args.program)
    directory = folder(args.program) / kind
    directory.mkdir(exist_ok=True)
    mode = getattr(args, "mode", None)
    names = sorted(path.name for path in directory.iterdir())
    if args.file is None and not mode and names and interactive():
        args.file = menu(f"Which file in {kind}?", names)
    if args.file is None and not mode:
        if not names:
            print(paint(f"nothing in {kind} yet", DIM), file=sys.stderr)
        print(*names, sep="\n", end="\n" if names else "")
    elif args.file is None or Path(args.file).name != args.file:
        raise ScopeError(f"give a file name, see: koala {kind} {args.program}")
    elif mode:
        with (directory / args.file).open(mode) as file:
            file.write(sys.stdin.read())
    else:
        sys.stdout.write((directory / args.file).read_text())


def runs(args):
    files(args, "runs")


def notes(args):
    """Notes and findings: stdin replaces (--write) or extends (--append) a file."""
    files(args, "notes")
