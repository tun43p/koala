import unittest

from koala.catalog import detail, money, summary


class Catalog(unittest.TestCase):
    def test_money(self):
        self.assertEqual(
            money(
                {
                    "bounty": True,
                    "bounty_reward_min": 50,
                    "bounty_reward_max": 15000,
                    "business_unit": {"currency": "EUR"},
                }
            ),
            "50-15000 EUR",
        )
        self.assertEqual(money({"vdp": True, "bounty": False}), "VDP")
        self.assertEqual(money({"bounty": False, "vdp": False}), "-")
        # A bounty with no amounts yet is not shown as a range.
        self.assertEqual(money({"bounty": True, "vdp": True}), "VDP")

    def test_summary(self):
        line = summary(
            {
                "slug": "acme",
                "title": "Acme BBP",
                "scopes_count": 3,
                "last_update_at": "2026-01-21T17:43:52+01:00",
                "bounty": True,
                "bounty_reward_max": 1000,
                "business_unit": {"currency": "EUR"},
            }
        )
        self.assertIn("acme", line)
        self.assertIn("2026-01-21", line)
        self.assertIn("3 scopes", line)
        self.assertIn("Acme BBP", line)

    def test_detail(self):
        text = detail(
            {
                "title": "Acme BBP",
                "slug": "acme",
                "bounty": True,
                "bounty_reward_max": 1000,
                "business_unit": {"currency": "EUR"},
                "scopes": [
                    {
                        "scope": "https://app.acme.com",
                        "scope_type_name": "Web application",
                        "asset_value": "HIGH",
                    }
                ],
                "out_of_scope": ["https://blog.acme.com"],
                "qualifying_vulnerability": ["XSS", "SQLi"],
                "rules": "# Acme\n\nTest only app.acme.com.",
            }
        )
        self.assertIn("https://app.acme.com", text)
        self.assertIn("in scope (1)", text)
        self.assertIn("out of scope", text)
        self.assertIn("qualifying vulnerabilities: 2", text)


if __name__ == "__main__":
    unittest.main()
