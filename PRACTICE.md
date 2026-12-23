# Demonstrate the project

## Five-minute walkthrough

1. Start with the access risk. A snapshot can restore a valid database containing stale permissions.
2. Open the sample dashboard and expand INC-004. Explain why a failed readiness probe takes priority over correlated login failures. Point out that certificate expiry remains independent.
3. Run `python -m unittest -v`. Locate the journal gap and missing tail tests. The first checks atomic rollback, while the second checks the reference comparison.
4. Run `python lab.py`. Inspect the recovery object in `output/report.json` and the alarm names in `output/cloudformation.json`.
5. Explain the limits. This uses simulated telemetry, real local SQLite files and offline AWS configuration. It does not demonstrate a production on-call rotation.

## Make the project your own

Work on a copy and rerun the tests after each change.

- **Add a role.** Introduce a read-only auditor. Check that the auditor can view an in-team record, cannot approve a request and cannot view another team. Keep existing role assignments stable by separating seed roles from the expanded permission map.
- **Experiment with noise.** Change the warning policy to require three abnormal observations. Predict the new opening times for INC-001 to INC-003, then update the tests. Investigate why INC-004 still opens at minute 92.
- **Check stale permissions.** In a separate test, build a reference state containing all 25 revocations. Replay only 24 on the standby. Show that the final subject could still read a record and that validation refuses to accept the standby.
- **Extend monitoring.** Add a metric for replication lag, a matching alarm definition and a test for the threshold. Document which changes were tested locally and which were validated against a cloud service.

After working through a change, record the behavior you observed, your reasoning and a test result. Describe your own contribution and any AI assistance accurately in interviews.
