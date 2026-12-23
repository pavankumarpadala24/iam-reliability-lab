import json
import sqlite3
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from directory import seed, check, replay, state, validate, drill
from monitor import classify, generate, limits, monitor, Sample
from lab import run


class AccessTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        seed(self.db)

    def test_team_approver(self):
        self.assertEqual(check(self.db,2,"approve",2,7),"allow")

    def test_no_self_approval(self):
        self.assertEqual(check(self.db,2,"approve",2,2),"separation of duties")

    def test_no_unknown_requester(self):
        self.assertEqual(check(self.db,2,"approve",2,1002),"invalid requester")

    def test_cross_team(self):
        self.assertEqual(check(self.db,2,"view",4),"outside scope")

    def test_role_and_audit(self):
        self.assertEqual(check(self.db,1,"approve",1,6),"outside scope")
        self.assertEqual(check(self.db,1,"acknowledge",1),"allow")
        self.assertEqual(self.db.execute("SELECT count(*) FROM audit").fetchone()[0],2)

    def test_unknown_actor(self):
        self.assertNotEqual(check(self.db,9999,"view",4),"allow")

    def test_replay_twice(self):
        replay(self.db,[(1,2)])
        original = state(self.db)
        replay(self.db,[(1,2)])
        self.assertEqual(state(self.db),original)
        self.assertNotEqual(check(self.db,2,"view",2),"allow")

    def test_conflict(self):
        replay(self.db,[(1,1)])
        with self.assertRaises(ValueError):
            replay(self.db,[(1,3)])

    def test_journal_gap_rolls_back(self):
        original = state(self.db)
        with self.assertRaises(ValueError):
            replay(self.db,[(1,1),(3,3)])
        self.assertEqual(state(self.db),original)

    def test_invalid_subject_rolls_back(self):
        original = state(self.db)
        with self.assertRaises(ValueError):
            replay(self.db,[(1,9),(2,9999)])
        self.assertEqual(state(self.db),original)

    def test_missing_tail_detected(self):
        reference = state(self.db)
        replay(self.db,[(1,2)])
        with self.assertRaises(ValueError):
            validate(self.db,reference)

    def test_standby(self):
        with TemporaryDirectory() as d:
            result = drill(Path(d))
        self.assertEqual((result["grants"],result["revocations"],result["differences"]),(1000,25,0))


class MonitoringTests(unittest.TestCase):
    def setUp(self):
        self.samples = list(generate())
        self.normal = [Sample(i,1,140,30,60,1) for i in range(30)]

    def test_quiet_baseline(self):
        self.assertEqual(monitor(self.normal)["signals"],0)

    def test_robust_limits(self):
        self.normal[2] = replace(self.normal[2],latency=1500)
        self.assertEqual(limits(self.normal)["latency"],400)

    def test_noise(self):
        self.normal[21] = replace(self.normal[21],failed=40)
        self.assertFalse(monitor(self.normal)["tickets"])

    def test_gap(self):
        with self.assertRaises(ValueError):
            monitor(self.samples[1:])

    def test_invalid_percent(self):
        with self.assertRaises(ValueError):
            classify(replace(self.normal[1],failed=101),limits(self.normal))

    def test_simultaneous_independent_alert(self):
        s = replace(self.samples[92],cert_days=5)
        self.assertEqual(set(classify(s,limits(self.normal))),{"Certificate expiry","Directory outage"})

    def test_immediate_outage_and_no_duplicate_symptoms(self):
        t = monitor(self.samples[:93])["tickets"][-1]
        self.assertEqual((t["priority"],t["opened"],len(t["evidence"])),("P1",92,3))

    def test_recovery_waits_two_clean_minutes(self):
        self.assertEqual(monitor(self.samples[:101])["tickets"][-1]["status"],"open")
        self.assertEqual(monitor(self.samples[:102])["tickets"][-1]["closed"],101)

    def test_recurrence(self):
        for i in (20,21,24,25):
            self.normal[i] = replace(self.normal[i], failed=45)
        self.assertEqual(len(monitor(self.normal)["tickets"]),2)

    def test_scenarios(self):
        for seed_value in range(20):
            result = monitor(list(generate(seed_value)))
            self.assertEqual(result["signals"],56)
            self.assertEqual([t["opened"] for t in result["tickets"]],[25,47,69,92])
            self.assertEqual([t["closed"] for t in result["tickets"]],[33,56,75,101])

    def test_generated_artifacts(self):
        with TemporaryDirectory() as d:
            path = Path(d)
            run(path)
            events = [json.loads(line) for line in (path/"cloudwatch.jsonl").read_text().splitlines()]
            self.assertEqual(len(events),120)
            self.assertEqual(events[92]["DirectoryReady"],0)
            resources = json.loads((path/"cloudformation.json").read_text())["Resources"]
            self.assertEqual(len(resources),4)
            for r in resources.values():
                self.assertIn(r["Properties"]["MetricName"],events[0])
                self.assertFalse(r["Properties"]["ActionsEnabled"])
            html = (path/"index.html").read_text(encoding="utf8")
            self.assertNotIn("{{",html)
            self.assertEqual(html.count("<details>"),4)
            self.assertIn("iamlab_incidents_total 4",(path/"metrics.prom").read_text())


if __name__ == "__main__":
    unittest.main()
