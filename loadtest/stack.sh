#!/usr/bin/env bash
# A full isolated copy of KUW1 on this machine: PostgreSQL, Redis, gunicorn, Celery worker and nginx with production's settings,
# all inside a network namespace that has only loopback. Nothing started here can reach the internet, and nothing outside can
# reach it. It never talks to a running site. Usage: loadtest/stack.sh up|down|status|env|restart|restart-app|clean|restore|save|wipe
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
APP_DIR=${APP_DIR:-$ROOT}      # another checkout of the application, to measure a change before proposing it
export LT_DIR=${LT_DIR:-/tmp/lt/run}
VENV=${LT_VENV:-/tmp/lt/venv}
PGBIN=${PGBIN:-/usr/lib/postgresql/16/bin}
NS=${LT_NS:-lt}
SERVER_CPUS=${SERVER_CPUS:-0-2}       # the server's cores; the load generator gets the others
WORKERS=${WORKERS:-3}                 # production: 3
DB=${LT_DB:-loadtest}
TEMPLATE=${DB}_seeded
BLANK=${DB}_blank
mkdir -p "$LT_DIR"/{log,pid,media,nginx,static}; chmod 755 "$LT_DIR"
[ -f "$LT_DIR/secrets" ] || (umask 077; printf 'LT_SECRET=%s\nLT_PG=%s\nLT_PASSWORD=%s\nLT_PIN=%s\n' "$(openssl rand -hex 32)" "$(openssl rand -hex 16)" "$(openssl rand -hex 12)" "$(shuf -i 100000-999999 -n1)" > "$LT_DIR/secrets")
. "$LT_DIR/secrets"

app_env() {
  cat <<E
LOADTEST_ISOLATED=yes
LOADTEST_PASSWORD=$LT_PASSWORD
LOADTEST_PIN=$LT_PIN
LT_DIR=$LT_DIR
QASSA_ENV=staging
QASSA_VERSION=loadtest
DJANGO_SECRET_KEY=$LT_SECRET
DJANGO_ALLOWED_HOSTS=app.loadtest.invalid,localhost
DJANGO_CSRF_TRUSTED_ORIGINS=https://app.loadtest.invalid,https://*.loadtest.invalid
DJANGO_BEHIND_TLS_PROXY=1
TRUSTED_PROXY_COUNT=2
POSTGRES_HOST=127.0.0.1
POSTGRES_PORT=5432
POSTGRES_DB=$DB
POSTGRES_USER=qassa
POSTGRES_PASSWORD=$LT_PG
REDIS_URL=redis://127.0.0.1:6379/1
QASSA_TENANT_BASE_DOMAIN=loadtest.invalid
QASSA_PUBLIC_ADMIN_URL=https://app.loadtest.invalid
QASSA_MEDIA_ROOT=$LT_DIR/media
QASSA_WHATSAPP_ADAPTER=disabled
QASSA_OTP_ECHO=0
KLICKPAY_STAGING_URL=http://127.0.0.1:9/off
PYTHONDONTWRITEBYTECODE=1
PYTHONUNBUFFERED=1
E
}
inns() { ip netns exec "$NS" "$@"; }
pin()  { inns taskset -c "$SERVER_CPUS" "$@"; }
app()  { (cd "$ROOT/backend" && pin env -i PATH="$VENV/bin:/usr/bin:/bin" HOME=/root LANG=C.UTF-8 $(app_env) "$@"); }
psq()  { inns env PGPASSWORD="$LT_PG" psql -h 127.0.0.1 -U qassa -v ON_ERROR_STOP=1 -qAt "$@"; }
alive() { [ -f "$LT_DIR/pid/$1" ] && kill -0 "$(cat "$LT_DIR/pid/$1")" 2>/dev/null; }
stop()  { if alive "$1"; then kill "${2:--TERM}" "$(cat "$LT_DIR/pid/$1")" || true; for _ in $(seq 100); do alive "$1" || break; sleep .2; done; fi; rm -f "$LT_DIR/pid/$1"; }
# every step is an exec, so that the number kept is the program's own and `stop` stops the program itself, not a shell around it
bg()    { local n=$1; shift; (cd "$APP_DIR/backend" && exec ip netns exec "$NS" taskset -c "$SERVER_CPUS" "$@") >> "$LT_DIR/log/$n.log" 2>&1 & echo $! > "$LT_DIR/pid/$n"; disown; }
bgapp() { local n=$1; shift; bg "$n" env -i PATH="$VENV/bin:/usr/bin:/bin" HOME=/root LANG=C.UTF-8 $(app_env) "$@"; }

