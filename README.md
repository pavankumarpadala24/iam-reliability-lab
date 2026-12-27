# IAM Reliability Lab

**IAM Reliability Lab is a local identity and access management, SRE and infrastructure automation portfolio project.** It combines authenticated incident review, telemetry, synthetic authorization/revocation recovery, automated infrastructure provisioning, PostgreSQL high availability, backup/PITR drills and a bounded AIOps simulation.

[Skills](#skills-demonstrated) · [Measured results](#measured-results) · [Incident review service](#run-the-incident-review-service) · [Offline lab](#run-the-offline-lab)

**Optional infrastructure lab:** [Terraform provisioning, live WAL replication monitoring, Alertmanager and measured incident postmortems](INFRASTRUCTURE.md).

**Optional PostgreSQL HA and backup recovery:** [Patroni, etcd quorum, automatic failover and logical restore drill](HA_RECOVERY.md).

**Optional OCI/OKE lab:** [Cloud Terraform configuration, offline guardrail tests and deployment runbook](infra/oci-oke/README.md).

**Can a directory recover without giving revoked users their access back?**

This local Python project combines a synthetic identity service monitor with a SQLite recovery exercise. The dashboard shows how a service outage can trigger several alerts at once. The restore drill checks that recovery preserves authorization decisions, including changes made after the backup.

## Skills demonstrated

| Area | Code and operator evidence |
| --- | --- |
| IAM and application security | Python, FastAPI, Keycloak/OIDC, role/team authorization, separate service identities, audit history, revocation-safe recovery ([service](SERVICE.md), [offline lab](RUNBOOK.md)). |
| SRE and incident response | Synthetic login latency/failure/certificate monitoring, readiness, alert grouping, runbooks, [measured incident postmortems](INFRASTRUCTURE.md), AIOps classifier with explicit false negatives and human review ([AIOPS](AIOPS.md)). |
| Observability | Prometheus, Grafana, Alertmanager firing/resolved notifications, PostgreSQL WAL lag and streaming health ([infrastructure](INFRASTRUCTURE.md)). |
| Infrastructure as code | Terraform Docker provider, repeatable local apply/plan/destroy, pinned providers, private file credentials; [OCI VCN/OKE configuration and offline mock-plan guardrails](infra/oci-oke/README.md). OCI has not been deployed. |
| Database reliability and HA | PostgreSQL, synchronous physical replication, Patroni automatic failover, three-member etcd quorum, HAProxy writer routing, acknowledged event checks, former-primary rejoin, verified logical restore ([HA drill](HA_RECOVERY.md)). |
| Configuration management and disaster recovery | Ansible idempotent provisioning, pg_verifybackup, physical base backup, WAL archiving and timestamp-targeted PostgreSQL point-in-time recovery ([PITR](PITR_ANSIBLE.md)). |
| DevSecOps and automation | Docker Compose, GitHub Actions, Trivy IaC scans of local/OCI Terraform with private runtime material excluded ([audit](TRIVY_IAC.md)). |

## Measured results

All values are from synthetic local/CI exercises, not a real IAM service, production SLA, off-site recovery or cloud deployment.

| Exercise | Verified result | Evidence |
| --- | --- | --- |
| Terraform and replication monitoring | Applied 12 local resources; subsequent plan converged with no changes; 2,000 revocation events matched after replay; lag/disconnection alerts fired and resolved | [CI and generated postmortems](https://github.com/pavankumarpadala24/iam-reliability-lab/actions/runs/51943035622) |
| Automatic PostgreSQL failover | Local pg2 → pg1 in 19.73s, all 2,000 acknowledged events retained; former primary rejoined as replica; 4,003 backup rows restored with matched checksum and later write excluded | Operator-reported local drill; [independent passing CI](https://github.com/pavankumarpadala24/iam-reliability-lab/actions/runs/51949704372) |
| Ansible and PITR | Second provisioning run changed=0; verified physical backup; recovered 1,500 matching rows including 500 post-backup events before deletion, excluded later marker, source unchanged | [Passing PITR CI](https://github.com/pavankumarpadala24/iam-reliability-lab/actions/runs/51952729945) |
| OCI/OKE configuration | Terraform validation and three mock guardrail plans passed; **no cloud apply performed** | [OCI validation CI](https://github.com/pavankumarpadala24/iam-reliability-lab/actions/runs/51956093203) |
| Trivy Terraform configuration audit | 56 evaluated checks passed (38 local, 18 OCI); zero detected HIGH/CRITICAL failures in evaluated rules; OCI-specific coverage limited | [Passing Trivy CI](https://github.com/pavankumarpadala24/iam-reliability-lab/actions/runs/51956093375) |
| Regression suite | All six pull-request workflows passed at tested commit `ee275bd6a1f0` | [IAM checks](https://github.com/pavankumarpadala24/iam-reliability-lab/actions/runs/51956093315) · [Terraform replication](https://github.com/pavankumarpadala24/iam-reliability-lab/actions/runs/51956093202) · [HA/backup](https://github.com/pavankumarpadala24/iam-reliability-lab/actions/runs/51956093252) · [Ansible/PITR](https://github.com/pavankumarpadala24/iam-reliability-lab/actions/runs/51956093198) · [OCI validation](https://github.com/pavankumarpadala24/iam-reliability-lab/actions/runs/51956093203) · [Trivy IaC](https://github.com/pavankumarpadala24/iam-reliability-lab/actions/runs/51956093375) |

**Portfolio companion:** [BankFlow](https://github.com/pavankumarpadala24/BankFlow) demonstrates transactional APIs, resilience, Kubernetes/Helm/HPA, Vault, Argo CD, OpenTelemetry/Jaeger, Trivy security gating and load testing. The repositories are independent local labs.

**Scope:** HA and PITR use one local Docker host and synthetic data. There is no off-site backup, cross-region failover, production on-call/SLA or live OCI/OKE deployment claim. On memory-constrained laptops, stop unused lab containers without deleting volumes before starting another lab.

## Explore AI-assisted incident triage

[Try the interactive AIOps demo](https://pavankumarpadala24.github.io/iam-reliability-lab/aiops.html) · [Run the experiment](AIOPS.md) · [Review the confusion matrix](sample/benchmark.json)

Adjust login failures, latency or certificate expiry to see a random forest rank incident hypotheses. Compare its output with the independent rules and inspect the supporting measurements. The service flags conflicting signals for a person to review. It cannot approve a case or change access.

Across 2,000 held-out synthetic observations, binary anomaly F1 was 0.925 for the classifier and 0.867 for the existing rules. The classifier missed 88 abnormal observations. The benchmark describes this simulation only.

## Run the incident review service

[Open the dashboard](https://pavankumarpadala24.github.io/iam-reliability-lab/) for a static walkthrough. [Follow the service guide](SERVICE.md) to run the authenticated API and live monitoring locally.

The optional Docker Compose stack connects a FastAPI review queue to Keycloak, PostgreSQL, Prometheus and Grafana. The integration check exercises separate service identities, verifies audit history after restart and checks that Prometheus can scrape the API. A separate drill restores a PostgreSQL dump into an isolated database and compares the records.

## Run the offline lab

Use Python 3.10 or later with SQLite. The lab uses only the standard library. It needs no account, credentials, packages or network connection.

1. Unzip the project and open a terminal inside the folder containing `lab.py`.
2. Run the commands below. On Windows, substitute `py` for `python` if needed.
3. Open `output/index.html` in a browser. Expand INC-004 to see the outage evidence and recovery steps. A previously generated copy is in `sample/index.html`.

```sh
python -m unittest -v
python lab.py
```

Use `python lab.py --seed 7 --out output/run7` for another noise pattern. Each invocation replaces the five report files in its output directory. The disposable databases live in a fresh temporary directory and are removed automatically.

## What to look for

| Exercise | Result in the included sample |
|---|---|
| Authorization | An authorized team approver succeeds. Self-approval, unauthorized roles and cross-team access fail. |
| Monitoring | 120 simulated one-minute observations, each summarizing 100 login attempts |
| Incident response | 56 abnormal signal observations grouped into 4 incidents |
| Recovery | 1,000 grants restored, 25 post-snapshot revocations replayed and 0 state differences |
| Verification | 23 tests covering access policy, recovery, detection, incident lifecycle and report generation |

The 56 observations count each signal in each abnormal minute. They include repeated symptoms of the same event. They are not separate incidents or evidence of a real-world alert reduction.

## Components

- **directory.py** stores access grants for five teams. The policy checks the actor, role, team and requester. An audit entry records each decision. Identity IDs are fixtures supplied by the caller. The lab models authorization and assumes authentication has already occurred.
- **monitor.py** generates a time series, estimates thresholds with the median and median absolute deviation, and assigns incidents to runbooks. Detection uses statistical rules. The simulation clock advances without sleeping.
- **lab.py** runs the scenarios, associates the local recovery drill with the outage and writes the reports. The telemetry recovers on its scripted schedule independently of the database operation.
- **report.html** is the offline template. The generated dashboard includes SVG charts and expandable incident cards. All data stays local.
- **test_lab.py** checks both expected behavior and failure cases. The included GitHub Actions workflow runs the suite on Linux with Python 3.10 and 3.12 when enabled in a repository.

## How the monitor decides

The first 20 samples provide a known healthy baseline. For failure percentage and login latency the threshold is the larger of the fixed floor and the median plus six times the scaled median absolute deviation. The fixed floors are 10% and 400 ms. A certificate with 14 days or less remaining triggers a renewal warning.

Two consecutive abnormal samples open a ticket, except that failed readiness opens a P1 immediately. A directory outage absorbs related login failures and latency symptoms. A separate certificate warning can still open its own incident. Two clean samples close a ticket. After closure, a fresh breach opens a new ticket. Missing minute numbers stop the analysis to avoid inferring recovery from absent data.

## Monitoring exports

| File | Use |
|---|---|
| `report.json` | Inspect the timeline, threshold values, ticket history and restore result. |
| `metrics.prom` | Read a point-in-time Prometheus text snapshot of the final minute, total incidents and restore duration. |
| `cloudwatch.jsonl` | Inspect 120 CloudWatch Embedded Metric Format log events with one-minute timestamps ending at the current minute. |
| `cloudformation.json` | Review four optional CloudWatch alarm definitions with actions disabled. These use the fixed floors and do not perform the local correlation logic. |
| `index.html` | Open the self-contained report offline. |

The AWS files are configuration examples. Tests check JSON structure, metric names and action settings locally. They do not provision resources or validate AWS ingestion. No agent, alert destination, cloud account or IAM permissions are configured. Regenerate events before a separate cloud trial, since sample timestamps age.

## Further reading

See [Incident review and recovery procedure](RUNBOOK.md) for an operator walkthrough and [Practice exercises](PRACTICE.md) for experiments that change the outcome.

## Automated point-in-time recovery

See [Ansible and PITR lab](PITR_ANSIBLE.md) for repeatable provisioning, physical backups, WAL archiving and timestamp-targeted recovery.

## Infrastructure security audit

See [Trivy configuration audit](TRIVY_IAC.md) for recorded Docker/OCI Terraform misconfiguration findings without cloud credentials or Terraform apply.
