# Terraform configuration audit with Trivy

This opt-in audit scans the committed Docker Terraform and OCI OKE Terraform directories for high/critical built-in misconfiguration findings. It never invokes Terraform, reads a local state file, uses OCI credentials, or applies infrastructure. An isolated temporary Git archive prevents scanning untracked local plans, state or secrets.

On macOS:

```bash
brew install trivy
python3 scripts/trivy-iac.py
```

The report in `test-results/trivy-iac/report.json` records each scanned scope, reported target/check counts, finding severity and policy status. A completed scan is not proof that all security rules passed; check the actual count. Use `python3 scripts/trivy-iac.py --enforce` to reject detected HIGH/CRITICAL failures.

Trivy's built-in policy coverage varies by provider and may not recognize every OCI resource or evaluate a mocked plan. No findings therefore does not mean OCI is secure. Retain the existing Terraform mock guardrail tests and separately review IAM rights, network rules, encryption, availability, costs and provider-specific policies before any real deployment. No cloud resource is created by this scan.
