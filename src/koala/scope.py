"""Program sheets and scope matching, shared by the CLI and the proxy."""

import posixpath
import re
import tomllib
from urllib.parse import unquote, urlsplit

WEB_PORTS = (None, 80, 443)
KEYS = {
    "url",
    "automation_allowed",
    "ai_allowed",
    "in_scope",
    "out_of_scope",
    "assets",
    "services",
    "rate",
    "headers",
}


class ScopeError(Exception):
    pass


def parse(value):
    """Split a URL or a scope entry into (host, port, normalised path)."""
    if "://" in value:
        default = 80 if value.lower().startswith("http://") else 443
    else:
        value = "https://" + value
        default = None
    if "\\" in value or re.search(r"\s", value):
        raise ScopeError(f"ambiguous value: {value!r}")
    try:
        parts = urlsplit(value)
        port = parts.port or default
    except ValueError as error:
        raise ScopeError(f"invalid value: {value!r} ({error})") from error
    if (
        parts.scheme not in ("http", "https")
        or not parts.hostname
        or parts.username is not None
    ):
        raise ScopeError(f"invalid value: {value!r}")
    # Decode twice and collapse "//" and "..": /%62illing, /%2562illing,
    # //billing and /x/../billing all mean /billing.
    path = unquote(unquote(parts.path)) or "/"
    path = "/" + posixpath.normpath(path).lstrip("/")
    return parts.hostname.rstrip(".").lower(), port, path


class Rule:
    def __init__(self, entry):
        self.entry = entry
        self.host, self.port, path = parse(entry)
        self.path = path.rstrip("*").rstrip("/")
        self.wildcard = self.host.startswith("*.")
        if "*" in self.host.removeprefix("*.") or "*" in self.path:
            raise ScopeError(f"unsupported wildcard: {entry!r}")

    def host_matches(self, host, port, exclusion=False):
        if self.wildcard:
            name = host.endswith(self.host[1:])
        else:
            name = host == self.host
        # No explicit port: 80/443 for an inclusion, every port for an exclusion.
        if self.port in WEB_PORTS:
            return name and (exclusion or port in WEB_PORTS)
        return name and port == self.port

    def matches(self, target, exclusion=False):
        host, port, path = target
        mine = self.path
        if exclusion:  # an exclusion must win whatever the case
            mine, path = mine.lower(), path.lower()
        return self.host_matches(host, port, exclusion) and (
            path == mine or path.startswith(mine + "/")
        )


class Program:
    """A program sheet. Anything unexpected in it is an error, never a default."""

    def __init__(self, file):
        config = tomllib.loads(file.read_text())
        unknown = set(config) - KEYS
        if unknown:
            raise ScopeError(
                f"unknown key in {file.name}: {', '.join(sorted(unknown))}"
            )
        self.automation_allowed = config.get("automation_allowed") is True
        self.ai_allowed = config.get("ai_allowed") is True
        self.url = config.get("url", "")
        self.include = [Rule(entry) for entry in config.get("in_scope", [])]
        self.exclude = [Rule(entry) for entry in config.get("out_of_scope", [])]
        self.assets = [Rule(entry) for entry in config.get("assets", [])]
        self.services = [Rule(entry) for entry in config.get("services", [])]
        self.rate = config.get("rate", 2)
        self.headers = dict(self.header(line) for line in config.get("headers", []))
        if type(self.rate) is not int or self.rate < 1:
            raise ScopeError("rate must be an integer >= 1")

    @staticmethod
    def header(line):
        name, colon, value = line.partition(":")
        if not colon or not name.strip():
            raise ScopeError(f"invalid header: {line!r}")
        return name.strip(), value.strip()

    def in_scope(self, value):
        return self.allowed(value, self.include)

    def allowed(self, value, rules):
        try:
            target = parse(value)
        except ScopeError:
            return False
        return any(rule.matches(target) for rule in rules) and not any(
            rule.matches(target, exclusion=True) for rule in self.exclude
        )

    def passes(self, method, value):
        """The list that lets a request through the proxy, if any.

        Assets and services are what in-scope pages need: never targets.
        """
        if self.in_scope(value):
            return "scope"
        if self.allowed(value, self.services):
            return "service"
        if method in ("GET", "HEAD") and self.allowed(value, self.assets):
            return "asset"
        return None

    def host_in_scope(self, host, port):
        """Whether some path on host:port may be reached (for CONNECT)."""
        host = host.rstrip(".").lower()
        rules = self.include + self.assets + self.services
        return any(rule.host_matches(host, port) for rule in rules) and not any(
            not rule.path and rule.host_matches(host, port, exclusion=True)
            for rule in self.exclude
        )
