"""A program's rules, downloaded from its YesWeHack page."""

import datetime
import json
import os
import re
import shutil
import sys
import urllib.error
import urllib.request
from html.parser import HTMLParser

from koala.programs import folder, load
from koala.scope import ScopeError
from koala.ui import BOLD, GREEN, paint

API = "https://api.yeswehack.com/programs/"
PAGE = r"https://(?:www\.)?yeswehack\.com/programs/([\w-]+)/?"
# YesWeHack writes a scope's alternatives as one group, e.g.
# www.acme.(fr|de) or (api|auth).acme.com; each expands to a concrete entry.
GROUP = re.compile(r"\(([^()]*)\)")
# The reward grids of a program, by asset value, then the severities of each.
GRIDS = ("default", "very_low", "low", "medium", "high", "critical")
LEVELS = ("low", "medium", "high", "critical")


def expand(entry):
    """Expand a YesWeHack scope's (a|b|c) groups into concrete entries."""
    match = GROUP.search(entry)
    if not match:
        return [entry]

    before, after = entry[: match.start()], entry[match.end() :]
    return [
        expanded
        for option in match.group(1).split("|")
        for expanded in expand(before + option + after)
    ]


class Images(HTMLParser):
    def __init__(self):
        super().__init__()
        self.found = []

    def handle_starttag(self, tag, attrs):
        if tag == "img":
            self.found.append(dict(attrs))


def images(data):
    """(attachment, file name, address) of each picture of the rules."""
    parser = Images()
    parser.feed(data.get("rules_html") or "")

    for number, image in enumerate(parser.found):
        attachment = image.get("data-attachment") or str(number)
        name = re.sub(r"[^\w.-]+", "-", image.get("alt") or "image").strip("-.")
        yield attachment, f"{attachment}-{name}", image.get("src") or ""


ITEM = r"\s*([-*+]|\d+\.) "


def tidy(text, title):
    """One title, the page's headings a level below it, blank lines where due."""
    shift = "#" * bool(re.search(r"^# ", text, re.MULTILINE))
    lines, fenced = [f"# {title}"], False

    def add(line):
        # Never two blank lines in a row, except in a code block.
        if line or fenced or lines[-1]:
            lines.append(line)

    for line in text.splitlines():
        line = line.rstrip()
        fence = line.lstrip().startswith(("```", "~~~"))

        if not fenced and not fence and re.match(r"#{1,6} ", line):
            add("")
            add(line if line.startswith("######") else shift + line)
            add("")
        elif not fenced and re.match(ITEM, line) and not re.match(ITEM, lines[-1]):
            add("")
            add(line)
        else:
            add(line)

        fenced ^= fence

    return "\n".join(lines).strip()


def render(data, url, day):
    """The rules as Markdown, then what the page shows beside them."""
    text = tidy(data.get("rules") or "", data.get("title") or "Rules")
    loose = []

    # The Markdown marks the place of a picture as {YWH-P<attachment>}.
    for attachment, name, _ in images(data):
        mark, link = f"{{YWH-P{attachment}}}", f"![{name}](images/{name})"
        text = text.replace(mark, link) if mark in text else text
        loose += [] if link in text else [link]

    rewards = []
    for key in GRIDS:
        grid = data.get(f"reward_grid_{key}") or {}
        amounts = [
            f"{level} {grid[f'bounty_{level}']}"
            for level in LEVELS
            if grid.get(f"bounty_{level}") is not None
        ]
        if amounts:
            asset = "default" if key == "default" else f"asset value {key}"
            rewards.append(f"- {asset}: {', '.join(amounts)}")

    currency = (data.get("business_unit") or {}).get("currency") or "amounts"
    sections = (
        ("Images", loose),
        (
            "Scopes",
            [
                f"- `{scope.get('scope')}` ({scope.get('scope_type_name')}, "
                f"asset value {scope.get('asset_value')})"
                for scope in data.get("scopes") or []
            ],
        ),
        ("Out of scope", [f"- {item}" for item in data.get("out_of_scope") or []]),
        (
            "Qualifying vulnerabilities",
            [f"- {item}" for item in data.get("qualifying_vulnerability") or []],
        ),
        (
            "Non-qualifying vulnerabilities",
            [f"- {item}" for item in data.get("non_qualifying_vulnerability") or []],
        ),
        (f"Rewards ({currency})", rewards),
        ("Account access", [data.get("account_access") or ""]),
        ("Required User-Agent", [data.get("user_agent") or ""]),
        (
            "Source",
            [
                f"- Page: {url}",
                f"- Last update: {data.get('last_update_at')}",
                f"- Downloaded: {day}",
            ],
        ),
    )

    for title, lines in sections:
        if any(lines):
            text += f"\n\n## {title}\n\n" + "\n".join(lines)

    return text.strip() + "\n"


def download(url):
    """A public YesWeHack program, as the platform's API describes it."""
    page = re.fullmatch(PAGE, url)

    if not page:
        raise ScopeError(
            "the sheet's url is not a YesWeHack program page, "
            "as https://yeswehack.com/programs/<name>"
        )

    try:
        with urllib.request.urlopen(API + page[1]) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        raise ScopeError(
            f"YesWeHack answered {error.code}: only public programs can be "
            "downloaded, paste the rules with: koala rules write <program>"
        ) from error


def save(name, url, data):
    """Writes rules/rules.md and its pictures, in place of an earlier copy."""
    directory = folder(name) / "rules"
    shutil.rmtree(directory, ignore_errors=True)
    (directory / "images").mkdir(parents=True)
    (directory / "rules.md").write_text(render(data, url, datetime.date.today()))
    count = 0

    # The addresses are signed and expire: the pictures are saved now.
    for _, file, address in images(data):
        if address.startswith("https://"):
            with urllib.request.urlopen(address) as response:
                (directory / "images" / file).write_bytes(response.read())
            count += 1

    saved = f"✔ saved {name}/rules/rules.md and {count} image(s)"
    print(paint(saved, BOLD, GREEN))


def rules(args):
    """Download a public program's rules and pictures, show them, or paste them."""
    program = load(args.program)
    directory = folder(args.program) / "rules"
    file = directory / "rules.md"

    if args.action == "show":
        if not file.exists():
            raise ScopeError(f"no rules yet, run: koala rules fetch {args.program}")

        sys.stdout.write(file.read_text())
    elif args.action == "write":
        # The rules decide what is allowed: an agent reads them, never writes them.
        if os.environ.get("KOALA_AGENT"):
            raise ScopeError("only the user writes the rules of a program")

        directory.mkdir(exist_ok=True)
        file.write_text(sys.stdin.read())
    else:
        save(args.program, program.url, download(program.url))