namespace() {
  ip netns list | grep -qw "$NS" || ip netns add "$NS"
  inns ip link set lo up
  local others; others=$(inns ip -o link | grep -cv ': lo' || true)
  [ "$others" = 0 ] || { echo "namespace $NS has more than loopback: refusing"; exit 1; }
}
db_up() {
  [ -d "$LT_DIR/pg" ] || { install -d -o postgres -m 700 "$LT_DIR/pg"
    install -o postgres -m 600 <(echo "$LT_PG") "$LT_DIR/pg.pw"
    su postgres -s /bin/sh -c "$PGBIN/initdb -D '$LT_DIR/pg' -E UTF8 --locale=C.UTF-8 -U qassa --pwfile='$LT_DIR/pg.pw' --auth=scram-sha-256 >/dev/null"; rm -f "$LT_DIR/pg.pw"; }
  chown postgres "$LT_DIR/log"; chmod 755 /tmp/lt 2>/dev/null || true
  # PostgreSQL's own defaults, as the official image; only observation is added
  inns taskset -c "$SERVER_CPUS" su postgres -s /bin/sh -c "$PGBIN/pg_ctl -D '$LT_DIR/pg' -w -l '$LT_DIR/log/pg.log' -o \"-c listen_addresses=127.0.0.1 -c unix_socket_directories='' -c shared_preload_libraries=pg_stat_statements -c log_lock_waits=on -c log_min_duration_statement=1000 -c log_line_prefix='%m [%p] ' ${PG_EXTRA:-}\" start" >/dev/null
  psq -d postgres -c "select 1 from pg_database where datname='$DB'" | grep -q 1 || psq -d postgres -c "create database $DB"
}
app_up() {
  bgapp gunicorn gunicorn qassa.wsgi:application --bind 127.0.0.1:8000 --workers "$WORKERS" --timeout 60 --graceful-timeout 30 --max-requests 1000 --max-requests-jitter 100 --access-logfile -
  bgapp worker celery -A qassa worker -B -l info --schedule="$LT_DIR/celerybeat-schedule"
  for _ in $(seq 100); do inns curl -sf -o /dev/null -H 'Host: app.loadtest.invalid' -H 'X-Forwarded-Proto: https' http://127.0.0.1/api/v1/version && return; sleep .3; done
  echo "the app did not answer"; tail -5 "$LT_DIR/log/gunicorn.log"; exit 1
}
app_down() { stop worker; stop gunicorn; }
nginx_conf() {
  local n="$LT_DIR/nginx"; mkdir -p "$n/cache"
  sed 's#http://backend:8000#http://127.0.0.1:8000#' "$APP_DIR/deploy/proxy.inc" > "$n/proxy.inc"
  { echo "user www-data; worker_processes auto; pid $n/nginx.pid; error_log $LT_DIR/log/nginx-error.log warn; daemon off;"
    echo "events { worker_connections 4096; } http { include /etc/nginx/mime.types; access_log off; keepalive_timeout 65;"
    sed -e 's#${PLATFORM_HOST}#app.loadtest.invalid#' -e "s#/etc/nginx/proxy.inc#$n/proxy.inc#" -e "s#/var/cache/nginx/site#$n/cache#" -e "s#/usr/share/nginx/html#$LT_DIR/static#g" "$APP_DIR/deploy/nginx.conf.template"
    echo "}"; } > "$n/nginx.conf"
}
up() {
  namespace; db_up
  alive redis || bg redis redis-server --bind 127.0.0.1 --port 6379 --save "3600 1 300 100 60 10000" --dir "$LT_DIR"
  nginx_conf; alive nginx || bg nginx nginx -c "$LT_DIR/nginx/nginx.conf"
  app python manage.py migrate --noinput -v0
  app_up
}
down() { app_down; stop nginx; stop redis; [ -f "$LT_DIR/pg/postmaster.pid" ] && inns su postgres -s /bin/sh -c "$PGBIN/pg_ctl -D '$LT_DIR/pg' -m fast -w stop" >/dev/null || true; }
kick() { psq -d postgres -c "select count(pg_terminate_backend(pid)) from pg_stat_activity where datname in ('$DB','$TEMPLATE','$BLANK') and pid<>pg_backend_pid()" >/dev/null; }

