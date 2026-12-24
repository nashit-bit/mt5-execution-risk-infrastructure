import unittest
from decimal import Decimal as D
from demo import Account, Contract, Journal, size_order, run_demo


class RiskTests(unittest.TestCase):
    def setUp(self):
        self.a = Account("A", D("100"), D("20"), 1, 3)

    def size(self, a=None, side="BUY", entry=D("2000"), stop=D("1995"), **kwargs):
        return size_order(a or self.a, side, entry, stop, D("100"), **kwargs)

    def test_headroom_reduces_risk(self):
        r = self.size()
        self.assertEqual(D(r["volume"]), D(".16"))
        self.assertEqual(D(r["estimated_loss"]), D("80"))

    def test_sell_stop(self):
        self.assertEqual(self.size(side="SELL", stop=D("2005"))["status"], "eligible")

    def test_bad_stop(self):
        with self.assertRaises(ValueError):
            self.size(stop=D("2001"))

    def test_zero_distance(self):
        with self.assertRaises(ValueError):
            self.size(stop=D("2000"))

    def test_nonfinite(self):
        with self.assertRaises(ValueError):
            self.size(entry=D("NaN"))

    def test_frozen(self):
        a = Account("A", D("100"), D("0"), 0, 3, True)
        self.assertEqual(self.size(a)["reason"], "account_frozen")

    def test_position_limit(self):
        a = Account("B", D("50"), D("0"), 3, 3)
        self.assertEqual(self.size(a)["reason"], "position_limit")

    def test_no_headroom(self):
        a = Account("B", D("50"), D("50"), 0, 3)
        self.assertEqual(self.size(a)["reason"], "risk_budget_exhausted")

    def test_minimum_not_rounded_up(self):
        c = Contract(minimum=D(".50"))
        self.assertEqual(self.size(contract=c)["status"], "blocked")

    def test_cap_floored(self):
        r = self.size(cap=D(".125"))
        self.assertEqual(D(r["volume"]), D(".12"))
        self.assertLessEqual(D(r["estimated_loss"]), D("80"))


class JournalTests(unittest.TestCase):
    def setUp(self):
        self.j = Journal()
        self.addCleanup(self.j.close)
        self.id = self.j.enqueue("A", "intent-1", "order", {"volume": ".16"}, 60)

    def test_same_intent_deduplicated(self):
        self.assertEqual(self.id, self.j.enqueue("A", "intent-1", "order", {"volume": ".16"}, 60))
        with self.assertRaises(ValueError):
            self.j.enqueue("A", "intent-1", "order", {"volume": ".20"}, 60)

    def test_account_scoped(self):
        self.assertIsNone(self.j.claim("B", "order", 1))
        with self.assertRaises(PermissionError):
            self.j.report("B", self.id, "filled", {"ticket": "T1"})
        self.assertNotEqual(self.id, self.j.enqueue("B", "intent-1", "order", {}, 60))

    def test_no_duplicate_claim(self):
        self.assertEqual(self.j.claim("A", "order", 1)["id"], self.id)
        self.assertIsNone(self.j.claim("A", "order", 2))

    def test_expiry(self):
        self.assertIsNone(self.j.claim("A", "order", 60))
        self.assertEqual(self.j.states()[0]["state"], "expired")

    def test_no_fill_without_claim(self):
        with self.assertRaises(ValueError):
            self.j.report("A", self.id, "filled", {"ticket": "T1"})

    def test_pending_distinct_from_filled(self):
        self.j.claim("A", "order", 1)
        self.j.report("A", self.id, "pending", {"ticket": "T1"})
        self.assertEqual(self.j.states()[0]["state"], "pending")
        with self.assertRaises(ValueError):
            self.j.report("A", self.id, "filled", {"ticket": "wrong"})
        self.j.report("A", self.id, "filled", {"ticket": "T1"})
        self.assertEqual(self.j.states()[0]["state"], "filled")

    def test_duplicate_ack(self):
        self.j.claim("A", "order", 1)
        self.assertTrue(self.j.report("A", self.id, "filled", {"ticket": "T1"}))
        self.assertFalse(self.j.report("A", self.id, "filled", {"ticket": "T1"}))
        with self.assertRaises(ValueError):
            self.j.report("A", self.id, "rejected", {})

    def test_missing_ticket(self):
        self.j.claim("A", "order", 1)
        with self.assertRaises(ValueError):
            self.j.report("A", self.id, "filled", {})

    def test_management_channel(self):
        mid = self.j.enqueue("A", "close", "management", {"ticket": "T1"}, 60)
        self.assertEqual(self.j.claim("A", "management", 1)["id"], mid)
        with self.assertRaises(ValueError):
            self.j.report("A", mid, "filled", {"ticket": "T1"})
        self.j.report("A", mid, "done", {"simulated": True})
        self.assertEqual(self.j.states()[1]["state"], "done")
        self.assertEqual(self.j.states()[0]["state"], "queued")

    def test_reproducible_demo(self):
        self.assertEqual(run_demo(), run_demo())
        self.assertTrue(run_demo()["second_poll_empty"])


if __name__ == "__main__":
    unittest.main()
