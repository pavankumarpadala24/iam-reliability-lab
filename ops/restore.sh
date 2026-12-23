#!/bin/sh
# Run inside the disposable Compose database with "docker compose exec -T db sh".
set -eu
umask 077
work="$(mktemp -d)"
standby="restore_$(basename "$work" | tr -cd '[:alnum:]' | tr '[:upper:]' '[:lower:]')"
created=0
cleanup() {
    if [ "$created" = 1 ]; then
        dropdb -U lab "$standby"
    fi
    rm -f "$work/cases.dump" "$work/lab.rows" "$work/$standby.rows"
    rmdir "$work"
}
trap cleanup EXIT
createdb -U lab "$standby"
created=1
pg_dump -U lab --format=custom --no-owner -t public.lab_cases -t public.lab_audit \
    --file="$work/cases.dump" lab
pg_restore -U lab --no-owner --exit-on-error --single-transaction -d "$standby" "$work/cases.dump"
for db in lab "$standby"; do
    psql -U lab -d "$db" -X -q -v ON_ERROR_STOP=1 > "$work/$db.rows" <<'SQL'
COPY (SELECT * FROM lab_cases ORDER BY id) TO STDOUT WITH CSV HEADER;
COPY (SELECT * FROM lab_audit ORDER BY case_id,revision) TO STDOUT WITH CSV HEADER;
SQL
done
cmp "$work/lab.rows" "$work/$standby.rows"
psql -U lab -d "$standby" -X -qAt -v ON_ERROR_STOP=1 <<'SQL'
SELECT 'Record comparison passed. Cases ' || count(*) FROM lab_cases;
SELECT 'Audit events ' || count(*) FROM lab_audit;
SQL
