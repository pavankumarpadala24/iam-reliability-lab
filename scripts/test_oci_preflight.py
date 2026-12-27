import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
import oci_preflight as pre


class PreflightTests(unittest.TestCase):
    def test_public_cidr(self):
        self.assertEqual(pre.public_cidr("8.8.8.8"), "8.8.8.8/32")
        for bad in ("0.0.0.0/0", "192.168.1.1", "192.0.2.1", "224.0.0.1", "::1", "8.8.8.8/24"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                pre.public_cidr(bad)

    def test_discovery_uses_read_only_calls_and_closed_gate(self):
        oci = Mock(side_effect=[
            [{"name":"root","id":"ocid1.tenancy.mock","lifecycle-state":"ACTIVE"},
             {"name":"lab","id":"ocid1.compartment.mock","lifecycle-state":"ACTIVE"},
             {"name":"old","id":"ocid1.compartment.old","lifecycle-state":"DELETED"}],
            [{"name":"MOCK-AD-1"}],
            {"kubernetes-versions":["v1.9.0","v1.32.2"]},
            {"kubernetes-versions":["v1.32.2"],
             "shapes":["VM.Standard.A1.Flex","VM.Standard.E4.Flex","VM.Standard.A1"],
             "sources":[{"source-type":"IMAGE","source-name":"OKE-arm-test","image-id":"ocid1.image.mock"}]},
        ])
        inputs = iter(["1","yes","1","1","1","1","1","","","","8.8.8.8"])
        with contextlib.redirect_stdout(io.StringIO()):
            config = pre.discover(oci, "DEFAULT", "test-region-1", lambda _: next(inputs))
        self.assertFalse(config["allow_cloud_resources"])
        self.assertEqual(config["compartment_id"], "ocid1.compartment.mock")
        self.assertEqual(config["node_shape"], "VM.Standard.A1.Flex")
        self.assertEqual(config["kubernetes_version"], "v1.32.2")
        self.assertEqual(config["node_count"], 2)
        operations = [call.args[:3] for call in oci.call_args_list]
        self.assertEqual(operations, [
            ("iam","compartment","list"), ("iam","availability-domain","list"),
            ("ce","cluster-options","get"), ("ce","node-pool-options","get")])
        self.assertIn("AARCH64", oci.call_args_list[-1].args)
        self.assertIn("v1.32.2", oci.call_args_list[-1].args)

    def test_config_exclusive_and_private(self):
        with tempfile.TemporaryDirectory() as root:
            target = Path(root)/"lab.tfvars.json"
            pre.write_private(target, {"allow_cloud_resources": False})
            self.assertEqual(target.stat().st_mode & 0o777, 0o600)
            self.assertFalse(json.loads(target.read_text())["allow_cloud_resources"])
            with self.assertRaises(FileExistsError):
                pre.write_private(target, {"allow_cloud_resources": True})

    def test_summary_hides_identifiers_and_detects_destructive_actions(self):
        r = {"mode":"managed","type":"oci_core_vcn","address":"private_identifier",
             "change":{"actions":["create"],"after":{"compartment_id":"secret-id"}}}
        with contextlib.redirect_stdout(io.StringIO()) as out:
            pre.summarize_plan({"resource_changes":[r]})
        self.assertIn("oci_core_vcn", out.getvalue())
        self.assertNotIn("secret-id", out.getvalue())
        self.assertNotIn("private_identifier", out.getvalue())
        r["change"]["actions"] = ["delete","create"]
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(ValueError):
            pre.summarize_plan({"resource_changes":[r]})

if __name__ == "__main__":
    unittest.main()
