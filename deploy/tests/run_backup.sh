#!/usr/bin/env bash
# The backup against a made-up database and an imitation of the storage: it must succeed when all is well and shout when it is not.
#   deploy/tests/run_backup.sh <backup image>
set -euo pipefail
IMG=${1:?image}; ID=qbt$$; T=$(mktemp -d); PG=$(sed -n 's/^FROM //p' "$(dirname "$0")/../backup/Dockerfile")
trap 'docker rm -fv $ID-db $ID-s3 $ID-b >/dev/null 2>&1; docker rm -fv $ID-k >/dev/null 2>&1; docker volume rm $ID-m $ID-w $ID-t >/dev/null 2>&1; docker network rm $ID >/dev/null 2>&1; rm -rf "$T"' EXIT
docker network create $ID >/dev/null
docker run -d --name $ID-db --network $ID -e POSTGRES_USER=qassa -e POSTGRES_PASSWORD=pw -e POSTGRES_DB=qassa ${PG_IMAGE:-$PG} >/dev/null
docker run -d --name $ID-s3 --network $ID -v "$(cd "$(dirname "$0")" && pwd)/r2_stand_in.py:/r2.py:ro" $IMG python3 /r2.py >/dev/null
q() { docker exec -i $ID-db psql -h 127.0.0.1 -U qassa -XAtq -v ON_ERROR_STOP=1 "$@"; }
for _ in $(seq 40); do q -c 'select 1' >/dev/null 2>&1 && break; sleep 1; done
q <<'Q'
create table payments_kycdocument(id serial primary key, file text);
create table pos_invoice(id serial primary key, total numeric(12,3), note text, method varchar(9) default 'cash' check (method in ('cash','knet')));
insert into pos_invoice(total,note) select g/7.0, md5(g::text)||md5((g*3)::text) from generate_series(1,30000) g;
insert into payments_kycdocument(file) values ('kyc/1/a.pdf'),('kyc/1/عقد.pdf');
create role qassa_backup login password 'ro' bypassrls; grant pg_read_all_data to qassa_backup;
Q
docker run --rm -v $ID-m:/m -v $ID-w:/w --user 0 --entrypoint sh $IMG -c 'mkdir -p /m/kyc/1; head -c 300000 /dev/urandom >/m/kyc/1/a.pdf; echo contract >"/m/kyc/1/عقد.pdf"; mkdir -p /m/support/1 /m/kyc/support; echo private >/m/support/1/shot.jpg; echo kept >/m/kyc/support/x.pdf; chown postgres /w'
docker run --rm --entrypoint age-keygen $IMG >"$T/owner.key" 2>/dev/null; PUB=$(grep -o 'age1[a-z0-9]*' "$T/owner.key")
cat >"$T/env" <<V
PGHOST=$ID-db
PGUSER=qassa_backup
PGPASSWORD=ro
PGDATABASE=qassa
BACKUP_AGE_RECIPIENTS=$PUB
BACKUP_S3_ENDPOINT=http://$ID-s3:5000
BACKUP_S3_BUCKET=copies
BACKUP_S3_KEY_ID=k
BACKUP_S3_KEY=s
BACKUP_KEEP_FREE_GB=1
V
b() { docker run --rm -i --network $ID --env-file "$T/env" -v $ID-w:/work -v $ID-t:/trial -v $ID-m:/media:ro --read-only --tmpfs /tmp --cap-drop ALL "${X[@]}" $IMG "$@"; }
X=()
good() { if b "${@:2}" >"$T/out" 2>&1; then echo "ok   $1"; else echo "FAIL $1"; cat "$T/out"; exit 1; fi; sed 's/^/       /' "$T/out"; }
bad() { if b "${@:3}" >"$T/out" 2>&1; then echo "FAIL $1: it did not notice"; cat "$T/out"; exit 1; fi; grep -q "$2" "$T/out" || { echo "FAIL $1: wrong reason"; cat "$T/out"; exit 1; }; echo "ok   $1"; sed 's/^/       /' "$T/out"; }

