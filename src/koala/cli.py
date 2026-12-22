"""koala: bug bounty tools bound to a program's scope."""

import argparse
import subprocess
import sys
import tomllib

from koala.programs import check, gate, info, notes, pick, programs, remove, runs
from koala.scope import ScopeError
from koala.sheet import assets, new, services
from koala.tools import crawl, fuzz, http, probe, subs
from koala.ui import BOLD, RED, paint, usage

# Commands that take no program.
BARE = {"list": programs, "pick": pick}


def parse():
    parser = argparse.ArgumentParser(prog="koala", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")
    for function, extra in (
        (new, []),
        (info, []),
        (check, ["target"]),
        (assets, []),
        (services, []),
        (remove, []),
        (crawl, ["url"]),
        (fuzz, ["url", "wordlist"]),
        (http, ["url"]),
        (runs, []),
        (notes, []),
        (gate, []),
        (subs, []),
        (probe, []),
    ):
        sub = commands.add_parser(function.__name__)
        sub.add_argument("program")
        for argument in extra:
            sub.add_argument(argument)
        sub.set_defaults(function=function)
        if function is crawl:
            sub.add_argument("--depth", type=int, default=2)
        if function in (runs, notes):
            sub.add_argument("file", nargs="?")
        if function is notes:
            mode = sub.add_mutually_exclusive_group()
            mode.add_argument("--write", dest="mode", action="store_const", const="w")
            mode.add_argument("--append", dest="mode", action="store_const", const="a")
    if sys.argv[1] not in commands.choices:
        raise ScopeError(f"unknown command {sys.argv[1]!r}, see: koala help")
    args, rest = parser.parse_known_args()
    if rest and args.function is not http:
        parser.error(f"unrecognized arguments: {' '.join(rest)}")
    args.curl = rest
    return args


def main():
    if len(sys.argv) < 2 or sys.argv[1] in ("help", "-h", "--help"):
        return usage()
    try:
        if sys.argv[1] in BARE:
            return BARE[sys.argv[1]](*sys.argv[2:]) or 0
        args = parse()
        return args.function(args) or 0
    except (ScopeError, tomllib.TOMLDecodeError, OSError) as error:
        print(paint("koala:", BOLD, RED), error, file=sys.stderr)
        return 2
    except (KeyboardInterrupt, EOFError):
        print(paint("\nkoala:", BOLD, RED), "cancelled", file=sys.stderr)
        return 130
    except subprocess.CalledProcessError as error:
        failure = f"{error.cmd[0]} failed ({error.returncode})"
        print(paint("koala:", BOLD, RED), failure, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
