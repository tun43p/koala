"""What koala shows and asks in a terminal: colours, help, prompts."""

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
            ("programs [slug]", "browse public YesWeHack programs, or show one"),
            ("info <program>", "show a sheet, its folder, files and proxy"),
            ("check <program> <target>", "tell whether a target is in scope"),
            ("allow <program>", "let the pages reach what the proxy refused"),
            ("remove <program>", "delete a program: sheet, results and notes"),
        ),
    ),
    (
        "Rules of a program",
        (
            ("rules fetch <program>", "download the rules of a public program"),
            ("rules show <program>", "print its rules"),
            ("rules write <program>", "replace its rules with stdin"),
            ("rules frenchify <program>", "translate them to French with Claude"),
        ),
    ),
    (
        "Notes of a program",
        (
            ("notes list <program>", "list its notes and findings"),
            ("notes show <program> <file>", "print a note"),
            ("notes edit <program> [file]", "open a note, or the folder, in $EDITOR"),
            ("notes add <program> <file>", "add stdin to the end of a note"),
            ("notes write <program> <file>", "replace a note with stdin"),
        ),
    ),
    (
        "Results of a program",
        (
            ("runs list <program>", "list its saved results"),
            ("runs show <program> <file>", "print a result, e.g. proxy.jsonl"),
        ),
    ),
    (
        "Hunt, through the scope proxy",
        (
            ("recon <program>", "passive subdomains, scope filter, probe"),
            ("crawl <program> <url> [--depth N]", "crawl an application with katana"),
            (
                "fuzz <program> <url> <wordlist>",
                "look for paths with ffuf, wordlist: a file or a name",
            ),
            ("http <program> <url> [curl options]", "send one request with curl"),
        ),
    ),
    (
        "Word lists",
        (
            ("wordlists list", "list the word lists koala fuzz can take by name"),
            ("wordlists add <url>", "download a GitHub repository of word lists"),
        ),
    ),
    (
        "Scope proxy",
        (
            ("proxy start <program>", "start the proxy, e.g. as Burp's upstream"),
            ("proxy stop", "stop the proxy"),
            ("proxy log <program> [--follow]", "show what it let through or refused"),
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

# One example for the commands whose arguments are not obvious.
EXAMPLES = {
    "new": "koala new acme",
    "check": "koala check acme https://app.acme.com/api",
    "rules write": "pbpaste | koala rules write acme",
    "notes show": "koala notes show acme idor.md",
    "notes add": "koala notes add acme idor.md < draft.md",
    "notes write": "koala notes write acme idor.md < draft.md",
    "runs show": "koala runs show acme proxy.jsonl",
    "crawl": "koala crawl acme https://app.acme.com/",
    "fuzz": "koala fuzz acme https://app.acme.com/FUZZ SecLists/Discovery/Web-Content/common.txt",
    "http": "koala http acme https://app.acme.com/api/me -H 'Accept: */*'",
    "proxy start": "koala proxy start acme",
    "wordlists add": "koala wordlists add https://github.com/danielmiessler/SecLists",
}


class Usage(Exception):
    """A command line that does not fit the help: what is wrong, for which words."""

    def __init__(self, message, words=()):
        super().__init__(message)
        self.words = list(words)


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
        "Every request is checked against the scope and logged in runs/proxy.jsonl.",
        "Program data: ~/.local/share/koala/<program>/ (program.toml, runs/, notes/)",
    ):
        print(paint(line, DIM))


def forms(words):
    """The help's command forms that start with these words, as (words, arguments)."""
    found = []
    for _, commands in HELP:
        for form, _ in commands:
            tokens = form.split()
            cut = next(
                (at for at, token in enumerate(tokens) if token[0] in "<["), len(tokens)
            )

            if tokens[: len(words)] == list(words):
                found.append((tokens[:cut], tokens[cut:]))

    return found


def validate(words):
    """Checks a command line against the help, the one list of command forms."""
    group = forms(words[:1])

    if not group:
        raise Usage(f"unknown command {words[0]!r}", ["help"])

    match = [form for form in group if words[: len(form[0])] == form[0]]

    if not match:
        actions = ", ".join(literal[1] for literal, _ in group)
        given = f"has no action {words[1]!r}" if words[1:] else "needs an action"
        raise Usage(f"{words[0]} {given}, one of: {actions}", words[:1])

    literal, arguments = match[0]
    required = [token for token in arguments if token.startswith("<")]
    given = [word for word in words[len(literal) :] if not word.startswith("-")]
    name = " ".join(literal)
    extra = []

    if len(given) < len(required):
        missing = " and ".join(required[len(given) :])
        raise Usage(f"{name} is missing {missing}", literal)
    # Forms with options or free arguments are left to the parser.
    if all(re.fullmatch(r"<\w+>|\[\w+\]", token) for token in arguments):
        extra = words[len(literal) + len(arguments) :][:1]

    if extra:
        extra = extra[0]
        raise Usage(f"{name} takes no {extra!r}", literal)


def report(problem, words=()):
    """Every koala error, in one shape, on stderr.

    koala: <problem>
    usage: koala <form>      for each form of the command, when it was misused
    example: koala ...       when the help has one
    """
    print(paint("koala:", BOLD, RED), problem, file=sys.stderr)

    for literal, arguments in forms(words) if words else ():
        form = " ".join(["koala", *literal, *arguments])
        print(paint("usage:", DIM), form, file=sys.stderr)

    example = EXAMPLES.get(" ".join(words))
    if example:
        print(paint(f"example: {example}", DIM), file=sys.stderr)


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


def ask_yes(label, default=False):
    answer = ask(f"{label} ({'Y/n' if default else 'y/N'})").lower()
    return answer in ("y", "yes") if answer else default
