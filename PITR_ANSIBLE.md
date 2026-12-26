# Ansible-provisioned PostgreSQL point-in-time recovery

A separate, localhost-only Docker Compose lab (project `iam-pitr-lab`) uses PostgreSQL 16 physical base backups and continuous WAL archiving. There are no cloud resources or host database ports.

## Provision on macOS

With Docker Desktop running:

```bash
brew install ansible
ansible-galaxy collection install -r infra/ansible/requirements.yml
ansible-playbook -i infra/ansible/inventory.yml infra/ansible/site.yml
ansible-playbook -i infra/ansible/inventory.yml infra/ansible/site.yml
python3 scripts/pitr-drill.py
```

The second play should show `changed=0`. The role creates a private password once, converges the isolated Compose project, waits for PostgreSQL, and verifies archive mode. Direct shell alternative: `bash scripts/start-pitr.sh`.

The drill verifies a physical base backup with `pg_verifybackup`, commits 500 additional synthetic events, records a UTC target, then commits a deliberately destructive transaction. It waits for WAL archiving, restores the base backup and replays WAL in a network-isolated instance to the target. Exactly 1,500 events must match the digest, the later marker must be absent and the source must remain unchanged. The disposable restored container is removed; the backup and restored data volumes remain. Evidence: `test-results/pitr/recovery.json` and `postmortem.md`.

This is a single-host exercise: backups and WAL are on separate local volumes, not independently durable off-site storage. It does not implement production retention, backup encryption, promotion, or cross-region recovery. Repeated drills accumulate synthetic backups. To stop without losing evidence:

```bash
docker compose -f compose.pitr.yml -p iam-pitr-lab stop
```

Never run volume deletion against the existing HA or Terraform lab.
