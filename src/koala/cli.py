"""koala: bug bounty tools bound to a program's scope."""

import argparse
import subprocess
import sys
import tomllib

from koala.catalog import browse
from koala.programs import check, gate, info, log, notes, programs, remove, runs
from koala.rules import rules
from koala.scope import ScopeError
from koala.sheet import allow, new
from koala.tools import crawl, fuzz, http, probe, subs, wordlists
from koala.ui import Usage, report, usage, validate

# What each command runs, and the arguments that follow its words.
COMMANDS = {
    "new": (new, ["program"]),
    "programs": (browse, []),
    "list": (programs, []),
    "info": (info, ["program"]),
    "check": (check, ["program", "target"]),
    "allow": (allow, ["program"]),
    "remove": (remove, ["program"]),
    "rules fetch": (rules, ["program"]),
    "rules show": (rules, ["program"]),
    "rules write": (rules, ["program"]),
    "notes list": (notes, ["program"]),
    "notes show": (notes, ["program", "file"]),
    "notes add": (notes, ["program", "file"]),
    "notes write": (notes, ["program", "file"]),
    "runs list": (runs, ["program"]),
    "runs show": (runs, ["program", "file"]),
    "crawl": (crawl, ["program", "url"]),
    "fuzz": (fuzz, ["program", "url", "wordlist"]),
    "http": (http, ["program", "url"]),
    "proxy log": (log, ["program"]),
    "wordlists list": (wordlists, []),
    "wordlists add": (wordlists, ["url"]),
}
# Steps the launcher runs for its own commands; they are not in the help.
INTERNAL = {
    "gate": (gate, ["program"]),
    "subs": (subs, ["program"]),
    "probe": (probe, ["program"]),
}


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Usage(message, self.prog.split()[1:])


def parse(words):
    if words[0] not in INTERNAL:
        validate(words)

    table = COMMANDS | INTERNAL
    name = next((n for n in (" ".join(words[:2]), words[0]) if n in table), None)

    if name is None:
        raise ScopeError("this command runs on your machine: use the koala launcher")

    function, arguments = table[name]
    parser = Parser(prog=f"koala {name}", add_help=False)

    for argument in arguments:
        parser.add_argument(argument)

    if function is browse:
        parser.add_argument("slug", nargs="?")
    if function is crawl:
        parser.add_argument("--depth", type=int, default=2)
    if function is log:
        parser.add_argument("--follow", action="store_true")

    args, rest = parser.parse_known_args(words[len(name.split()) :])
    if rest and function is not http:
        parser.error(f"{name} takes no {rest[0]!r}")

    args.curl = rest
    args.action = name.split()[-1]
    args.function = function
    return args


def main():
    """Runs a command. Exit codes: 2 refused or not understood, 1 failed, 130 cancelled."""
    if len(sys.argv) < 2 or sys.argv[1] in ("help", "-h", "--help"):
        return usage()

    try:
        args = parse(sys.argv[1:])
        return args.function(args) or 0
    except Usage as error:
        report(error, error.words)
        return 2
    except (ScopeError, tomllib.TOMLDecodeError, OSError) as error:
        report(error)
        return 2
    except (KeyboardInterrupt, EOFError):
        print(file=sys.stderr)
        report("cancelled")
        return 130
    except subprocess.CalledProcessError as error:
        report(f"{error.cmd[0]} failed ({error.returncode})")
        return 1


if __name__ == "__main__":
    sys.exit(main())
