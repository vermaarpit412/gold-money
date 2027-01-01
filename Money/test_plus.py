import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from engine import Engine
from reconcile import analyze
from specialists import route


class Spending(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.app = Engine(Path(tmp.name)/"db", lambda: date(2027, 1, 1), lambda: "8000")

    def test_voice_transcripts_and_routes(self):
        user = self.app.clock()
        self.assertEqual(route("Buy gold for five hundred rupees", user)[1]["inr"], "500.00")
        self.assertEqual(route("I spent two hundred and fifty on lunch", user)[1]["inr"], "250.00")
        self.assertEqual(route("Spent 500 on gold", user)[0], "router")
        self.assertEqual(route("Don't log an expense of 200", user)[1]["intent"], "declined")

    def test_retry_and_user_isolation(self):
        call = self.app.request
        preview = call("a", "1", "spent 123.45 on food")[1]
        self.assertEqual(self.app.read("a", "expenses"), [])
        self.assertEqual(call("b", "2", preview["confirm"])[0], 409)
        receipt = call("a", "2", preview["confirm"])
        self.assertEqual(receipt, call("a", "2", preview["confirm"]))
        self.assertEqual(len(self.app.read("a", "expenses")), 1)
        self.assertEqual(self.app.read("b", "expenses"), [])
        self.assertEqual(self.app.read("a", "ledger"), [])

    def test_totals_and_period(self):
        call = self.app.request
        for n, msg in enumerate(["spent 25.01 on food", "spent 1.99 on food", "paid 20 for bus yesterday"]):
            cmd = call("a", f"p{n}", msg)[1]["confirm"]
            call("a", f"c{n}", cmd)
        self.assertEqual(call("a", "sum", "expenses this month")[1]["total_inr"], "27.00")
        self.assertEqual(call("a", "sum2", "show expenses")[1]["total_inr"], "47.00")
        self.assertEqual(call("a", "sum3", "how much did I spend on bus?")[1]["total_inr"], "20.00")
        self.assertEqual(call("a", "bad", "spent -20 on tea")[0], 422)


class Reconciliation(unittest.TestCase):
    def test_sample(self):
        report = analyze(Path(__file__).with_name("sample.csv").read_text())
        self.assertEqual(report["counts"], {"duplicate": 1, "double_charge": 1, "missing_confirmation": 1})
        self.assertEqual(report["unique_charges"], 4)
        self.assertEqual([a["rows"] for a in report["anomalies"]], [[1, 2], [4, 5], [8]])

    def test_reordered_and_separate_users(self):
        rows = [dict(event_id=user+kind, user=user, order_id="1", charge_id=user, type=kind, inr="10")
                for user in "ab" for kind in ["confirm", "charge"]]
        self.assertEqual(analyze(json.dumps(rows))["anomalies"], [])

    def test_overlapping_findings(self):
        header = "event_id,user,order_id,charge_id,type,inr\n"
        raw = "1,u,a,c,charge,10\n2,u,a,c,charge,10.00\n3,u,a,d,charge,10\n4,u,a,c,confirm,9\n5,u,b,e,confirm,2\nbroken"
        result = analyze(header+raw)
        self.assertEqual(result["counts"], dict(duplicate=1, double_charge=1, amount_mismatch=1,
                                                 missing_confirmation=1, orphan_confirmation=1, invalid_row=1))

    def test_conflicts(self):
        raw = "event_id,user,order_id,charge_id,type,inr\n1,u,a,c,charge,10\n1,u,a,c,charge,12\n2,v,b,c,charge,12"
        counts = analyze(raw)["counts"]
        for kind in ["conflicting_event_id", "conflicting_amount", "reused_charge_id"]:
            self.assertEqual(counts[kind], 1)
