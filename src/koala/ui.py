"""What koala shows and asks in a terminal: colours, help, prompts, menus."""

import os
import re
import sys
import time
import tomllib
from pathlib import Path

from koala.scope import ScopeError

# The launcher sets KOALA_COLOR when its own output is a terminal.
COLOR = bool(os.environ.get("KOALA_COLOR"))
BOLD, DIM, RED, GREEN, YELLOW, CYAN = 1, 2, 31, 32, 33, 36

FACE = r"""
   .-'''-.           .-'''-.
  /  .-.  \.-'''''-./  .-.  \
 |  (   )  '       '  (   )  |
  \  '-'               '-'  /
   '-.     (o)   (o)     .-'
      |       ___       |
      |      (###)      |
       \      '-'      /
        '-.  \___/  .-'
           '-------'
"""
WORD = r"""
 _               _
| | _____   __ _| | __ _
| |/ / _ \ / _` | |/ _` |
|   < (_) | (_| | | (_| |
|_|\_\___/ \__,_|_|\__,_|
"""
EYE_ROW = 4
HELP = (
    (
        "Program",
        (
            ("new <program>", "create the program sheet, step by step"),
            ("list", "list your program sheets"),
            ("info <program>", "show a sheet, its files and its proxy"),
            ("check <program> <target>", "tell whether a target is in scope"),
            ("assets <program>", "let the browser load what the proxy refused"),
            ("services <program>", "let the pages call what they depend on"),
            ("notes <program> [file]", "list notes and findings, or print one"),
            (
                "notes <program> <file> --append",
                "add stdin to a note (--write replaces)",
            ),
            ("runs <program> [file]", "list saved results, or print one"),
            ("remove <program>", "delete a program: sheet, results and notes"),
        ),
    ),
    (
        "Hunt, through the scope proxy",
        (
            ("recon <program>", "passive subdomains, scope filter, probe"),
            ("crawl <program> <url> [--depth N]", "crawl an application with katana"),
            (
                "fuzz <program> <url> <wordlist>",
                "look for paths with ffuf (FUZZ keyword)",
            ),
            ("http <program> <url> [curl options]", "send one request with curl"),
            ("proxy <program>", "start the proxy, e.g. as Burp's upstream"),
            ("stop", "stop the proxy"),
        ),
    ),
    (
        "Setup",
        (
            ("install", "build the image, link ~/.local/bin/koala"),
            ("build", "rebuild the image after a code change"),
            ("uninstall", "remove koala from Podman, keep the data"),
            ("help", "show this help"),
        ),
    ),
)


def paint(text, *codes):
    if not COLOR:
        return str(text)
    return f"\033[{';'.join(map(str, codes))}m{text}\033[0m"


def status(code):
    """An HTTP status, coloured by class."""
    color = {2: GREEN, 3: CYAN, 4: YELLOW, 5: RED}.get(int(code or 0) // 100, DIM)
    return paint(code, BOLD, color)


def switch(on):
    return paint("on", GREEN) if on else paint("off", YELLOW)


def face(eyes="o"):
    """The koala, one string per row, padded so that text can follow it."""
    rows = []
    for row in FACE.strip("\n").replace("(o)", f"({eyes})").splitlines():
        row = row.ljust(34)
        if COLOR:
            # Only the terminal's own palette, so that it follows the theme:
            # dim fur, bold eyes and nose.
            row = re.sub(
                r"\((?:###|[o-])\)",
                lambda token: f"\033[0;{BOLD}m{token[0]}\033[0;{DIM}m",
                row,
            )
            row = f"\033[{DIM}m{row}\033[0m"
        rows.append(row)
    return rows


def banner():
    project = Path(__file__).parents[2] / "pyproject.toml"
    version = tomllib.loads(project.read_text())["project"]["version"]
    word = WORD.strip("\n").splitlines()
    for index, row in enumerate(face()):
        if 2 <= index < 7:
            row += paint(word[index - 2], BOLD, GREEN)
        elif index == 8:
            row += f"scope-bound bug bounty toolbox, v{version}"
        print(row if COLOR else row.rstrip())
    if not COLOR:
        return
    # Two blinks: redraw the eye row in place, then come back below the koala.
    up = len(face()) - EYE_ROW
    for eyes in "-o-o":
        time.sleep(0.15)
        sys.stdout.write(f"\033[{up}A\r{face(eyes)[EYE_ROW]}\033[{up}B\r")
        sys.stdout.flush()


def usage():
    banner()
    width = max(len(command) for _, commands in HELP for command, _ in commands)
    for title, commands in HELP:
        print("\n" + paint(title.upper(), BOLD))
        for command, text in commands:
            name, _, arguments = command.partition(" ")
            pad = " " * (width - len(command))
            print(f"  {paint(name, BOLD, GREEN)} {paint(arguments, CYAN)}{pad}  {text}")
    print()
    for line in (
        "In a terminal, leave <program> or [file] out to pick it from a list.",
        "Every request is checked against the scope and logged in runs/proxy.jsonl.",
        "Program data: ~/.local/share/koala/<program>/ (program.toml, runs/, notes/)",
    ):
        print(paint(line, DIM))


def interactive():
    """A person at a terminal: the only one koala asks or lets choose."""
    return sys.stdin.isatty() and not os.environ.get("KOALA_AGENT")


def ask(label, check=None, default=None):
    """One answer, asked again until check accepts it."""
    hint = f" [{default}]" if default is not None else ""
    while True:
        answer = input(f"{paint(label, BOLD)}{hint}: ").strip()
        if not answer and default is not None:
            return default
        try:
            return check(answer) if check and answer else answer
        except (ScopeError, ValueError) as error:
            print(paint(f"  ✘ {error}", RED))


def ask_list(label, check):
    """Answers until an empty line; each one is validated as it is typed."""
    print(paint(label, BOLD), paint("(one per line, empty line to finish)", DIM))
    answers = []
    while answer := ask("  +", lambda value: check(value) and value):
        answers.append(answer)
    return answers


def ask_yes(label):
    return ask(f"{label} (y/N)").lower() in ("y", "yes")


def pick(title, options):
    """A menu driven by the arrow keys; returns the chosen option."""
    import termios
    import tty

    keyboard = sys.stdin.fileno()
    before = termios.tcgetattr(keyboard)
    index = 0
    print(paint(title, BOLD), paint("(↑/↓ then Enter, q to cancel)", DIM))
    try:
        tty.setcbreak(keyboard)
        while True:
            for position, option in enumerate(options):
                row = f"  {option}"
                if position == index:
                    row = paint(f"❯ {option}", BOLD, GREEN)
                sys.stdout.write(f"\r\033[K{row}\n")
            sys.stdout.flush()
            key = os.read(keyboard, 3)
            if key in (b"\r", b"\n"):
                return options[index]
            if key in (b"q", b"\x1b", b"\x03"):
                raise KeyboardInterrupt
            if key in (b"\x1b[A", b"k"):
                index = (index - 1) % len(options)
            elif key in (b"\x1b[B", b"j"):
                index = (index + 1) % len(options)
            sys.stdout.write(f"\033[{len(options)}A")
    finally:
        termios.tcsetattr(keyboard, termios.TCSADRAIN, before)
