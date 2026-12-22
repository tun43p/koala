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

# Not targets, only what the pages need to work. Never test them.
# assets: files a browser loads (scripts, fonts), GET only: koala assets
# services: what the pages call (API, login, captcha), any method: koala services
assets = {assets}
services = {services}

# Requests per second, enforced by the proxy across all tools.
rate = {rate}

# Required User-Agent or header, e.g. ["User-Agent: ywh-xxx"].
headers = {headers}
"""
# What each allow list lets through, said to the person who fills it.
LISTS = {
    "assets": "An asset can be read (GET) by every tool, and is never a target.",
    "services": "A service takes any method from every tool, and is never a target.",
}


def sheet(**values):
    """A program sheet as TOML; whatever is not given stays empty or off."""
    defaults = {
        "url": "",
        "automation_allowed": False,
        "ai_allowed": False,
        "in_scope": [],
        "out_of_scope": [],
        "assets": [],
        "services": [],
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


def candidates(program, log, key):
    """What the proxy refused and would still refuse, as entries with a count."""
    found = {}
    for line in log.read_text().splitlines() if log.exists() else ():
        entry = json.loads(line)
        method = entry["method"]
        if entry["status"] != "blocked":
            continue
        if key == "assets" and method not in ("GET", "HEAD", "CONNECT"):
            continue
        try:
            host, port, path = parse(entry["url"])
        except ScopeError:
            continue
        if method == "CONNECT":
            if program.host_in_scope(host, port):
                continue
        elif path == "/" or program.passes(method, entry["url"]):
            continue  # a rule cannot mean the home page alone
        # A folder of files for an asset, the exact path for a service.
        depth = 2 if key == "assets" else None
        name = host if port in WEB_PORTS else f"{host}:{port}"
        name += "/".join(path.split("/")[:depth]).rstrip("/")
        if program.allowed(name, [Rule(name)]):  # not excluded
            found[name] = found.get(name, 0) + 1
    return sorted(found.items(), key=lambda item: -item[1])


def allow(args, key):
    """Lists what the proxy refused; only a person adds any of it to the sheet."""
    program = load(args.program)
    file = folder(args.program) / "program.toml"
    text = file.read_text()
    current = tomllib.loads(text).get(key, [])
    print(paint(f"{key}:", BOLD), ", ".join(current) or "none")
    refused = candidates(program, file.parent / "runs" / "proxy.jsonl", key)
    if not refused:
        print(f"nothing refused by the proxy could go in {key}")
        return
    asked = interactive()
    if asked:
        print(paint(f"{LISTS[key]} Keep it narrow.", DIM))
    added = []
    for name, count in refused:
        wide = "" if "/" in name else paint(" (whole host)", YELLOW)
        label = f"{name}{wide} {paint(f'refused {count}x', DIM)}"
        if not asked:
            print(" ", label)
        elif ask_yes(f"  {label}  allow"):
            added.append(name)
    if not added:
        return
    # Replace the key where it stands, or add it to an older sheet.
    line = f"{key} = {json.dumps(current + added)}"
    new, count = re.subn(rf"(?ms)^{key}\s*=\s*\[.*?\]$", lambda _: line, text)
    file.write_text(new if count else f"{text.rstrip()}\n\n{line}\n")
    try:
        Program(file)
    except (ScopeError, tomllib.TOMLDecodeError):
        file.write_text(text)
        raise
    print(paint(f"✔ {len(added)} added to {key} in the sheet", BOLD, GREEN))


def assets(args):
    allow(args, "assets")


def services(args):
    allow(args, "services")
