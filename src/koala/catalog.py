"""Browse the public YesWeHack program directory, to help pick a target."""

import json
import re
import sys
import urllib.error
import urllib.request

from koala.rules import API
from koala.scope import ScopeError
from koala.ui import BOLD, DIM, GREEN, paint


def get(url):
    try:
        with urllib.request.urlopen(url) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        raise ScopeError(f"YesWeHack answered {error.code}") from error


def money(item):
    """The reward range of a program, VDP when there is no bounty."""
    currency = (item.get("business_unit") or {}).get("currency") or ""
    low, high = item.get("bounty_reward_min"), item.get("bounty_reward_max")

    if item.get("bounty") and (low or high):
        return f"{low or 0}-{high or 0} {currency}".strip()

    return "VDP" if item.get("vdp") else "-"


def summary(item):
    """One line for the list: slug, reward, scopes, last change, title."""
    day = (item.get("last_update_at") or "")[:10]
    scopes = f"{item.get('scopes_count', 0)} scopes"
    reward = money(item)
    head = f"{paint(item.get('slug', ''), BOLD):40} {reward:16} {scopes:10}"

    return f"{head} {paint(day, DIM)}  {item.get('title', '')}"


def detail(data):
    """The decision-relevant view of one program: reward, endpoints, teaser."""
    lines = [paint(f"{data.get('title', '')} ({data.get('slug', '')})", BOLD, GREEN)]
    kind = "bug bounty" if data.get("bounty") else "VDP" if data.get("vdp") else "-"
    lines.append(f"  type: {kind}   reward: {money(data)}")

    scopes = data.get("scopes") or []
    lines.append(paint(f"  in scope ({len(scopes)})", BOLD))
    for scope in scopes:
        kind = scope.get("scope_type_name", "")
        value = scope.get("asset_value", "")
        lines.append(f"    - {scope.get('scope')}  ({kind}, {value})")

    out = data.get("out_of_scope") or []
    if out:
        lines.append(paint("  out of scope", BOLD))
        lines += [f"    - {item}" for item in out]

    qualifying = data.get("qualifying_vulnerability") or []
    if qualifying:
        lines.append(f"  qualifying vulnerabilities: {len(qualifying)}")

    teaser = re.sub(r"\s+", " ", data.get("rules") or "").strip()
    if teaser:
        lines.append(paint(f"  {teaser[:300]}", DIM))

    return "\n".join(lines)


def browse(args):
    """List public programs, or show one in detail when given its slug."""
    slug = getattr(args, "slug", None)

    if slug:
        print(detail(get(API + slug)))
        return

    items, page, pages = [], 1, 1
    while page <= pages:
        data = get(f"{API.rstrip('/')}?page={page}")
        pages = data.get("pagination", {}).get("nb_pages", 1)
        items += data.get("items", [])
        page += 1

    # Best rewards first; VDP and reward-less programs last.
    items.sort(key=lambda item: item.get("bounty_reward_max") or 0, reverse=True)
    print(f"{len(items)} public programs\n", file=sys.stderr)
    print(*(summary(item) for item in items), sep="\n")
