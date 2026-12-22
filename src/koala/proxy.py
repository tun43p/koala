"""mitmproxy addon: the only way out of the tools network.

Every request is checked against the program sheet, slowed down to its rate,
given its required headers and logged. The sheet is reloaded when it changes;
an unreadable sheet blocks everything.
"""

import asyncio
import json
import os
import time
import tomllib
from pathlib import Path

from mitmproxy import http

from koala.scope import Program, ScopeError

SHEET = Path(os.environ["KOALA_SHEET"])
LOG = SHEET.parent / "runs" / "proxy.jsonl"


class Gate:
    def __init__(self):
        self.mtime = None
        self.program = None
        self.next_slot = 0.0

    def sheet(self):
        try:
            mtime = SHEET.stat().st_mtime_ns
            if mtime != self.mtime:
                self.program = Program(SHEET)
                self.mtime = mtime
        except (OSError, ScopeError, tomllib.TOMLDecodeError):
            self.program = self.mtime = None
        return self.program

    def log(self, flow, status):
        entry = {
            "time": round(time.time(), 3),
            "method": flow.request.method,
            "url": flow.request.url,
            "status": status,
        }
        LOG.parent.mkdir(exist_ok=True)
        with LOG.open("a") as file:
            file.write(json.dumps(entry) + "\n")

    def block(self, flow):
        flow.metadata["koala_blocked"] = True
        flow.response = http.Response.make(
            403, b"koala: blocked, out of scope\n", {"x-koala": "blocked"}
        )
        self.log(flow, "blocked")

    def http_connect(self, flow):
        program = self.sheet()
        if not program or not program.host_in_scope(
            flow.request.host, flow.request.port
        ):
            self.block(flow)

    async def request(self, flow):
        program = self.sheet()
        # .url is the real destination; the Host header plays no part in it.
        if not program or not program.in_scope(flow.request.url):
            return self.block(flow)
        for name, value in program.headers.items():
            flow.request.headers[name] = value
        now = time.monotonic()
        slot = max(now, self.next_slot)
        self.next_slot = slot + 1 / program.rate
        await asyncio.sleep(slot - now)

    def response(self, flow):
        if not flow.metadata.get("koala_blocked"):
            self.log(flow, flow.response.status_code)

    def error(self, flow):
        self.log(flow, "error")


addons = [Gate()]
