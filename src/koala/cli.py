"""koala: bug bounty tools bound to a program's scope."""

import argparse
import datetime
import json
import os
import re
import subprocess
import sys
import time
import tomllib
from pathlib import Path

from koala.scope import WEB_PORTS, Program, Rule, ScopeError

DATA = Path(os.environ.get("KOALA_DATA", "/data"))
PROXY = "http://koala-proxy:8080"
WORDLIST = "/wordlist"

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
            ("check <program> <target>", "tell whether a target is in scope"),
            ("notes <program> [file]", "list notes and findings, or print one"),
            (
                "notes <program> <file> --append",
                "add stdin to a note (--write replaces)",
            ),
            ("runs <program> [file]", "list saved results, or print one"),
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


TEMPLATE = """\
# Copy the rules from the program page. Unknown keys are rejected.
url = {url}

# Set to true once you have read the rules AND checked that automated tools
# are allowed. Back to false as soon as the program closes or changes.
automation_allowed = {automation_allowed}

# Set to true once you have checked that the program lets you share its
# information with a hosted AI assistant.
ai_allowed = {ai_allowed}

# "app.example.com", "*.example.com" (not example.com itself),
# "example.com/api" (that path and below), "example.com:8443".
# An exclusion always wins over an inclusion.
in_scope = {in_scope}
out_of_scope = {out_of_scope}

# Requests per second, enforced by the proxy across all tools.
rate = {rate}

# Required User-Agent or header, e.g. ["User-Agent: ywh-xxx"].
headers = {headers}
"""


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


