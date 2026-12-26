#!/usr/bin/env python3
"""Scan committed local and OCI Terraform configuration; never invoke Terraform apply."""
import argparse
from collections import Counter
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT=Path(__file__).resolve().parents[1]

def run(args, **kwargs):
    return subprocess.run(args,cwd=ROOT,check=True,**kwargs)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--enforce",action="store_true",help="Fail on reported HIGH/CRITICAL failures")
    args=p.parse_args()
    if not shutil.which("trivy"):
        raise SystemExit("Install Trivy first (macOS: brew install trivy)")
    revision=run(["git","rev-parse","HEAD"],capture_output=True,text=True).stdout.strip()
    scopes=("infra/terraform","infra/oci-oke")
    reports=[]
    findings=[]
    with tempfile.TemporaryDirectory(prefix="iam-trivy-") as directory:
        tmp=Path(directory)
        src=tmp/"source"
        src.mkdir()
        archive=tmp/"iac.tar"
        # Only the committed IaC, never the user's local tfstate, plans, tfvars or keys.
        run(["git","archive","--format=tar","-o",str(archive),"HEAD",*scopes])
        run(["tar","-xf",str(archive),"-C",str(src)])
        for index,scope in enumerate(scopes):
            report=tmp/f"report-{index}.json"
            run(["trivy","config","--severity","HIGH,CRITICAL","--include-non-failures","--format","json",
                 "--output",str(report),"--exit-code","0",str(src/scope)],timeout=600)
            doc=json.loads(report.read_text())
            if not isinstance(doc.get("SchemaVersion"),int):
                raise ValueError("Invalid Trivy report")
            statuses=Counter()
            targets=set()
            for target in doc.get("Results") or []:
                targets.add(Path(target.get("Target","")).name)
                for item in target.get("Misconfigurations") or []:
                    status=item.get("Status","UNKNOWN")
                    statuses[status]+=1
                    if status=="FAIL":
                        findings.append({"scope":scope,"target":Path(target.get("Target","")).name,
                                         "id":item.get("ID"),"severity":item.get("Severity"),"title":item.get("Title")})
            reports.append({"scope":scope,"reported_targets":sorted(targets),"reported_check_statuses":dict(statuses)})
    result={"revision":revision,"scans_completed":True,"scopes":reports,
            "policy_passed":not findings,"high_critical_failures":len(findings),"findings":findings,
            "coverage_limit":"Trivy built-in rules do not guarantee OCI-specific resource or policy coverage; existing Terraform mock guardrail tests remain separate."}
    out=ROOT/"test-results"/"trivy-iac"
    out.mkdir(parents=True,exist_ok=True)
    (out/"report.json").write_text(json.dumps(result,indent=2)+"\n")
    print("PASS: Trivy configuration scans completed for local Docker Terraform and OCI OKE Terraform (no apply)",flush=True)
    for r in reports:
        print(r["scope"],"reported targets:",len(r["reported_targets"]),"check statuses:",r["reported_check_statuses"],flush=True)
    print("HIGH/CRITICAL config failures:",len(findings),"; policy:", "PASS" if not findings else "FAIL",flush=True)
    print("Measured report: test-results/trivy-iac/report.json",flush=True)
    if args.enforce and findings:
        raise SystemExit(1)

if __name__=="__main__":
    main()
