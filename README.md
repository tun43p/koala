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
koala check acme https://app.acme.com/login     # in scope or not
koala recon acme                                # subfinder, scope filter, httpx
koala crawl acme https://app.acme.com/          # katana
koala fuzz acme https://app.acme.com/FUZZ words.txt  # ffuf
koala http acme https://app.acme.com/api -X POST -d 'a=1'  # one curl request
koala runs acme                                 # list saved results
koala runs acme proxy.jsonl                     # every request sent or refused
koala edit acme idor.md                         # write a note in $EDITOR
koala notes acme                                # list notes and findings
koala notes acme idor.md                        # print one
koala notes acme idor.md --append < draft.md    # or --write to replace it
koala proxy acme                                # start the proxy for Burp
koala info acme                                 # the sheet, files and proxy
koala assets acme                               # allow what pages must load
koala services acme                             # allow what pages must call
koala stop                                      # stop the proxy
koala remove acme                               # delete a program's data
koala uninstall                                 # remove koala from Podman
koala help                                      # every command, in colours
```

Program data lives in `~/.local/share/koala/<program>/`, outside this public
repository: even the existence of a private program is confidential. It holds
`program.toml`, `runs/` (tool results and the proxy log) and `notes/` (your
notes and findings, plain files you can edit directly).

Output is coloured in a terminal and plain when piped or when `NO_COLOR` is set.

`koala install` also links a zsh completion: Tab completes the commands, your
programs, and the files of `notes`, `edit` and `runs`. It reads the data folder
directly, without starting a container.

`koala uninstall` removes the image, the networks, the certificate volume and
the link in `~/.local/bin`. It never deletes program data: remove
`~/.local/share/koala` yourself if you no longer need it.

## Program sheet

In a terminal, `koala new` asks for each field of the sheet, checks every scope
entry and header as you type it, and writes `program.toml`. You can still edit
the file afterwards. Run by an AI agent, or without a terminal, it creates the
sheet empty with both switches off.

```toml
automation_allowed = false  # true once the rules allow automated tools
ai_allowed = false          # true once the rules allow a hosted AI assistant
in_scope = ["*.acme.com", "api.acme.io/v1", "dev.acme.io:8443"]
out_of_scope = ["admin.acme.com", "app.acme.com/billing"]
assets = ["cdn.acme.net/static"]  # files the browser loads, never tested
services = ["sso.acme.net"]       # what the pages call, never tested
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
- `services` are what in-scope pages call to work without being a target: an API
  outside the scope, a login on another domain, a captcha. The proxy lets every
  method through and marks them `"via": "service"` in the log. koala cannot tell
  a page calling a service from you replaying that call: keeping to normal use
  is on you. `koala services <program>` proposes what the proxy refused, like
  `koala assets`.
- `assets` are what a browser must load to render in-scope pages (scripts,
  fonts, a CDN). The proxy lets them through for `GET` and `HEAD` only, at the
  same rate and with the same log. They are not in scope: `koala check` still
  says out of scope, and an exclusion still wins. `koala assets <program>` lists
  what the proxy refused and, in a terminal, asks which entries to add. Keep
  them narrow: a `GET` can carry a payload too.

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
  with `127.0.0.1:8181`. Run `koala proxy <program>`: Burp, and Claude through
  it, now stay inside the scope.

## Limits

- The scope is matched on host names, not IP addresses: an in-scope name may
  point to a third party.
- Path exclusions cover encoding, case, `//` and `..`, not server-specific
  tricks such as `..;/`.
- `subfinder` sends the root domain of the program to third-party sources.
- The proxy does not verify the target's TLS certificate.
- One program at a time: `koala stop` before switching.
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
