"""Extra API tests. Run with python -m unittest ops.checks -v."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from ops.store import Store
from ops.api import build,local_verifier


class ReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Store(str(Path(tmp.name)/"state.sqlite"))
        self.tokens = {client:client*4 for client in ("lab-observer","lab-operator","lab-reviewer")}
        self.api = TestClient(build(self.db,local_verifier(self.tokens)))
        self.api.__enter__()
        self.addCleanup(self.api.__exit__,None,None,None)

    def auth(self, name):
        return {"Authorization":"Bearer "+self.tokens["lab-"+name]}

    def post(self,role="operator",event="acknowledge",case="INC-004"):
        return self.api.post(f"/incidents/{case}/{event}",headers=self.auth(role))

    def test_no_anonymous_access(self):
        for path in ("/incidents","/audit"):
            self.assertEqual(self.api.get(path).status_code,401)

    def test_invalid_token(self):
        self.assertEqual(self.api.get("/incidents",headers={"Authorization":"Bearer wrong"}).status_code,401)

    def test_readonly(self):
        self.assertEqual(len(self.api.get("/incidents",headers=self.auth("observer")).json()),4)
        self.assertEqual(self.post("observer").status_code,403)

    def test_wrong_role(self):
        self.assertEqual(self.post("reviewer").status_code,403)
        self.assertEqual(self.post("operator","approve").status_code,403)

    def test_wrong_order(self):
        self.assertEqual(self.post("reviewer","approve").status_code,409)

    def test_same_person(self):
        self.post()
        with self.assertRaises(PermissionError):
            self.db.transition("INC-004","lab-operator","approve")
        self.assertEqual(len(self.db.history()),1)

    def test_duplicate(self):
        self.assertEqual(self.post().status_code,200)
        self.assertEqual(self.post().status_code,409)
        self.assertEqual(len(self.db.history()),1)

    def test_unknown_case(self):
        self.assertEqual(self.post(case="INC-999").status_code,404)

    def test_persist_and_audit(self):
        self.post()
        self.assertEqual(self.post("reviewer","approve").json()["state"],"reviewed")
        self.db.initialize()
        events = self.api.get("/audit",headers=self.auth("observer")).json()
        self.assertEqual([row["event"] for row in events],["acknowledge","approve"])
        self.assertEqual(self.db.cases()[0]["state"],"reviewed")

    def test_counters(self):
        self.post("observer")
        self.post()
        text = self.api.get("/metrics").text
        self.assertIn('iamlab_responses_total{code="403"} 1',text)
        self.assertIn('iamlab_cases{state="acknowledged"} 1',text)
        self.assertNotIn("lab-operator",text)

    def test_downstream(self):
        with patch.object(self.db,"cases",side_effect=RuntimeError("offline")):
            self.assertEqual(self.api.get("/health").status_code,200)
            self.assertEqual(self.api.get("/ready").status_code,503)
            self.assertIn("iamlab_storage_ready 0",self.api.get("/metrics").text)

    def test_token_configuration(self):
        with self.assertRaises(ValueError):
            local_verifier(dict.fromkeys(self.tokens,"x"*32))

    def test_runbook_requires_identity(self):
        self.assertEqual(self.api.post("/triage",json={"description":"certificate expiry"}).status_code,401)

    def test_cited_runbooks(self):
        for topic in ["Login failures","Directory latency","Certificate expiry","Directory outage"]:
            result = self.api.post("/triage",headers=self.auth("observer"),
                                   json={"description":topic}).json()
            self.assertTrue(result["match"])
            self.assertIn(topic,result["source"])
        self.assertEqual(self.db.history(),[])

    def test_abstention(self):
        response = self.api.post("/triage",headers=self.auth("operator"),
                                 json={"description":"printer ink levels"}).json()
        self.assertFalse(response["match"])
