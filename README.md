# Koala

AI-assisted bug bounty toolbox. Every tool runs in a Podman container whose only
way out is a proxy that enforces the scope of the program.

Use it only on targets you are authorised to test, within the rules of the
program and the
[YesWeHack Code of Conduct](./docs/yeswehack/code-of-conduct.md).

## Table of contents

- [Koala](#koala)
  - [Table of contents](#table-of-contents)
  - [Download](#download)
  - [Install](#install)
  - [Usage](#usage)
  - [Program sheet](#program-sheet)
  - [How it works](#how-it-works)
  - [Claude Code](#claude-code)
  - [Limits](#limits)
  - [Tests](#tests)
  - [Authors](#authors)
  - [License](#license)

## Download

```bash
git clone git@github.com:tun43p/koala.git
```

## Install

Requirements on the host:

- [Podman](https://podman.io), for everything koala runs.
- [Burp Suite](https://portswigger.net/burp), Community or Professional, for
  manual testing and for Claude to work through it. See
  [Claude Code](#claude-code) for its setup. The `koala` commands work without
  it.

```bash
podman machine start
./koala install
```

`koala install` builds the image and links `koala` in `~/.local/bin`. After a
change to the code, `koala build` rebuilds the image.

## Usage

```bash
koala new acme                                  # create the program sheet
koala list                                      # your program sheets
koala programs                                  # browse public YesWeHack programs
koala programs dojo                             # one program's scopes and rewards
koala rules fetch acme                          # download the program's rules
koala rules show acme                           # print them
koala rules frenchify acme                      # translate them to French
koala check acme https://app.acme.com/login     # in scope or not
koala recon acme                                # subfinder, scope filter, httpx
koala crawl acme https://app.acme.com/          # katana
koala fuzz acme https://app.acme.com/FUZZ words.txt  # ffuf, a file or a word list
koala wordlists add https://github.com/danielmiessler/SecLists  # download lists
koala wordlists list                            # the lists fuzz finds by name
koala http acme https://app.acme.com/api -X POST -d 'a=1'  # one curl request
koala runs list acme                            # list saved results
koala runs show acme proxy.jsonl                # every request sent or refused
koala notes edit acme idor.md                   # write a note in $EDITOR
koala notes list acme                           # list notes and findings
koala notes show acme idor.md                   # print one
koala notes add acme idor.md < draft.md         # or write, to replace it
koala proxy start acme                          # start the proxy for Burp
koala proxy log acme --follow                   # watch what passes or is refused
koala info acme                                 # the sheet, files and proxy
koala allow acme                                # let pages reach what they need
koala proxy stop                                # stop the proxy
koala remove acme                               # delete a program's data
koala uninstall                                 # remove koala from Podman
koala help                                      # every command, in colours
```

Program data lives in `~/.local/share/koala/programs/<program>/`, outside this
public repository: even the existence of a private program is confidential.
`koala programs` browses the public program directory (rewards, scopes, a
description) to help you pick one; `koala programs <slug>` shows a single one.
It holds `program.toml`, `runs/` (tool results and the proxy log), `notes/`
(your notes and findings, plain files you can edit directly, starting with a
`journal.md` to fill in) and `captures/` (your screenshots and other evidence).
The proxy log never holds a secret: the value of a URL parameter that looks like
one (`token`, `code`, `key`...) is written as `***`.

`koala rules fetch` reads the `url` of the sheet and saves the page of a public
YesWeHack program in `rules/`: `rules.md` holds the rules, the scopes, what
qualifies and the reward grid, with its pictures in `rules/images/`. `koala new`
does it once the sheet is filled in; a later download replaces the copy, and its
`Source` section says when the program last changed. A private program needs
your session, which koala does not have: paste its rules with
`pbpaste | koala rules write acme`. `koala rules frenchify` writes
`rules/rules.fr.md` with the `claude` CLI on your machine: Claude Haiku, in a
session with no tool, no history and none of your settings. It sends the rules
to an AI, so the sheet must have `ai_allowed = true`. The English text prevails.
The copy is a reading aid: the sheet alone decides what koala lets through.

Word lists live beside it, in `~/.local/share/koala/wordlists/`.
`koala wordlists add` downloads a whole GitHub repository there, in a folder of
its name; a second download replaces it. `koala fuzz` takes a file, or a path
inside that folder such as `SecLists/Discovery/Web-Content/common.txt`, which
Tab completes. Lists built from a program's own paths belong there too, never in
this repository.

Output is coloured in a terminal and plain when piped or when `NO_COLOR` is set.

Every error has the same shape, on stderr: `koala: <problem>`, then the `usage:`
of the command and an `example:` when it was misused. The exit code is 2 when
koala refuses or does not understand a request, 1 when something failed.

`koala install` also links a zsh completion: Tab completes the commands, your
programs, the actions of `notes`, `runs` and `proxy`, and their files. It reads
the data folder directly, without starting a container.

`koala uninstall` removes the image, the networks, the certificate volume and
the link in `~/.local/bin`. It never deletes program data: remove
`~/.local/share/koala` yourself if you no longer need it.

## Program sheet

In a terminal, `koala new` asks for each field of the sheet, checks every scope
entry and header as you type it, and writes `program.toml`. Given the page of a
public YesWeHack program, it first reads what the page lists and proposes each
scope, exclusion and required User-Agent: you keep or drop them one by one, then
add your own. A scope written with YesWeHack's alternation syntax, such as
`www.acme.(fr|de)` or `(api|auth).acme.com`, is expanded to one concrete entry
each. Only web targets (web applications, APIs, wildcards) are proposed; the
page's mobile and desktop apps are listed apart, tested as apps and not through
koala. Enter drops a target and keeps an exclusion. You can still edit the file
afterwards. Run by an AI agent, or without a terminal, it creates the sheet
empty with both switches off.

```toml
automation_allowed = false  # true once the rules allow automated tools
ai_allowed = false          # true once the rules allow a hosted AI assistant
in_scope = ["*.acme.com", "api.acme.io/v1", "dev.acme.io:8443"]
out_of_scope = ["admin.acme.com", "app.acme.com/billing"]
allowed = ["cdn.acme.net", "sso.acme.net"]  # needed by the pages, never tested
rate = 2                    # requests per second, all tools together
headers = ["User-Agent: ywh-yourname"]
```

- Both switches are off by default. `recon`, `crawl` and `fuzz` need
  `automation_allowed`; every command run by an AI agent needs `ai_allowed`.
- An exclusion always wins over an inclusion, whatever the case, encoding
  (`/%62illing`) or slashes (`//billing`).
- `*.acme.com` matches neither `acme.com` nor `evilacme.com`.
- Without a port, an inclusion covers 80 and 443 and an exclusion every port.
- An unknown key is an error: a typo never silently drops an exclusion.
- `allowed` is what in-scope pages need to work without being a target: their
  scripts and fonts, an API outside the scope, a login on another domain, a
  captcha. The proxy lets it through with any method, at the same rate, and
  marks it `"via": "allowed"` in the log. It is not in scope: `koala check`,
  `http`, `crawl` and `fuzz` still refuse it, and an exclusion still wins. koala
  cannot tell a page calling an API from you replaying that call: keeping to
  normal use is on you.
- `koala allow <program>` lists what the proxy refused and, in a terminal, asks
  for each entry: `y`, `N`, or `e` to type a wider or narrower one in its place
  (`acme.com/api` for `acme.com/api/users/42`). Several refused paths under one
  folder are proposed as that folder. Keep entries narrow. A refused entry goes
  to `ignored` in the sheet and is not proposed again; remove it there to see it
  again.

## How it works

```text
tools container ──▶ scope proxy ──▶ target
(koala-internal,    (mitmproxy)
 no other exit)
```

- Tools run on an internal Podman network with no route to the Internet.
- The proxy checks every request against the sheet, spaces requests to the rate,
  adds the required headers and logs to `runs/proxy.jsonl`. It rereads the sheet
  when it changes and refuses everything if the sheet is invalid.
- A refused request gets a `403` with an `x-koala: blocked` header and never
  leaves the machine. Redirects, crawled links and wordlist entries are all
  checked the same way.
- `subfinder` is the exception: it runs on a network with Internet access to
  query its passive sources, and never contacts the target.
- Tool versions and checksums are pinned in `tools.sha256`, Python dependencies
  in `uv.lock`, base images by digest.

## Claude Code

- [`CLAUDE.md`](./CLAUDE.md) holds the rules Claude follows in this repository.
- Reports: the [YesWeHack Claude Kit](https://github.com/yeswehack/claude-kit)
  marketplace is declared in `.claude/settings.json`. If the `/ywh:write`,
  `/ywh:triage` and `/ywh:gotchas` skills are missing, run
  `/plugin install ywh@yeswehack` then `/reload-plugins`.
- Manual testing: install [Burp Suite](https://portswigger.net/burp) and its MCP
  Server extension from the BApp Store, and enable it on its default address
  `127.0.0.1:9876`. The server is declared in `.mcp.json`; approve it with
  `/mcp`.
- In the extension, untick "Enable tools that can edit your config". The project
  settings also deny those tools, so that Claude cannot remove the upstream
  proxy.
- In Burp, under Settings, Network, Connections, add two upstream proxy rules in
  this order: `*.portswigger.net` with no proxy (Burp's own downloads), then `*`
  with `127.0.0.1:8181`. Run `koala proxy start <program>`: Burp, and Claude
  through it, now stay inside the scope.

## Limits

- The scope is matched on host names, not IP addresses: an in-scope name may
  point to a third party.
- Path exclusions cover encoding, case, `//` and `..`, not server-specific
  tricks such as `..;/`.
- `subfinder` sends the root domain of the program to third-party sources.
- The proxy does not verify the target's TLS certificate.
- One program at a time: `koala proxy stop` before switching.
- Burp is only bound by the scope once its upstream proxy is set.

## Tests

```bash
PYTHONPATH=src uv run python -m unittest discover -s tests
./tests/e2e/run.sh
```

The end-to-end test runs every command against a local target with out-of-scope
links, an excluded path and an outgoing redirect, then prints the requests the
target received.

## Authors

- **tun43p** - _Initial work_ - [tun43p](https://github.com/tun43p).

## License

This project is licensed under the MIT License, see the [LICENSE](./LICENSE)
file for details.
