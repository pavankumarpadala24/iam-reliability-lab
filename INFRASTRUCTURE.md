# Optional Terraform IAM replication and alerting lab

This is a separate local infrastructure exercise for the IAM Reliability Lab.
Terraform creates and destroys Docker resources: a private bridge network, two
PostgreSQL 16 volumes, a primary and physical streaming standby, a read-only
metrics exporter, Prometheus and Alertmanager. It does not create cloud
resources, alter the base IAM service database, grant or revoke any real
identity, or require a cloud account.

```mermaid
flowchart LR
  TF[Terraform Docker provider] --> NET[Isolated Docker network]
  NET --> P[(PostgreSQL primary)]
  NET --> S[(PostgreSQL standby)]
  P -->|Asynchronous WAL| S
  P --> E[Replication exporter]
  S --> E
  E -->|Scraped metrics| M[Prometheus rules]
  M --> A[Alertmanager]
  A -->|Firing and resolved webhooks| E
  T[Incident drill] --> S
  E --> R[Measured postmortems]
```

## Start and inspect

Requires Terraform 1.6+, local Docker Desktop or Engine, Python 3.9+, Bash and
OpenSSL. Use only a local Docker socket. If on macOS and the default Docker
socket is unavailable, configure `DOCKER_HOST` to your local Docker Desktop
socket before running Terraform.

```bash
bash scripts/prepare-terraform-lab.sh
terraform -chdir=infra/terraform init
terraform -chdir=infra/terraform fmt -recursive
terraform -chdir=infra/terraform validate
terraform -chdir=infra/terraform plan -out=lab.tfplan
terraform -chdir=infra/terraform apply lab.tfplan
terraform -chdir=infra/terraform plan -detailed-exitcode
```

A plan with exit code 0 after apply shows that this local configuration is
converged. Inspect the plan before providing permission to apply. Local
containers are named `iam-infra-lab-*`, and ports bind to loopback only:

- Prometheus: http://127.0.0.1:9095
- Alertmanager: http://127.0.0.1:9096
- Metrics: http://127.0.0.1:9105/metrics
- Captured delivery metadata: http://127.0.0.1:9105/deliveries

The default IAM Compose lab continues to use its own services and volumes.
The Terraform provider is pinned. Generated secret files live under the
ignored private directory `infra/terraform/.private/` (mode 0700); the
password values are not interpolated into Terraform variables or the
container environment. The database owner, replication role and monitoring
role are distinct. File-backed secrets and Terraform state must remain
private. No paid cloud services or external messaging accounts are used.

## Metrics and alert delivery

| Signal | Meaning |
| --- | --- |
| iam_primary_up, iam_standby_up | The monitor's PostgreSQL query succeeds |
| iam_replication_connected | Primary observes the expected streaming WAL receiver |
| iam_replication_lag_bytes | Primary current WAL LSN minus replica replay LSN |
| iam_standby_in_recovery | Standby confirms recovery mode |
| iam_standby_replay_paused | Standby replay pause state |

The exporter connects with a monitoring role, not the database owner; short
connection and SQL statement timeouts prevent hung metrics queries. When
a query fails, the corresponding up indicator becomes zero rather than
reporting successful recovery. Prometheus detects sustained lag above 16 KiB,
a disconnected replication dependency, or exporter unavailability. Alertmanager
groups alerts by name and sends firing/resolved updates to a local webhook.
The receiver retains bounded name/status/receipt metadata in memory. It
does not email or page an external recipient, and restart loses the buffer.

## Real fault drills and measured incident postmortems

```bash
python3 scripts/terraform-replication-drill.py
```

The script waits for healthy streaming replication and then conducts two
controlled exercises:
1. Pause WAL replay, write 2,000 synthetic revocation audit events to the
   primary, observe byte lag and a firing webhook, verify the standby has
   not yet replayed the events, resume WAL replay, compare the target WAL LSN
   and exact event count, and observe a resolved webhook.
2. Stop the standby, verify the disconnected alert is delivered, restart
   the same standby volume, verify streaming resumes and observe a resolved
   notification.

Each drill restores the manipulated component in a cleanup block. It never
promotes a stale standby. A lab interrupted by the operator may need manual
recovery using the commands below.

The generated files under `test-results/terraform/` are based on observed
measurements, not example timing estimates:
- `incidents.json`: trigger, webhook, mitigation and resolution timestamps;
  observed lag and validated record count for the replay incident.
- `incident-postmortems.md`: incident scope, cause, measured timeline,
  mitigation, verification, and follow-up actions.
- `drill.txt` in CI: console verification output.

The dedicated GitHub Actions workflow validates Terraform, plans/applies,
checks convergence, runs both live drills, uploads the measured artifacts
and destroys only the disposable resources.

## Operator runbook

- **Lag high:** compare `pg_stat_replication` and `pg_get_wal_replay_pause_state()`;
  confirm that the primary is accepting writes. Do not use the stale standby
  as authoritative and never promote it automatically.
- **Standby disconnected:** check the standby container status, PostgreSQL
  logs, connection and replication slot state. Restart the same standby
  when appropriate and verify it is still in recovery and replay is current.
- **Exporter unavailable:** verify its container, monitor role and metrics
  endpoint. Do not treat a missing lag sample as healthy.
- **Restore the drill:** run the following in the Terraform lab only.

```bash
docker start iam-infra-lab-standby
docker exec iam-infra-lab-standby psql -U iamlab -d iam -X -c "SELECT pg_wal_replay_resume()"
docker exec iam-infra-lab-primary psql -U iamlab -d iam -X -c \
  "SELECT application_name,state,pg_wal_lsn_diff(pg_current_wal_lsn(),replay_lsn) AS lag_bytes FROM pg_stat_replication"
```

Inspect Alerts in Prometheus and Alertmanager and verify resolved delivery.
A lost or invalid physical replication slot may require an intentional
fresh lab deployment; no data is deleted automatically.

## Destroy the disposable lab

```bash
terraform -chdir=infra/terraform plan -destroy
terraform -chdir=infra/terraform destroy
```

Terraform destroys its own containers, network and synthetic ledger volumes.
Preserve the measured reports before cleanup. The separate Compose IAM lab
is not affected. The private credentials remain on disk for reuse; remove
them only after confirming you no longer need the Terraform lab.

## Boundaries

This demonstrates local IaC, actual monitoring, delivery and incident
recovery. Both database instances and the monitoring services share one host.
Replication is asynchronous, with no automated promotion or off-site
durability. Internal DB/monitoring traffic is private-network HTTP/TCP
in this IAM lab; BankFlow's separate secure lab demonstrates verified TLS.
The incident detection/recovery times describe synthetic fault drills, not
real on-call shifts, customer impact, or production SLAs.
