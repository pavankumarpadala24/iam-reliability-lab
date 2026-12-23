"""Behavioral checks for the advisory classifier and the API boundary."""
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from fastapi.testclient import TestClient
from monitor import BOOK, Sample
from ops.api import build, local_verifier
from ops.aiops import DOWN, LOGIN, NORMAL, assess, replay_case, route, fixtures
from ops.store import Store


class AnalysisTests(unittest.TestCase):
    def test_all_replays(self):
        for i,topic in enumerate(BOOK,1):
            case = replay_case(f"INC-{i:03}")
            self.assertEqual(case["hypothesis"],topic)
            self.assertEqual(case["procedures"][0]["text"],BOOK[topic][1])
            self.assertEqual(case["decision"],"supported")

    def test_clock_is_not_a_feature(self):
        s = Sample(1,25,158,32,80,1)
        self.assertEqual(assess(s),assess(replace(s,minute=92)))

    def test_no_alert(self):
        result = assess(Sample(1,2,140,32,60,1))
        self.assertEqual(result["decision"],"normal")
        self.assertEqual(result["procedures"],[])

    def test_mixed_alerts_survive(self):
        result = assess(Sample(1,100,2000,1800,5,0))
        self.assertEqual(result["decision"],"review")
        self.assertEqual(len(result["procedures"]),2)
        self.assertIn(DOWN,result["alerts"])

    def test_disagreement(self):
        self.assertEqual(route({NORMAL:0.99,DOWN:0.01},{DOWN:["not ready"]})[0],"review")

    def test_uncertainty(self):
        self.assertEqual(route({NORMAL:0.45,LOGIN:0.55},{})[0],"review")

    def test_watch_without_rule(self):
        self.assertEqual(route({NORMAL:0.1,LOGIN:0.9},{})[0],"watch")

    def test_counterfactual_explanation(self):
        row = assess(Sample(1,2,140,32,4,1))
        self.assertEqual(row["evidence"][0]["metric"],"Certificate days left")
        self.assertGreater(row["evidence"][0]["score_drop"],0.1)

    def test_fixture_split(self):
        self.assertNotEqual(list(fixtures(601,10)),list(fixtures(88021,10,True)))


class EndpointTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Store(str(Path(tmp.name)/"cases.db"))
        tokens = {k:k*4 for k in ("lab-observer","lab-operator","lab-reviewer")}
        self.auth = {"Authorization":"Bearer "+tokens["lab-observer"]}
        self.api = TestClient(build(self.store,local_verifier(tokens)))
        self.api.__enter__()
        self.addCleanup(self.api.__exit__,None,None,None)
        self.sample = dict(failed=31,latency=155,directory_ms=40,cert_days=60,ready=1)

    def test_authenticated_only(self):
        self.assertEqual(self.api.get("/aiops/incidents/INC-001").status_code,401)
        self.assertEqual(self.api.post("/aiops/analyze",json=self.sample).status_code,401)

    def test_invalid_data(self):
        for delta in ({"ready":2},{"failed":101},{"latency":-1},{"failed":"31"},{"title":"Login failures"}):
            response = self.api.post("/aiops/analyze",headers=self.auth,json=self.sample|delta)
            self.assertEqual(response.status_code,422)

    def test_unknown_case(self):
        self.assertEqual(self.api.get("/aiops/incidents/missing",headers=self.auth).status_code,404)

    def test_advisory_only(self):
        before = self.store.cases()
        r = self.api.post("/aiops/analyze",headers=self.auth,json=self.sample).json()
        self.assertTrue(r["advisory_only"])
        self.assertEqual(r["hypothesis"],LOGIN)
        self.assertEqual(before,self.store.cases())
        self.assertEqual([],self.store.history())

    def test_metric(self):
        self.api.get("/aiops/incidents/INC-004",headers=self.auth)
        self.assertIn('iamlab_aiops_total{decision="supported"} 1',self.api.get("/metrics").text)