case "${1:-}" in
  up) up ;;
  down) down ;;
  env) app_env ;;
  app) shift; app "$@" ;;
  in) shift; inns "$@" ;;
  sql) shift; psq -d "$DB" "$@" ;;
  restart-app) app_down; app_up ;;
  # empty tables again, then: stack.sh seed
  blank) app_down; kick
    if [ "$(psq -d postgres -c "select count(*) from pg_database where datname='$BLANK'")" = 0 ]; then
      [ "$(psq -d "$DB" -c 'select count(*) from tenancy_tenant')" = 0 ] || { echo "no empty copy was kept"; exit 1; }
      psq -d postgres -c "create database $BLANK template $DB"
    else psq -d postgres -c "drop database if exists $DB" -c "create database $DB template $BLANK"; fi ;;
  seed) shift; SERVER_CPUS=$(seq -s, 0 $(($(nproc)-1))) app env PGOPTIONS="-c synchronous_commit=off" python ../loadtest/seed.py "$@" ;;
  # the seeded company data, kept so that every run starts from exactly the same place
  save) app_down; kick      # the month of history is over: its messages were sent long ago, they must not fall due in the middle of a run
    psq -d "$DB" -c "update core_outboxevent set status='done', processed_at=now() where status='pending'"; psq -d postgres -c "drop database if exists $TEMPLATE" -c "create database $TEMPLATE template $DB"; app_up ;;
  restore) app_down; kick; psq -d postgres -c "drop database if exists $DB" -c "create database $DB template $TEMPLATE"
    psq -d "$DB" -c "create extension if not exists pg_stat_statements" -c "select pg_stat_statements_reset()" >/dev/null; psq -d "$DB" -c "vacuum analyze"
    inns redis-cli flushall >/dev/null; rm -f "$LT_DIR"/celerybeat-schedule*; app_up ;;
  restart) down; up ;;
  status) for s in redis nginx gunicorn worker; do alive $s && echo "$s up" || echo "$s down"; done; inns "$PGBIN/pg_isready" -h 127.0.0.1 || true ;;
  prove)  # from where the application runs, with its own settings: nobody outside can be reached, by name or by number
    out=0; for u in https://kuw1.com https://test.kuw1.com https://graph.facebook.com https://api.telegram.org https://fcm.googleapis.com https://1.1.1.1 http://8.8.8.8:53; do
      if app curl -s -m 5 -o /dev/null "$u"; then echo "REACHED $u"; out=1; else echo "cannot reach $u"; fi; done
    echo "interfaces: $(inns ip -o link | awk '{print $2}' | paste -sd' ')  routes: $(inns ip route | wc -l)"; app env | grep -E "WHATSAPP|KLICKPAY|SMTP|EMAIL_HOST|FCM|META|COOLIFY|PROXY" | grep -v "^TRUSTED" || true; exit $out ;;
  wipe) down; rm -rf "$LT_DIR" ;;
  *) echo "usage: $0 up|down|status|env|app CMD…|in CMD…|sql …|restart|restart-app|blank|seed|save|restore|prove|wipe"; exit 2 ;;
esac
