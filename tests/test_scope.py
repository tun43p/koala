import tempfile
import unittest
from pathlib import Path

from koala.scope import Program, Rule, ScopeError, mask
from koala.sheet import readable, sheet, web_scopes

SHEET = """
in_scope = ["*.example.com", "api.other.io/v1", "dev.other.io:8443"]
out_of_scope = ["admin.example.com", "app.example.com/billing"]
"""
IN = [
    "https://app.example.com/",
    "http://a.b.example.com/x?y=1",
    "http://app.example.com:80/x",
    "app.example.com",
    "https://api.other.io/v1",
    "https://api.other.io/v1/users",
    "https://dev.other.io:8443/x",
    "https://app.example.com/billings",
    "https://APP.example.com/",
]
OUT = [
    "https://example.com/",
    "https://evilexample.com/",
    "https://app.example.com.evil.io/",
    "https://admin.example.com/",
    "https://ADMIN.example.com./",
    "https://admin.example.com:8443/",
    "https://app.example.com/billing/1",
    "https://app.example.com/BILLING",
    "https://api.other.io/",
    "https://api.other.io/v10",
    "https://dev.other.io/",
    "https://app.example.com:8080/",
    "https://evil.io/?u=app.example.com",
]
TRICKY = [
    "https://app.example.com@evil.io/",
    "https://app.example.com/x/../billing",
    "https://app.example.com/%62illing",
    "https://app.example.com/%2562illing/2",
    "https://app.example.com/%42illing",
    "https://app.example.com//billing",
    "https://app.example.com/./billing?x=1",
    "https://api.other.io/v1/../v2",
    "https://evil.io\\@app.example.com/",
    "https://app.example.com/ billing",
    "ftp://app.example.com/",
]


def program(text):
    # A temporary folder: tests never touch the real program data.
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "program.toml"
        file.write_text(text)
        return Program(file)


