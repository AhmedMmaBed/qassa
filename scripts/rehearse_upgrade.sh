#!/usr/bin/env bash
# Try the upgrade on a throw-away copy of the live database, on the server itself. The live database is only read (pg_dump).
#   bash rehearse_upgrade.sh <live db container> <live backend container> [branch, tag or image:NAME]
# The copy sits on a network with no way out, so nothing can be sent to anyone, and it is deleted at the end, whatever happens.
# Prints counts and differences only; the full log stays in the folder it names (readable by you alone).
set -euo pipefail
umask 077
DB=${1:?live db container}; OLD=${2:?live backend container}; NEW=${3:-feature/multi-industry-retail}
REPO=https://github.com/AhmedMmaBed/qassa.git
ID=qassa-rehearsal-$$; LOG=$(mktemp -d); T0=$SECONDS
die() { echo "FAILED: $1. Log: $LOG" >&2; exit 1; }
trap 'docker rm -fv $ID-db >/dev/null 2>&1; docker network rm $ID >/dev/null 2>&1; [ -n "${BUILT:-}" ] && docker rmi $BUILT >/dev/null 2>&1; true' EXIT
docker inspect "$DB" "$OLD" >/dev/null || die "container not found"
U=$(docker exec "$DB" printenv POSTGRES_USER); N=$(docker exec "$DB" printenv POSTGRES_DB)
IMG=$(docker inspect -f '{{.Image}}' "$DB"); OLDIMG=$(docker inspect -f '{{.Image}}' "$OLD")

size=$(docker exec "$DB" psql -U "$U" -d "$N" -Atc "select pg_database_size(current_database())/1048576")
free=$(df -Pm /var/lib/docker 2>/dev/null | awk 'NR==2{print $4}')
echo "live database: ${size} MB; free disk: ${free:-?} MB"
[ -z "$free" ] || [ "$free" -gt $((size * 3 + 3000)) ] || die "not enough free disk for a copy"

case $NEW in image:*) NEWIMG=${NEW#image:};; *) echo "building $NEW ..."
  BUILT=$ID-new; NEWIMG=$BUILT; docker build -q -f deploy/backend.Dockerfile -t $BUILT "$REPO#$NEW" >"$LOG/build.txt" 2>&1 || die "build";; esac

docker network create --internal $ID >/dev/null
PW=$(head -c 24 /dev/urandom | base64 | tr -d '/+='); KEY=$(head -c 48 /dev/urandom | base64 | tr -d '/+=\n')
docker run -d --name $ID-db --network $ID --network-alias db --memory 1g -e POSTGRES_USER="$U" -e POSTGRES_DB="$N" -e POSTGRES_PASSWORD="$PW" "$IMG" >/dev/null
for _ in $(seq 60); do docker exec $ID-db pg_isready -q -h 127.0.0.1 -U "$U" -d "$N" && break; sleep 1; done
echo "copying ..."
docker exec "$DB" pg_dump -U "$U" -d "$N" -Fc >"$LOG/copy.dump" || die "dump"
docker exec -i $ID-db pg_restore -U "$U" -d "$N" --no-owner --exit-on-error <"$LOG/copy.dump" 2>"$LOG/restore.txt" || { rm -f "$LOG/copy.dump"; die "restore"; }
rm -f "$LOG/copy.dump"

run() { docker run --rm --network $ID --memory 1g -e QASSA_ENV=development -e DJANGO_SECRET_KEY="$KEY" -e POSTGRES_HOST=db -e POSTGRES_DB="$N" -e POSTGRES_USER="$U" \
  -e POSTGRES_PASSWORD="$PW" -e REDIS_URL=redis://none:6379/1 --entrypoint python "$1" manage.py "${@:2}"; }
sql() { docker exec -i $ID-db psql -U "$U" -d "$N" -At -v ON_ERROR_STOP=1; }
# rows of every table, and the totals nobody may change
facts() { sql <<'Q'
select format('select %L || '' rows='' || count(*) from %I;', tablename, tablename) from pg_tables
 where schemaname='public' and tablename not in ('django_migrations','django_content_type','auth_permission') order by 1 \gexec
select 'journal '||coalesce(sum(debit),0)||' '||coalesce(sum(credit),0) from accounting_journalline;
select 'invoices '||coalesce(sum(total),0) from pos_invoice;
select 'payments '||direction||' '||sum(amount) from pos_payment group by direction order by 1;
select 'triggers '||tgname||' '||tgrelid::regclass from pg_trigger where not tgisinternal order by 1;
Q
}
facts >"$LOG/before.txt"; run "$OLDIMG" check_books >"$LOG/books_before.txt" 2>&1 || true
echo "upgrading the copy ..."; t=$SECONDS
run "$NEWIMG" migrate --noinput >"$LOG/migrate.txt" 2>&1 || { tail -5 "$LOG/migrate.txt"; die "migrate"; }
echo "upgrade took $((SECONDS - t)) s"
facts >"$LOG/after.txt"; run "$NEWIMG" check_books >"$LOG/books_after.txt" 2>&1 || true

BAD=0
gone=$(comm -23 <(sort "$LOG/before.txt") <(sort "$LOG/after.txt"))
[ -z "$gone" ] && echo "data: every old table has the same rows and totals, every old trigger is still there" || { BAD=1; echo "data that changed (before | after):"; cut -d' ' -f1 <<<"$gone" | sort -u | while read -r k; do echo "  $(grep -m1 "^$k " "$LOG/before.txt") | $(grep -m1 "^$k " "$LOG/after.txt" || echo gone)"; done; }
diff -q "$LOG/books_before.txt" "$LOG/books_after.txt" >/dev/null && echo "books check: same result before and after ($(grep -c agrees "$LOG/books_after.txt" || true) agree)" || { BAD=1; echo "books check differs:"; diff "$LOG/books_before.txt" "$LOG/books_after.txt" | head -20; }
grep -q " differences" "$LOG/books_after.txt" && echo "note: the live books already have differences; see $LOG/books_before.txt"
echo "done in $((SECONDS - T0)) s; the copy is deleted; log: $LOG"
exit $BAD
