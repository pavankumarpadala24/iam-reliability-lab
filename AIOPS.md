# AIOps incident triage

[Try the interactive replay](https://pavankumarpadala24.github.io/iam-reliability-lab/aiops.html) or run the authenticated API below. The browser uses exported decision trees. Observations are synthetic, and no inputs leave the page.

## Demonstrate it on a Mac

From the repository root with Docker Desktop running, keep your existing .env file. No external AI account or paid service is required.

```sh
git pull --ff-only origin main
python3 -m ops.setup
docker compose up -d --build
docker compose run --rm -e SHOW_ANALYSIS=1 verify
docker compose run --rm --no-deps api python -m ops.benchmark
```

The verification command gets a short-lived viewer token from Keycloak, replays all four cases and checks a simultaneous outage and certificate warning. It then exercises the lab's existing two-person review for INC-004. Only that separate review can change its state. The AIOps endpoints have no write path. In [Grafana](http://localhost:3000/d/iam-review), look for the decisions panel after a few scrapes. If the previous container still shows four panels, refresh the dashboard after provisioning.

## What happens during a review

1. GET `/aiops/incidents/INC-002` reconstructs the observation when the original detector opened that case. Only five numbers reach the model. No label, incident ID, time, free text or account information is an input.
2. A 48-tree random forest ranks normal operation, login failures, directory latency, certificate expiry and directory outage. A score describes the fitted model and has no calibration guarantee.
3. The service replaces each measurement with a fixed normal reference, one at a time, and ranks the change in the winning score. These sensitivity checks explain which inputs mattered. They cannot prove the cause of an incident.
4. Existing threshold alerts remain independent. The response includes the relevant procedure from monitor.py, the measurements and the decision. No remediation command is run. The database acknowledgement and independent approval steps remain separate.
5. Prometheus scrapes the cumulative `iamlab_aiops_total` counter by decision. HTTP requests, retries and replays count as assessments. They do not count unique incidents.

For new telemetry, use POST `/aiops/analyze` in the authenticated [API explorer](http://localhost:8000/docs). See [SERVICE.md](SERVICE.md) for temporary viewer tokens in Python-only mode. Pass failures per 100 attempts, login p95 and directory lookup in milliseconds, days to expiry, and a binary readiness value.

```json
{"failed":100,"latency":2000,"directory_ms":1800,"cert_days":5,"ready":0}
```

The result is **review** because the outage and certificate warning both need attention. Even a high model score cannot hide that second alert.

| Decision | Meaning |
|---|---|
| supported | A single active rule agrees with the leading model class. Verify the cited procedure before acting. |
| review | Multiple active rules, disagreement, top score below 0.70 or lead below 0.20. An analyst should investigate. |
| watch | The model suggests an abnormal pattern without an active rule. Check another observation. |
| normal | A confident normal classification and no active rule. |

## Evaluation and limitations

The experiment uses 4,000 generated training observations (seed 601) and a fixed, separately generated test set of 2,000 (seed 88021). The test distribution includes slower healthy lookups, weaker login spikes, less severe delays and occasional stale readiness signals. Scenario labels are sampled before telemetry. Some normal observations include transient spikes. Both datasets use the same simulator family, so this measures behavior in the lab only.

| Binary detector on the same test observations | True positives | False positives | Misses | Precision | Recall | F1 |
|---|---:|---:|---:|---:|---:|---:|
| Original Isolation Forest | 547 | 868 | 105 | 38.7% | 83.9% | 0.529 |
| Existing alert rules | 546 | 62 | 106 | 89.8% | 83.7% | 0.867 |
| Supervised random forest | 564 | 4 | 88 | 99.3% | 86.5% | 0.925 |

The original Isolation Forest fits 600 healthy observations from the earlier, narrower generator. It has no labelled training data. The new classifier has labelled examples, so the performance difference includes changes in training data and supervision. A threshold rule is a meaningful second baseline. Scores here evaluate individual observations before review routing or alert persistence. The 652 abnormal observations need not represent 652 independent incidents.

The new classifier missed 66 login failure samples and 22 latency samples. It also classified 11 latency samples as login failures. Five-class macro F1 was 0.935. The independent review policy routed 150 observations for review, including disagreements. A low false-positive count does not justify replacing existing alerting. No real account, production incident or cloud availability claim follows from the exercise.

Reproduce the [reference results](sample/benchmark.json) with Python 3.12 and scikit-learn 1.8.0. Run `python -m ops.benchmark` and `python -m unittest ops.checks ops.check_aiops -v` after installing requirements. Minor differences are possible across package versions.
