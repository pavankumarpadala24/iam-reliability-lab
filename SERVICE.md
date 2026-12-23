# Incident review service

The local service models the work **after** an alert. Four resolved synthetic episodes become pending reviews. An operator records acknowledgement and a second identity approves the review. The review changes audit and queue data only. It never modifies an access grant.

## Start on macOS or Linux

Use Docker Compose v2 and Python 3.10+ in the repository root. The first command generates five random local secrets in a private, ignored file. Keep that file on your machine.

```sh
python3 -m ops.setup
docker compose up -d --build
docker compose run --rm verify
docker compose exec -T db sh < ops/restore.sh
```

The verification container waits for startup, obtains short-lived Keycloak service tokens and runs the INC-004 review. It checks anonymous reads, read-only writes, duplicate acknowledgements and self-approval. Rerunning the command verifies the existing audit history and avoids duplicating it.

- [Grafana overview](http://localhost:3000/d/iam-review) shows current storage readiness, the review queue, HTTP responses and service availability. Wait for two 5-second scrapes.
- [Prometheus rules](http://localhost:9090/rules) shows the API outage, storage failure and access denial rules. These rules evaluate locally. There is no external notification channel.
- [FastAPI explorer](http://localhost:8000/docs) documents access requirements. The [health check](http://localhost:8000/health), [storage check](http://localhost:8000/ready) and [metrics](http://localhost:8000/metrics) are open on the local demo.

Stop the stack with `docker compose down`. PostgreSQL keeps its named volume. Keep the same .env file when restarting. The database, identity provider and verification client use the internal Docker network. Only the three web services bind to the host loopback interface. This development configuration uses internal HTTP, Keycloak development mode and anonymous local Grafana viewing. Keep it off public networks.

See [AIOPS.md](AIOPS.md) for the authenticated model endpoints, Grafana decision counters and benchmark.

## What a restart and restore test establish

```sh
docker compose restart api
docker compose run --rm verify
docker compose exec -T db sh < ops/restore.sh
```

The first check rereads revisions 1 and 2 with different actor IDs after restart. The second creates a PostgreSQL custom-format dump, restores it into a fresh temporary database, compares the two tables in a stable row order, then removes the temporary copy. Run the drill with writes paused. A concurrent edit can cause a comparison failure. This exercises a logical restore on a single host. It does not simulate a cross-region failover or produce a durable off-site backup.

The separate SQLite exercise in `lab.py` tests a different risk. Replaying changes after the snapshot ensures all 25 revoked identities remain blocked.

## Python-only path

For a quick walkthrough without Docker, use an isolated virtual environment.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest -v
python -m unittest ops.checks -v
python -m ops.anomaly
python -m ops.api
```

Use [the API explorer](http://127.0.0.1:8000/docs). The terminal displays three temporary tokens for the local simulation. Keep them private and enter only the token value in Authorize. Use Logout before switching roles. The demo resets these tokens when the process stops. It keeps review state in operations.db.

1. As viewer, read GET /incidents and choose a pending case. Try POST /triage with the description “Directory latency”. Inspect the source and advisory text.
2. As operator, acknowledge that case. A repeated acknowledgement returns 409. Attempting approval as operator returns 403.
3. As reviewer, approve the acknowledged case. Inspect GET /audit for two different actors.
4. Stop the process with Ctrl+C before starting the container stack on the same port.

## Design choices

| Function | Implementation | Limit |
|---|---|---|
| Identity | Keycloak service accounts and RS256 bearer tokens in Compose. A configured issuer, audience, expiry and client ID are checked. | Client credentials demonstrate service identity. Browser SSO and staff MFA are outside the demo. |
| Review | PostgreSQL or local SQLite, versioned state changes and audit writes in one transaction. | Review approval has no remediation privileges. |
| Triage | Local TF-IDF ranks four runbook entries by cosine similarity. Weak or ambiguous matches abstain. | Text retrieval only. No LLM or automatic root cause diagnosis. |
| Monitoring | Prometheus scrapes live API counters. Grafana displays the results. | The four seeded incident records remain synthetic. |
| Detection | Existing threshold rules group symptoms. Isolation Forest runs independently as a benchmark. | All benchmark windows are scripted. |

## Model evaluation

The baseline fits Isolation Forest to 600 healthy observations from seeds 0–29, then scores 2,400 simulated minutes from seeds 100–119. The event windows provide labels only for scoring. The model does not see time or labels. Check false negatives by incident type before quoting aggregate performance. A field that stays constant during training gives a tree no useful split. Certificate expiry and readiness therefore need explicit checks. This is why the benchmark has no authority to suppress an alarm.