good "hourly copy" qassa-backup hourly
good "nightly copy with a trial restore" qassa-backup trial
grep -q 'the same' "$T/out"
# while a copy is open: stand in for the check_books container and try to do more than read; then try from the live network
docker run -d --name $ID-k --network none -v $ID-t:/trial $IMG bash -c 'while :; do if [ -f /trial/books.ask ]; then rm /trial/books.ask
  t() { psql -h /trial -d trial -XAtq -v ON_ERROR_STOP=1 "$@" 2>&1; }; bad=0
  [ "$(t -U books -c "select count(*) from pos_invoice")" = 30000 ] || { echo "cannot read"; bad=1; }
  [ "$(t -U books -c "select rolsuper from pg_roles where rolname=current_user")" = f ] || { echo "administrator"; bad=1; }
  t -U books -c "set default_transaction_read_only=off; delete from pos_invoice" && { echo "can write"; bad=1; }
  t -U books -c "copy (select 1) to program \$\$cat\$\$" && { echo "can run programs"; bad=1; }
  for u in trial trial_admin postgres; do t -w -U $u -c "select 1" && { echo "$u without a password"; bad=1; }; done
  ls /trial/run-* /trial/state.json /work/* 2>/dev/null && bad=1
  sleep 4; [ $bad = 0 ] && echo "company 1 / entity 1: agrees" >/trial/books.tmp || echo "refused" >/trial/books.tmp; mv /trial/books.tmp /trial/books.answer; fi; sleep 1; done' >/dev/null
X=(--name $ID-b -e BACKUP_BOOKS=1)
( for _ in $(seq 40); do docker logs $ID-k 2>&1 | grep -q "must be superuser\|permission denied" && break; sleep 0.5; done
  docker run --rm --network $ID --entrypoint bash $IMG -c "for p in 5432 5433; do timeout 2 bash -c '</dev/tcp/$ID-b/'\$p 2>/dev/null && echo open; done; getent hosts $ID-b >/dev/null && echo looked" >"$T/net" 2>&1 ) &
good "trial restore with check_books beside it, which can only read" qassa-backup trial
wait $!; grep -q '1 companies agree' "$T/out"
[ "$(cat "$T/net")" = looked ] && echo "ok   the copy is not reachable from the live network" || { echo "FAIL network: $(cat "$T/net")"; docker logs $ID-k; exit 1; }
X=()
docker rm -fv $ID-k >/dev/null
docker run -d --name $ID-k --network none -v $ID-t:/trial $IMG bash -c 'while :; do [ -f /trial/books.ask ] && { rm /trial/books.ask; mkfifo /trial/books.answer; }; sleep 1; done' >/dev/null
X=(-e BACKUP_BOOKS=1); bad "an answer that is not a file does not hang the backup" "check_books could not run" timeout 60 qassa-backup trial
docker rm -fv $ID-k >/dev/null; X=()
good "copy before a deployment" qassa-backup predeploy
good "stored copies cannot be overwritten or deleted" qassa-backup check-lock
[ "$(grep -c 'refuses to overwrite and to delete' "$T/out")" = 5 ]
rule() { docker exec $ID-s3 python3 -c "import urllib.request as u; u.urlopen(u.Request('http://127.0.0.1:5000/-/$1', method='POST'))"; }
rule unlock/weekly
bad "a folder without a lock rule" "weekly/ IS NOT LOCKED: a stored object was deleted" qassa-backup check-lock
rule unlock/hourly
bad "a lock rule that someone removed is noticed by the next copy" "hourly/ IS NOT LOCKED" qassa-backup hourly
rule lock/weekly; rule lock/hourly
rule forbid-delete
bad "a key that may not delete says nothing about the lock" "unclear whether it is locked (AccessDenied)" qassa-backup check-lock
rule allow-delete
rule lose-answer
good "an upload whose answer got lost is not an alarm" qassa-backup hourly

# the owner's way: fetch, open with the owner's key alone, restore
fetch() { b python3 - "$1" <<'P'
import boto3,os,sys
c=boto3.client("s3",endpoint_url=os.environ["BACKUP_S3_ENDPOINT"],aws_access_key_id="k",aws_secret_access_key="s",region_name="us-east-1")
k=[o["Key"] for o in c.list_objects_v2(Bucket="copies")["Contents"] if o["Key"].endswith(sys.argv[1]) and not o["Key"].startswith(("hourly","predeploy"))][0]
sys.stdout.buffer.write(c.get_object(Bucket="copies",Key=k)["Body"].read())
P
}
fetch db.dump.age >"$T/db.age"; fetch media.tar.age >"$T/media.age"
chmod 755 "$T"; chmod 644 "$T/owner.key" "$T/db.age" "$T/media.age"
docker run --rm -v "$T:/k:ro" --entrypoint age $IMG -d -i /k/owner.key /k/db.age >"$T/db.dump"
q -c 'create database back' ; docker exec -i $ID-db pg_restore -U qassa -d back --no-owner --no-acl --exit-on-error <"$T/db.dump"
[ "$(q -d back -c 'select count(*),sum(total) from pos_invoice')" = "$(q -c 'select count(*),sum(total) from pos_invoice')" ] && echo "ok   restored with the owner's key: same invoices"
docker run --rm -v "$T:/k:ro" --entrypoint age $IMG -d -i /k/owner.key /k/media.age | tar -xO kyc/1/a.pdf | sha256sum >"$T/a"
docker run --rm -v $ID-m:/m --entrypoint cat $IMG /m/kyc/1/a.pdf | sha256sum | cmp - "$T/a" && echo "ok   an uploaded file came back the same"
docker run --rm -v "$T:/k:ro" --entrypoint age $IMG -d -i /k/owner.key /k/media.age | tar -t >"$T/names"
grep -q kyc/support/x.pdf "$T/names" && ! grep -q '^support' "$T/names" && echo "ok   pictures sent to support are not in the copy" || exit 1
! grep -aq 'PGDMP' "$T/db.age" && echo "ok   the stored copy is encrypted"

echo garbage >"$T/other"; docker run --rm --entrypoint age-keygen $IMG >"$T/other" 2>/dev/null
docker run --rm -v "$T:/k:ro" --entrypoint age $IMG -d -i /k/other /k/db.age >/dev/null 2>&1 && { echo "FAIL another key opens it"; exit 1; } || echo "ok   another key does not open it"

docker run --rm -v $ID-m:/m --user 0 --entrypoint mv $IMG /m/kyc/1/a.pdf /m/kyc/1/b.pdf
bad "a file the database names is missing" "1 files the database names" qassa-backup trial
docker run --rm -v $ID-m:/m --user 0 --entrypoint chmod $IMG 700 /m/kyc/1
bad "a folder that cannot be read" PermissionError qassa-backup nightly
docker run --rm -v $ID-m:/m --user 0 --entrypoint sh $IMG -c 'chmod 755 /m/kyc/1; mv /m/kyc/1/b.pdf /m/kyc/1/a.pdf'
X=(-e BACKUP_KEEP_FREE_GB=999999); bad "a disk that is nearly full" "not enough disk" qassa-backup nightly
X=(-e BACKUP_S3_BUCKET=nowhere); bad "storage that refuses" "NoSuchBucket" qassa-backup hourly
X=(-e PGPASSWORD=wrong); bad "a database that refuses" "database:" qassa-backup hourly
X=(-e BACKUP_AGE_RECIPIENTS=AGE-SECRET-KEY-1ABC); bad "a secret key where a public one belongs" "never a secret key" qassa-backup hourly
X=(); q -c "create table one(id serial primary key); insert into one values (5)"
good "a counter already behind in the live database is not an alarm" qassa-backup trial
q -c 'delete from pos_invoice where id>100'
bad "a copy that shrank" "suspiciously small" qassa-backup hourly
[ -z "$(b sh -c 'ls -d /work/run-* /work/trial-* 2>/dev/null')" ] && echo "ok   nothing left on the disk"
echo "all passed"
