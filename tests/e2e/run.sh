#!/bin/sh
# End-to-end test: runs every command against a local target and checks the
# requests that target received. Needs the image: ./koala build
set -eu

cd "$(dirname "$0")/../.."
KOALA_DATA=$(mktemp -d)
KOALA_PORT=18181
export KOALA_DATA KOALA_PORT

cleanup() {
  ./koala stop
  podman rm -f -i koala-e2e-target >/dev/null
  rm -rf "$KOALA_DATA"
}
trap cleanup EXIT
cleanup
mkdir -p "$KOALA_DATA/demo"

cat >"$KOALA_DATA/demo/program.toml" <<SHEET
automation_allowed = true
ai_allowed = true
in_scope = ["app.koala.test"]
out_of_scope = ["app.koala.test/billing"]
assets = ["evil.koala.test/static"]
services = ["evil.koala.test/service"]
rate = 2
headers = ["X-Bug-Bounty: koala-e2e"]
SHEET
printf 'a\nhidden\nnope\nbilling\n%%62illing\n/billing\n' >"$KOALA_DATA/words.txt"

# One container plays the in-scope host and the out-of-scope one, so a request
# that escapes the scope shows up in its log.
podman network exists koala-egress || podman network create koala-egress >/dev/null
podman run -d --name koala-e2e-target --network koala-egress \
  --network-alias app.koala.test --network-alias evil.koala.test \
  -v "$PWD/tests/e2e/target.py:/target.py:ro" --entrypoint python localhost/koala \
  /target.py >/dev/null

# raw <curl arguments>: a tool that ignores koala's own checks.
raw() {
  podman run --rm --network koala-internal -v koala-ca:/ca:ro \
    --entrypoint curl localhost/koala -s -o /dev/null -w '%{http_code} %{url}\n' \
    --max-time 5 --cacert /ca/mitmproxy-ca-cert.pem "$@" || true
}

./koala recon demo
./koala crawl demo http://app.koala.test/
# Two tools at once: the rate is shared, not per tool.
./koala crawl demo https://app.koala.test/ &
./koala fuzz demo https://app.koala.test/FUZZ "$KOALA_DATA/words.txt"
wait
# A followed redirect is fine inside the scope and refused outside it.
./koala http demo http://app.koala.test/redirect-in -L -o /dev/null
./koala http demo http://app.koala.test/redirect-out -L -o /dev/null
./koala http demo http://evil.koala.test/ && exit 1
./koala check demo https://app.koala.test/billing && exit 1

# Notes round trip, without any network.
echo "first" | ./koala notes demo finding.md --write
echo "second" | ./koala notes demo finding.md --append
[ "$(./koala notes demo)" = finding.md ]
[ "$(./koala notes demo finding.md | tr "\\n" " ")" = "first second " ]
./koala notes demo ../program.toml && exit 1

echo "--- straight to the proxy, expecting 403 or 000"
for url in http://evil.koala.test/raw https://evil.koala.test/raw \
  http://app.koala.test/billing/raw http://app.koala.test//billing/raw \
  http://app.koala.test/%62illing/raw http://app.koala.test/x/../billing/raw \
  https://app.koala.test/BILLING http://app.koala.test:8080/; do
  raw --path-as-is --proxy http://koala-proxy:8080 "$url"
done
echo "--- an asset: read (200), never written to (403), never in scope"
raw --proxy http://koala-proxy:8080 https://evil.koala.test/static/app.js
raw --proxy http://koala-proxy:8080 -X POST http://evil.koala.test/static/app.js
./koala check demo https://evil.koala.test/static/app.js && exit 1
./koala assets demo
echo "--- a service: any method (200), never in scope, never a tool's target"
raw --proxy http://koala-proxy:8080 -X POST http://evil.koala.test/service/login
./koala check demo http://evil.koala.test/service/login && exit 1
./koala http demo http://evil.koala.test/service/login && exit 1
./koala services demo
./koala info demo
echo "--- let through without being in scope, marked in the log"
./koala runs demo proxy.jsonl | grep '"via"'
echo "--- without the proxy, expecting 000 (no way out)"
raw http://app.koala.test/direct
raw http://1.1.1.1/

echo "--- refused by the proxy"
./koala runs demo proxy.jsonl | grep blocked

echo "--- requests received by the target"
podman logs koala-e2e-target 2>/dev/null | podman run --rm -i --network none \
  -v "$PWD/tests/e2e/check.py:/check.py:ro" --entrypoint python localhost/koala /check.py
