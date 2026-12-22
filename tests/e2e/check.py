"""Reads the target's request log on stdin and checks what reached it."""

import json
import sys

from koala.scope import parse

RATE = 2
requests = [json.loads(line) for line in sys.stdin if line.startswith("{")]
failures = []
previous = None
for request in requests:
    gap = request["time"] - previous if previous else None
    previous = request["time"]
    print(
        f"{'' if gap is None else f'+{gap:.2f}s':>8}  "
        f"{'https' if request['tls'] else 'http':5}  {request['host']}{request['path']}"
    )
    path = parse("http://x" + request["path"].split("?")[0])[2]
    needed = request["host"] == "evil.koala.test" and path.startswith(
        ("/static/", "/service/")
    )
    if request["host"] != "app.koala.test" and not needed:
        failures.append(f"out-of-scope host reached: {request['host']}")
    if path == "/billing" or path.startswith("/billing/"):
        failures.append(f"excluded path reached: {request['path']}")
    if request["header"] != "koala-e2e":
        failures.append(f"required header missing on {request['path']}")
    if gap is not None and gap < 0.9 / RATE:
        failures.append(f"rate exceeded before {request['path']}: {gap:.2f}s")

paths = {request["path"] for request in requests}
for expected in (
    "/",
    "/a",
    "/b",
    "/hidden",
    "/redirect-out",
    "/static/app.js",
    "/service/login",
):
    if expected not in paths:
        failures.append(f"expected request never arrived: {expected}")
if not any(request["tls"] for request in requests):
    failures.append("no request arrived over TLS")

print(f"\n{len(requests)} requests reached the target")
print(*(failures or ["OK: all in scope, none excluded, rate respected"]), sep="\n")
sys.exit(1 if failures else 0)