class Scope(unittest.TestCase):
    def setUp(self):
        self.program = program(SHEET)

    def test_in(self):
        for url in IN:
            with self.subTest(url):
                self.assertTrue(self.program.in_scope(url))

    def test_out(self):
        for url in OUT + TRICKY:
            with self.subTest(url):
                self.assertFalse(self.program.in_scope(url))

    def test_hosts(self):
        for host, port, expected in (
            ("app.example.com", 443, True),
            ("APP.example.com.", 80, True),
            ("dev.other.io", 8443, True),
            ("admin.example.com", 443, False),
            ("app.example.com", 8080, False),
            ("evilexample.com", 443, False),
            ("app.example.com.evil.io", 443, False),
        ):
            with self.subTest(host):
                self.assertEqual(self.program.host_in_scope(host, port), expected)

    def test_template_is_locked(self):
        locked = program(sheet())
        self.assertFalse(locked.automation_allowed)
        self.assertFalse(locked.ai_allowed)
        self.assertFalse(locked.in_scope("https://app.example.com/"))

    def test_allowed(self):
        sheet = program(
            'in_scope = ["app.example.com/challenge"]\n'
            'out_of_scope = ["app.example.com/static/private"]\n'
            'allowed = ["app.example.com/static", "sso.example.org",'
            ' "cdn.example.net", "app.example.com/api/login"]\n'
        )
        for url in (
            "https://app.example.com/static/app.js",
            "https://sso.example.org/token",
            "https://cdn.example.net/font.woff2",
            "https://app.example.com/api/login",
        ):
            self.assertEqual(sheet.passes(url), "allowed", url)
            self.assertFalse(sheet.in_scope(url), url)
        self.assertEqual(sheet.passes("https://app.example.com/challenge/1"), "scope")
        for url in (
            "https://app.example.com/static/private/x",
            "https://app.example.com/%73tatic/PRIVATE/x",
            "https://app.example.com/staticx",
            "https://app.example.com/api",
            "https://app.example.com/api/loginx",
            "https://evilcdn.example.net/",
        ):
            self.assertIsNone(sheet.passes(url), url)
        self.assertTrue(sheet.host_in_scope("cdn.example.net", 443))
        self.assertTrue(sheet.host_in_scope("sso.example.org", 443))
        self.assertFalse(sheet.host_in_scope("other.example.net", 443))

    def test_ignored(self):
        sheet = program(
            'in_scope = ["a.test"]\nignored = ["stats.test", "a.test/ads"]\n'
        )
        self.assertEqual(
            [rule.entry for rule in sheet.ignored], ["stats.test", "a.test/ads"]
        )
        # Ignoring only silences koala allow: it never widens or narrows the scope.
        self.assertIsNone(sheet.passes("https://stats.test/x"))
        self.assertEqual(sheet.passes("https://a.test/ads/1"), "scope")
        with self.assertRaises(ScopeError):
            program('ignored = ["a b"]\n')

    def test_mask(self):
        # A secret in a URL is hidden before the log is written or shown.
        self.assertEqual(
            mask("https://a.test/cb?code=abc&page=2&access_token=x.y-z#frag"),
            "https://a.test/cb?code=***&page=2&access_token=***#frag",
        )
        self.assertEqual(mask("https://a.test/x?q=tree"), "https://a.test/x?q=tree")
        self.assertEqual(mask("https://a.test/token/abc"), "https://a.test/token/abc")

    def test_web_scopes(self):
        # Only web targets become scope rules; apps are set aside, not proposed.
        data = {
            "scopes": [
                {"scope": "api.acme.com", "scope_type_name": "API"},
                {"scope": "*.acme.com", "scope_type_name": "Wildcard"},
                {"scope": "www.acme.com", "scope_type_name": "Web application"},
                {
                    "scope": "https://play.google.com/store/apps/details?id=x",
                    "scope_type_name": "Mobile application Android",
                },
                {
                    "scope": "https://github.com/acme/app",
                    "scope_type_name": "Application",
                },
            ]
        }
        web, apps = web_scopes(data)
        self.assertEqual(web, ["api.acme.com", "*.acme.com", "www.acme.com"])
        self.assertEqual(
            apps,
            [
                "https://play.google.com/store/apps/details?id=x",
                "https://github.com/acme/app",
            ],
        )

    def test_readable(self):
        # What a program page lists is only proposed when koala can read it.
        listed = ["https://app.test/shop", "*.app.test", "Everything else", "a*.test"]
        self.assertEqual(
            readable(listed, Rule),
            (["https://app.test/shop", "*.app.test"], ["Everything else", "a*.test"]),
        )

    def test_sheet_round_trip(self):
        values = {
            "url": 'https://example.com/program "x"',
            "automation_allowed": True,
            "in_scope": ["*.example.com"],
            "out_of_scope": ["app.example.com/billing"],
            "rate": 5,
            "headers": ["User-Agent: ywh-me"],
        }
        written = program(sheet(**values))
        self.assertTrue(written.automation_allowed)
        self.assertFalse(written.ai_allowed)
        self.assertEqual(written.rate, 5)
        self.assertEqual(written.headers, {"User-Agent": "ywh-me"})
        self.assertTrue(written.in_scope("https://app.example.com/"))
        self.assertFalse(written.in_scope("https://app.example.com/billing"))

    def test_flags_must_be_true(self):
        self.assertFalse(program('automation_allowed = "yes"').automation_allowed)

    def test_invalid_sheets(self):
        for text in (
            'out_scope = ["admin.example.com"]',
            'in_scope = ["*.*.example.com"]',
            'in_scope = ["example.com/a*b"]',
            "rate = 0",
            "rate = 1.5",
            'headers = ["no colon"]',
        ):
            with self.subTest(text), self.assertRaises(ScopeError):
                program(text)


if __name__ == "__main__":
    unittest.main()
