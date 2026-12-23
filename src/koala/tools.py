"""The hunting commands: each tool runs behind the scope proxy."""

import datetime
import json
import re
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.request
from collections import Counter

from koala.programs import WORDLISTS, automated, folder, load
from koala.scope import WEB_PORTS, ScopeError
from koala.ui import BOLD, DIM, GREEN, YELLOW, paint, status

PROXY = "http://koala-proxy:8080"
WORDLIST = "/wordlist"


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


def subs(args):
    """Passive subdomains from third-party sources: nothing touches the target."""
    program = automated(args.program)
    targets = set()

    for rule in program.include:
        if not rule.wildcard:
            targets.add(rule.entry)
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
    start = time.time()

    run(
        ["httpx", "-duc", "-silent", "-json", "-title", "-tech-detect"]
        + [
            "-status-code",
            "-location",
            "-t",
            str(program.rate),
            "-rl",
            str(program.rate),
        ]
        + ["-proxy", PROXY, "-l", str(targets), "-o", str(out)],
        stdout=subprocess.DEVNULL,
    )

    # A host the proxy could not reach looks like a 502 to httpx: the proxy's
    # log says which answers were its own.
    failed = {}
    for line in (out.parent / "proxy.jsonl").read_text().splitlines():
        entry = json.loads(line)
        if entry["status"] == "error" and entry["time"] >= start:
            failed[entry["url"].rstrip("/")] = entry.get("error", "")

    hosts = [json.loads(line) for line in out.read_text().splitlines()]
    for host in hosts:
        url = host.get("url", "")

        if url.rstrip("/") in failed:
            host["unreachable"] = failed[url.rstrip("/")]
            print(paint("unreachable", YELLOW), url, paint(host["unreachable"], DIM))
        else:
            title = paint(host.get("title", ""), DIM)
            print(status(host.get("status_code")), paint(url, BOLD), title)

    out.write_text("".join(json.dumps(host) + "\n" for host in hosts))

    saved(out)


def crawl(args):
    program = automated(args.program)
    if not program.in_scope(args.url):
        raise ScopeError(f"out of scope: {args.url}")

    out = output(args.program, "urls.txt")

    run(
        ["katana", "-duc", "-silent", "-u", args.url, "-d", str(args.depth), "-jc"]
        + ["-dr", "-c", str(program.rate), "-p", "1", "-rl", str(program.rate)]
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
        [
            "ffuf",
            "-noninteractive",
            "-s",
            "-t",
            str(program.rate),
            "-rate",
            str(program.rate),
        ]
        + ["-x", PROXY, "-u", args.url, "-w", WORDLIST]
        + ["-fr", "koala: blocked", "-of", "json", "-o", str(out)],
        stdout=subprocess.DEVNULL,
    )

    hits = json.loads(out.read_text())["results"]

    # A site that answers every path alike buries the real hits: hide that answer.
    def shape(hit):
        return hit["status"], hit["length"], hit["words"]

    shapes = Counter(map(shape, hits))
    common, count = shapes.most_common(1)[0] if hits else (None, 0)
    noise = count > 10 and count * 2 > len(hits)

    for hit in hits:
        if not noise or shape(hit) != common:
            print(status(hit["status"]), paint(f"{hit['length']:>7}", DIM), hit["url"])

    if noise:
        same = f"{count} identical answers hidden ({common[0]}, {common[1]} bytes)"
        print(paint(f"{same}: the site answers any path that way", DIM))

    saved(out)


def wordlists(args):
    """Word lists for koala fuzz: list them, or download a GitHub repository."""
    WORDLISTS.mkdir(parents=True, exist_ok=True)

    if args.action == "list":
        names = sorted(path.name + "/" * path.is_dir() for path in WORDLISTS.iterdir())

        if not names:
            hint = "no word list yet, see: koala wordlists add"
            print(paint(hint, DIM), file=sys.stderr)

        print(*names, sep="\n", end="\n" if names else "")
        return

    page = re.fullmatch(
        r"https://github\.com/([\w.-]+)/([\w.-]+?)(?:\.git)?/?", args.url
    )

    if not page:
        raise ScopeError(
            "give a GitHub repository, as https://github.com/<owner>/<name>"
        )

    target = WORDLISTS / page[2]
    print(paint(f"downloading {page[1]}/{page[2]}, this can take a while", DIM))

    # The default branch as one archive, unpacked without its top folder.
    archive = f"https://github.com/{page[1]}/{page[2]}/archive/HEAD.tar.gz"
    with (
        urllib.request.urlopen(archive) as response,
        tarfile.open(fileobj=response, mode="r|gz") as tar,
    ):
        shutil.rmtree(target, ignore_errors=True)
        count = 0

        for member in tar:
            member.name = member.name.partition("/")[2]

            if member.name:
                tar.extract(member, target, filter="data")
                count += member.isfile()

    print(paint(f"✔ saved {count} files in wordlists/{target.name}", BOLD, GREEN))


def http(args):
    """One manual request, through the proxy like everything else."""
    if not load(args.program).in_scope(args.url):
        raise ScopeError(f"out of scope: {args.url}")

    command = ["curl", "-sS", "-i", "--proxy", PROXY, *args.curl, args.url]
    return subprocess.run(command, check=False, stdin=subprocess.DEVNULL).returncode
