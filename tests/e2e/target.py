"""Local target for the end-to-end test: logs every request it receives."""

import json
import ssl
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PAGE = b"""<html><body>
<a href="/a">a</a>
<a href="/redirect-in">redirect staying in scope</a>
<a href="/redirect-out">redirect leaving the scope</a>
<a href="/billing/secret">excluded path</a>
<a href="//billing/double">excluded path, doubled slash</a>
<a href="/%62illing/encoded">excluded path, encoded</a>
<a href="/a/../billing/dots">excluded path, dot segments</a>
<a href="http://evil.koala.test/out">out-of-scope host</a>
<a href="https://evil.koala.test/out-tls">out-of-scope host over TLS</a>
</body></html>"""


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        entry = {
            "time": time.time(),
            "host": self.headers.get("Host"),
            "path": self.path,
            "tls": isinstance(self.connection, ssl.SSLSocket),
            "header": self.headers.get("X-Bug-Bounty"),
        }
        print(json.dumps(entry), flush=True)
        if self.path == "/":
            self.reply(200, PAGE)
        elif self.path == "/redirect-in":
            self.reply(302, b"", "/b")
        elif self.path == "/redirect-out":
            self.reply(302, b"", "http://evil.koala.test/landing")
        elif self.path.startswith("/nope"):
            self.reply(404, b"not found")
        else:
            self.reply(200, b"ok " + self.path.encode())

    do_POST = do_GET

    def reply(self, status, body, location=None):
        self.send_response(status)
        if location:
            self.send_header("Location", location)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


subprocess.run(
    ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1"]
    + ["-subj", "/CN=koala.test", "-keyout", "/tmp/key.pem", "-out", "/tmp/cert.pem"],
    check=True,
    capture_output=True,
)
tls = ThreadingHTTPServer(("", 443), Handler)
context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
context.load_cert_chain("/tmp/cert.pem", "/tmp/key.pem")
tls.socket = context.wrap_socket(tls.socket, server_side=True)
threading.Thread(target=tls.serve_forever, daemon=True).start()
ThreadingHTTPServer(("", 80), Handler).serve_forever()
