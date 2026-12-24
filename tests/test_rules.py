import unittest

from koala.rules import expand, images, render, tidy

PAGE = {
    "title": "Demo",
    "rules": "# Intro\n{YWH-P12}\n\nBe kind.",
    "rules_html": '<h1>Demo</h1><p><img src="https://cdn.test/a?token=1" '
    'alt="First shot.png" data-attachment="12"><img src="https://cdn.test/b" '
    'alt="../../etc/passwd" data-attachment="13"></p>',
    "scopes": [
        {
            "scope": "https://app.test",
            "scope_type_name": "Web application",
            "asset_value": "LOW",
        }
    ],
    "out_of_scope": ["https://app.test/billing"],
    "qualifying_vulnerability": ["SQL injection"],
    "non_qualifying_vulnerability": None,
    "reward_grid_default": {
        "bounty_low": 50,
        "bounty_medium": None,
        "bounty_high": 1500,
        "bounty_critical": 10000,
    },
    "reward_grid_low": {
        "bounty_low": None,
        "bounty_medium": None,
        "bounty_high": None,
        "bounty_critical": None,
    },
    "business_unit": {"currency": "EUR"},
    "account_access": None,
    "last_update_at": "2025-01-21T17:43:52+01:00",
}


class Rules(unittest.TestCase):
    def test_expand(self):
        # No group is left as-is.
        self.assertEqual(expand("www.acme.com"), ["www.acme.com"])
        # One group expands to each alternative, in order.
        self.assertEqual(
            expand("www.decathlon.(fr|ch|co.uk)/"),
            ["www.decathlon.fr/", "www.decathlon.ch/", "www.decathlon.co.uk/"],
        )
        # A group at the start works too.
        self.assertEqual(
            expand("(api|auth).acme.com"),
            ["api.acme.com", "auth.acme.com"],
        )
        # Several groups give the cartesian product.
        self.assertEqual(
            expand("(a|b).x.(io|net)"),
            ["a.x.io", "a.x.net", "b.x.io", "b.x.net"],
        )

    def test_images(self):
        # A picture's name comes from the page: it must stay a plain file name.
        self.assertEqual(
            [(attachment, name) for attachment, name, _ in images(PAGE)],
            [("12", "12-First-shot.png"), ("13", "13-etc-passwd")],
        )
        self.assertEqual(list(images({"rules_html": None})), [])

    def test_tidy(self):
        # Several titles on the page: all go a level down, under the program's.
        page = "# A\ntext\n- one\n- two\n\n\n\n# B\n## C\n```\n# code\n\n\n```\n"
        self.assertEqual(
            tidy(page, "Demo"),
            "# Demo\n\n## A\n\ntext\n\n- one\n- two\n\n## B\n\n### C\n\n"
            "```\n# code\n\n\n```",
        )
        # No title on the page: its headings keep their level.
        self.assertEqual(tidy("## A\ntext", "Demo"), "# Demo\n\n## A\n\ntext")

    def test_render(self):
        text = render(PAGE, "https://yeswehack.com/programs/demo", "2026-01-01")

        # A picture goes where the rules place it, the others at the end.
        self.assertIn(
            "# Demo\n\n## Intro\n\n![12-First-shot.png](images/12-First-shot.png)\n",
            text,
        )
        self.assertIn("## Images\n\n![13-etc-passwd](images/13-etc-passwd)\n", text)
        self.assertIn("- `https://app.test` (Web application, asset value LOW)", text)
        self.assertIn("## Out of scope\n\n- https://app.test/billing\n", text)
        self.assertIn(
            "## Rewards (EUR)\n\n- default: low 50, high 1500, critical 10000\n", text
        )
        # Nothing to say, no section.
        self.assertNotIn("asset value low", text)
        self.assertNotIn("Non-qualifying", text)
        self.assertNotIn("Account access", text)
        self.assertTrue(text.endswith("- Downloaded: 2026-01-01\n"))


if __name__ == "__main__":
    unittest.main()
