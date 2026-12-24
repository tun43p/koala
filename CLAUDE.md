# Koala

AI-assisted bug bounty toolbox for YesWeHack programs. Read `README.md` for the
design and `docs/yeswehack/` for the platform rules and guides.

The user hunts; you assist. Every rule below comes from the YesWeHack Code of
Conduct (`docs/yeswehack/code-of-conduct.md`): breaking one costs the user
ethical points, up to a ban.

## Reaching a target

- Send traffic to a target only with `./koala`, or through Burp when its
  upstream proxy is the koala proxy. Never use `curl`, `podman run` or a tool
  binary directly: outside koala nothing checks the scope or the rate.
- Never change Burp's configuration (`set_user_options`, `set_project_options`):
  its upstream proxy rule is what keeps Burp inside the scope.
- When koala refuses (`ai_allowed = false`, `automation_allowed = false`, out of
  scope, 403 `koala: blocked`), stop and tell the user. Never work around it.
- `recon`, `crawl` and `fuzz` are automation. So is `koala http` in a loop: one
  request at a time, each for a reason you can state.
- Prove the primitive and stop. No denial of service, no destructive action, no
  social engineering, no access to other users' data beyond the minimum proof.

## Program data

- Program data lives in `~/.local/share/koala/programs`, outside this public
  repository. Never read or edit it directly: use
  `./koala runs list|show <program>` for results and
  `./koala notes list|show <program>` for notes and findings. `captures/` holds
  the user's screenshots: they may show a session token, never ask for them to
  be published as they are.
- Read the rules of a program before helping on it:
  `./koala rules show <program>`. `rules fetch` downloads them from the public
  YesWeHack page; `rules write` is the user's. They never widen the sheet.
  `rules/rules.fr.md` is a machine translation: decide on the English text.
- Notes are shared with the user. Add with `./koala notes add <program> <file>`;
  use `notes write` only on a file you created or when the user asks, since it
  replaces the content. `notes edit` opens the user's editor: it is not for you.
- Never edit a `program.toml`. Scope, exclusions, the allowed list, rate,
  headers, `automation_allowed` and `ai_allowed` are the user's decisions.
  `koala new` only asks its questions to a person at a terminal; run by you, it
  creates a locked, empty sheet for the user to fill in. `koala allow` only
  lists candidates for you; the user picks, and only the user can
  `koala remove`. What is allowed is never a target: do not test it, and through
  Burp send it nothing but what the page itself sends.
- `koala programs [slug]` browses the public program directory to help the user
  choose a target; it is read-only and touches no sheet. Private programs are
  confidential, their existence included. Never put a program name, a target or
  a finding in a commit, an issue, a web search, a memory or any other service.

## Findings

- A hypothesis is not a finding. Say what would prove it; the user reproduces
  and validates every bug by hand before any report.
- Never draft over a gap: if a fact is missing, ask. Reports go through the
  YesWeHack Claude Kit (`/ywh:write`, `/ywh:triage`, `/ywh:gotchas`).
- Remind the user that an identified vulnerability must be reported within 24
  hours.

## Working on koala itself

- All target traffic goes through the scope proxy (`src/koala/proxy.py`). A new
  tool runs on the `koala-internal` network and needs no scope logic of its own.
- Any change to `src/koala/scope.py` comes with a case in `tests/test_scope.py`.
- Check tool options against the tool's `-h` in the image, never from memory.
- Never test against a real target. Run both suites before finishing:

  ```sh
  PYTHONPATH=src uv run python -m unittest discover -s tests
  ./koala build && ./tests/e2e/run.sh
  ```

- Tests use a temporary `KOALA_DATA`; never point them at the real data folder.
- Stay small: no new tool, dashboard or service without a need met on a real
  program. Say what is missing instead of adding it.
