"""Writing a program sheet: its template, its questions, its allow lists."""

import json
import re
import tomllib

from koala.programs import folder, load
from koala.scope import WEB_PORTS, Program, Rule, ScopeError, parse
from koala.ui import (
    BOLD,
    DIM,
    GREEN,
    YELLOW,
    ask,
    ask_list,
    ask_yes,
    interactive,
    paint,
    switch,
)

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

# Not targets: what the pages need to work (scripts, fonts, an API, a login).
# Never test them. Pick them with: koala allow <program>
allowed = {allowed}
# Refused in koala allow, no longer proposed. Remove an entry to see it again.
ignored = {ignored}

# Requests per second, enforced by the proxy across all tools.
rate = {rate}

# Required User-Agent or header, e.g. ["User-Agent: ywh-xxx"].
headers = {headers}
"""


def sheet(**values):
    """A program sheet as TOML; whatever is not given stays empty or off."""
    defaults = {
        "url": "",
        "automation_allowed": False,
        "ai_allowed": False,
        "in_scope": [],
        "out_of_scope": [],
        "allowed": [],
        "ignored": [],
        "rate": 2,
        "headers": [],
    }

    # JSON strings, numbers, booleans and lists of strings are valid TOML.
    fields = {key: json.dumps(value) for key, value in (defaults | values).items()}
    return TEMPLATE.format(**fields)


def ask_rate(answer):
    if not answer.isdigit() or int(answer) < 1:
        raise ValueError("a whole number, at least 1")

    return int(answer)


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
    asked = interactive()
    values = interview() if asked else {}
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(sheet(**values))
    (file.parent / "notes").mkdir(exist_ok=True)
    program = Program(file)

    print(paint(f"✔ created {args.program}/program.toml", BOLD, GREEN))

    if not asked:
        print("fill it in before anything else, both switches are off")
        return

    print(f"  automated tools: {switch(program.automation_allowed)}")
    print(f"  AI assistant: {switch(program.ai_allowed)}")
    scope = f"{len(program.include)} in scope, {len(program.exclude)} excluded"
    print(f"  {scope}, {program.rate} req/s, {len(program.headers)} header(s)")


def candidates(program, log):
    """What the proxy refused and would still refuse, as entries with a count."""
    paths = {}
    for line in log.read_text().splitlines() if log.exists() else ():
        entry = json.loads(line)
        if entry["status"] != "blocked":
            continue

        try:
            host, port, path = parse(entry["url"])
        except ScopeError:
            continue

        if entry["method"] == "CONNECT":
            if program.host_in_scope(host, port):
                continue
        elif path == "/" or program.passes(entry["url"]):
            continue  # a rule cannot mean the home page alone

        name = (host if port in WEB_PORTS else f"{host}:{port}") + path.rstrip("/")

        ignored = any(rule.matches(parse(name)) for rule in program.ignored)

        if not ignored and program.covers(name, [Rule(name)]):  # not excluded
            paths[name] = paths.get(name, 0) + 1

    # Several paths under one first folder are proposed as that folder.
    folders = {}
    for name, count in paths.items():
        folders.setdefault("/".join(name.split("/")[:2]), {})[name] = count

    found = {}
    for folder_name, group in folders.items():
        found[folder_name if len(group) > 1 else next(iter(group))] = sum(
            group.values()
        )

    return sorted(found.items(), key=lambda item: -item[1])


def related(entry, name):
    """An entry typed in place of a proposed one: wider or narrower, not other."""
    if not (Rule(entry).matches(parse(name)) or Rule(name).matches(parse(entry))):
        raise ValueError(f"neither covers nor is covered by {name}")

    return entry


def store(text, key, entries):
    """The sheet with a list replaced where it stands, or added at the end."""
    line = f"{key} = {json.dumps(entries)}"
    new, count = re.subn(rf"(?ms)^{key}\s*=\s*\[.*?\]$", lambda _: line, text)

    return new if count else f"{text.rstrip()}\n\n{line}\n"


def allow(args):
    """Lists what the proxy refused; only a person adds any of it to the sheet.

    A refusal is remembered in the sheet too, so that it is not asked again.
    """
    program = load(args.program)
    file = folder(args.program) / "program.toml"
    text = file.read_text()
    current = [rule.entry for rule in program.allowed]
    print(paint("allowed:", BOLD), ", ".join(current) or "none")
    refused = candidates(program, file.parent / "runs" / "proxy.jsonl")
    asked = interactive()

    if not refused:
        print("nothing refused by the proxy is left to allow")
    elif asked:
        hint = "Allowed is reachable by every tool, and never a target. Keep it narrow."
        print(paint(hint, DIM))

    added, ignored = [], []
    for name, count in refused:
        if any(Rule(entry).matches(parse(name)) for entry in added):
            continue  # a wider entry typed just before covers it

        wide = "" if "/" in name else paint(" (whole host)", YELLOW)
        label = f"{name}{wide} {paint(f'refused {count}x', DIM)}"

        if not asked:
            print(" ", label)
            continue

        answer = ask(f"  {label}  allow (y/N/e to edit)").lower()
        if answer in ("e", "edit"):
            added.append(
                ask("    entry", lambda entry, name=name: related(entry, name), name)
            )
        elif answer in ("y", "yes"):
            added.append(name)
        else:
            ignored.append(name)

    if not added and not ignored:
        return

    before = [rule.entry for rule in program.ignored]
    new = store(text, "allowed", current + added)
    new = store(new, "ignored", before + ignored) if ignored else new
    file.write_text(new)

    try:
        Program(file)
    except (ScopeError, tomllib.TOMLDecodeError):
        file.write_text(text)
        raise

    done = f"✔ {len(added)} added, {len(ignored)} ignored from now on"
    print(paint(done, BOLD, GREEN))