def output(name, kind):
    runs = folder(name) / "runs"
    runs.mkdir(exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    return runs / f"{stamp}-{kind}"


def saved(out):
    print(paint(f"saved: {out.name}", DIM))


def run(command, **options):
    print(paint("+ " + " ".join(command), DIM), file=sys.stderr)
    return subprocess.run(
        command, check=True, text=True, stdin=subprocess.DEVNULL, **options
    )


def sheet(**values):
    """A program sheet as TOML; whatever is not given stays empty or off."""
    defaults = {
        "url": "",
        "automation_allowed": False,
        "ai_allowed": False,
        "in_scope": [],
        "out_of_scope": [],
        "rate": 2,
        "headers": [],
    }
    # JSON strings, numbers, booleans and lists of strings are valid TOML.
    fields = {key: json.dumps(value) for key, value in (defaults | values).items()}
    return TEMPLATE.format(**fields)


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


def ask_rate(answer):
    if not answer.isdigit() or int(answer) < 1:
        raise ValueError("a whole number, at least 1")
    return int(answer)


def ask_yes(label):
    return ask(f"{label} (y/N)").lower() in ("y", "yes")


def interview():
    print(paint("Answer from the program page. Enter keeps a default.", DIM))
    return {
        "url": ask("Program page URL"),
        "in_scope": ask_list("In scope, e.g. app.example.com, *.example.com", Rule),
        "out_of_scope": ask_list("Out of scope, e.g. app.example.com/billing", Rule),
        "rate": ask("Requests per second", ask_rate, default=2),
        "headers": ask_list(
            "Required headers, e.g. User-Agent: ywh-you", Program.header
        ),
        "automation_allowed": ask_yes("Do the rules allow automated tools?"),
        "ai_allowed": ask_yes("Do the rules allow a hosted AI assistant?"),
    }


def new(args):
    file = folder(args.program) / "program.toml"
    if file.exists():
        raise ScopeError(f"already exists: {args.program}/program.toml")
    # Only a person at a terminal fills the sheet in; an agent gets it locked.
    interactive = sys.stdin.isatty() and not os.environ.get("KOALA_AGENT")
    values = interview() if interactive else {}
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(sheet(**values))
    (file.parent / "notes").mkdir(exist_ok=True)
    program = Program(file)
    print(paint(f"✔ created {args.program}/program.toml", BOLD, GREEN))
    if not interactive:
        print("fill it in before anything else, both switches are off")
        return
    for label, on in (
        ("automated tools", program.automation_allowed),
        ("AI assistant", program.ai_allowed),
    ):
        print(f"  {label}: {paint('on', GREEN) if on else paint('off', YELLOW)}")
    scope = f"{len(program.include)} in scope, {len(program.exclude)} excluded"
    print(f"  {scope}, {program.rate} req/s, {len(program.headers)} header(s)")


def programs():
    """Every sheet with its switches; an agent only sees those open to AI."""
    agent = os.environ.get("KOALA_AGENT")
    for file in sorted(DATA.glob("*/program.toml")):
        name = paint(file.parent.name, BOLD)
        try:
            program = Program(file)
        except (ScopeError, tomllib.TOMLDecodeError) as error:
            if not agent:
                print(name, paint(f"invalid sheet: {error}", RED))
            continue
        if agent and not program.ai_allowed:
            continue
        switches = "  ".join(
            f"{label} {paint('on', GREEN) if on else paint('off', YELLOW)}"
            for label, on in (
                ("automation", program.automation_allowed),
                ("AI", program.ai_allowed),
            )
        )
        scope = f"{len(program.include)} in scope, {len(program.exclude)} excluded"
        print(f"{name}  {switches}  {paint(scope, DIM)}")


def gate(args):
    load(args.program)


def check(args):
    ok = load(args.program).in_scope(args.target)
    print(
        paint("✔ in scope", BOLD, GREEN) if ok else paint("✘ OUT OF SCOPE", BOLD, RED)
    )
    return 0 if ok else 1


def subs(args):
    """Passive subdomains from third-party sources: nothing touches the target."""
    program = automated(args.program)
    targets = set()
    for entry, rule in zip(program.entries, program.include):
        if not rule.wildcard:
            targets.add(entry)
            continue
        found = run(
            ["subfinder", "-duc", "-silent", "-d", rule.host[2:]],
            stdout=subprocess.PIPE,
        ).stdout.split()
        port = "" if rule.port in WEB_PORTS else f":{rule.port}"
        targets.update(host + port + rule.path for host in found)
    kept = sorted(target for target in targets if program.in_scope(target))
    dropped = paint(f"{len(targets) - len(kept)} dropped", DIM)
    print(f"{paint(len(kept), BOLD, GREEN)} target(s) in scope, {dropped}")
    output(args.program, "targets.txt").write_text("".join(f"{t}\n" for t in kept))


def probe(args):
    program = automated(args.program)
    targets = max((folder(args.program) / "runs").glob("*-targets.txt"))
    if not targets.read_text().strip():
        return
    out = output(args.program, "hosts.jsonl")
    run(
        ["httpx", "-duc", "-silent", "-json", "-title", "-tech-detect"]
        + ["-status-code", "-location", "-t", "1", "-rl", str(program.rate)]
        + ["-proxy", PROXY, "-l", str(targets), "-o", str(out)],
        stdout=subprocess.DEVNULL,
    )
    for line in out.read_text().splitlines():
        host = json.loads(line)
        title = paint(host.get("title", ""), DIM)
        print(status(host.get("status_code")), paint(host.get("url"), BOLD), title)
    saved(out)


def crawl(args):
    program = automated(args.program)
    if not program.in_scope(args.url):
        raise ScopeError(f"out of scope: {args.url}")
    out = output(args.program, "urls.txt")
    run(
        ["katana", "-duc", "-silent", "-u", args.url, "-d", str(args.depth), "-jc"]
        + ["-dr", "-c", "1", "-p", "1", "-rl", str(program.rate)]
        + ["-proxy", PROXY, "-o", str(out)],
        stdout=subprocess.DEVNULL,
    )
    # katana also lists links the proxy refused: keep what is in scope.
    urls = [u for u in out.read_text().splitlines() if program.in_scope(u)]
    out.write_text("".join(f"{url}\n" for url in urls))
    print(*urls, sep="\n")
    saved(out)


def fuzz(args):
    program = automated(args.program)
    if (
        args.url.count("FUZZ") != 1
        or "FUZZ" not in args.url.split("://")[-1].partition("/")[2]
    ):
        raise ScopeError("FUZZ must appear once, after the host")
    if not program.in_scope(args.url):
        raise ScopeError(f"out of scope: {args.url}")
    out = output(args.program, "fuzz.json")
    # No -ac: its calibration requests ignore -rate.
    run(
        ["ffuf", "-noninteractive", "-s", "-t", "1", "-rate", str(program.rate)]
        + ["-x", PROXY, "-u", args.url, "-w", WORDLIST]
        + ["-fr", "koala: blocked", "-of", "json", "-o", str(out)],
        stdout=subprocess.DEVNULL,
    )
    for hit in json.loads(out.read_text())["results"]:
        print(status(hit["status"]), paint(f"{hit['length']:>7}", DIM), hit["url"])
    saved(out)


def http(args):
    """One manual request, through the proxy like everything else."""
    if not load(args.program).in_scope(args.url):
        raise ScopeError(f"out of scope: {args.url}")
    command = ["curl", "-sS", "-i", "--proxy", PROXY, *args.curl, args.url]
    return subprocess.run(command, check=False, stdin=subprocess.DEVNULL).returncode


def files(args, kind):
    load(args.program)
    directory = folder(args.program) / kind
    directory.mkdir(exist_ok=True)
    mode = getattr(args, "mode", None)
    if args.file is None and not mode:
        print(*sorted(p.name for p in directory.iterdir()), sep="\n")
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


def main():
    if len(sys.argv) < 2 or sys.argv[1] in ("help", "-h", "--help"):
        return usage()
    if sys.argv[1] == "list":
        return programs()
    parser = argparse.ArgumentParser(prog="koala", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")
    for function, extra in (
        (new, []),
        (check, ["target"]),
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
        unknown = f"unknown command {sys.argv[1]!r}, see: koala help"
        print(paint("koala:", BOLD, RED), unknown, file=sys.stderr)
        return 2
    args, rest = parser.parse_known_args()
    if rest and args.function is not http:
        parser.error(f"unrecognized arguments: {' '.join(rest)}")
    args.curl = rest
    try:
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
