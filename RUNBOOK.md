# Incident review and recovery procedure

## Simulated shift

| Ticket | Symptom | First abnormal minute | Opened | Closed | Priority |
|---|---|---:|---:|---:|---|
| INC-001 | Login failure spike | 24 | 25 | 33 | P2 |
| INC-002 | Slow directory lookups | 46 | 47 | 56 | P2 |
| INC-003 | Certificate nearing expiry | 68 | 69 | 75 | P3 |
| INC-004 | Directory unavailable | 92 | 92 | 101 | P1 |

### Login failures

Compare denial reasons by team and application. Check the last policy change against a known-good fixture and a denied fixture. A denied identity must remain denied. Escalate unexpected access immediately. Verify the failure rate is below threshold for two consecutive observations.

### Directory latency

Compare directory lookup time against end-to-end latency. Check pending work, connection pool utilization and recent deployments. Isolate the slow component before proposing a rollback. Confirm the next two samples are healthy. The model only measures lookup and end-to-end latency. Queue and deployment checks are operator actions for an extended setup.

### Certificate expiry

Identify the service owner, confirm the expiry date and plan a replacement. Verify the new certificate in a test client before retiring the old one. The lab simulates remaining days and never handles actual certificates.

### Directory outage

At minute 92 the readiness signal fails, all 100 simulated logins fail and login P95 reaches 2,000 ms. The monitor opens one P1 and attaches the other two signals as evidence. Readiness returns at minute 100. The next healthy minute closes the ticket.

1. Record impact and freeze changes before restoring a standby. The demo closes the primary database and moves it offline.
2. Restore the SQLite backup to a separate file. Replay the ordered journal of revocations taken after the snapshot.
3. Stop if the journal has a gap, a conflicting sequence ID or an unknown subject. The replay transaction rolls back on failure.
4. Check database integrity and compare every row with the recorded reference. The reference is a test oracle. It is never used as a source for restoration.
5. Require all revoked identities to fail an access check and an active control identity to pass. Investigate any discrepancy before routing traffic.
6. Keep the original database isolated. The exercise ends after verification and performs no traffic switch.

## What the drill proves

A backup can be internally consistent and still grant access that was revoked after the snapshot. Replaying the journal prevents this error in the test case. The state comparison also detects a missing final entry that sequence continuity alone would miss.

The sample measures wall-clock time from opening the standby restore through the final access check. It excludes detection, coordination, machine provisioning, network routing and customer validation. The synthetic incident lasts minutes on a separate clock. Neither duration establishes a production recovery time objective.

The journal and snapshot share one machine. A disk failure could lose both. A real rollout would need independently durable storage, a trusted journal high-water mark, service authentication, independent recovery checks, alert delivery and controlled failover. Losing the journal could re-enable revoked access. Keep the standby isolated if its state cannot be confirmed.
