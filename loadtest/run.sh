#!/usr/bin/env bash
# One measured run: start from the seeded data, watch, let the bots work, then prove the books. loadtest/run.sh NAME SCENARIO [options]
set -euo pipefail
cd "$(dirname "$0")"
export LT_DIR=${LT_DIR:-/tmp/lt/run}
NAME=$1; SCENARIO=$2; shift 2
OUT=$LT_DIR/runs/$NAME; [ ! -e "$OUT" ] || { echo "$OUT exists"; exit 1; }
BOT_CPUS=${BOT_CPUS:-3}; PY=${LT_VENV:-/tmp/lt/venv}/bin/python
mkdir -p "$OUT"
[ "${FRESH:-1}" = 0 ] || ./stack.sh restore
{ echo "date=$(date -u +%FT%TZ)"; echo "commit=$(git rev-parse HEAD)"; echo "server_cpus=${SERVER_CPUS:-0-2} bot_cpus=$BOT_CPUS workers=${WORKERS:-3} app=${APP_DIR:-this checkout} pg_extra=${PG_EXTRA:-}"; echo "args=$SCENARIO $*"; lscpu | grep -E 'Model name|^CPU\(s\)'; free -m | sed -n 2p; } > "$OUT/about.txt"
: > "$LT_DIR/log/gunicorn.log"; : > "$LT_DIR/log/worker.log"; : > "$LT_DIR/log/pg.log"
in_ns() { ip netns exec "${LT_NS:-lt}" taskset -c "$BOT_CPUS" env -u HTTP_PROXY -u HTTPS_PROXY -u http_proxy -u https_proxy "$@"; }
in_ns "$PY" monitor.py "$OUT" > "$OUT/monitor.err" 2>&1 & MON=$!
in_ns "$PY" run.py "$SCENARIO" --out "$OUT" "$@" 2>&1 | tee "$OUT/run.log"
touch "$OUT/stop"; wait $MON || true
[ "$SCENARIO" = prepare ] && exit 0
./stack.sh sql -c "select json_agg(x) from (select calls, round(total_exec_time) total_ms, round(mean_exec_time::numeric,2) mean_ms, round(max_exec_time) max_ms, rows, left(regexp_replace(query,'\s+',' ','g'),300) query from pg_stat_statements where dbid=(select oid from pg_database where datname=current_database()) order by total_exec_time desc limit 40) x" > "$OUT/slow_queries.json"
grep -cE "still waiting for|deadlock detected" "$LT_DIR/log/pg.log" > "$OUT/lock_waits_logged.txt" || true
cp "$LT_DIR/log/pg.log" "$OUT/pg.log"; grep -vE '" (200|201|204) ' "$LT_DIR/log/gunicorn.log" | tail -n 2000 > "$OUT/gunicorn-other.log" || true
grep -E "WARN|ERROR|Traceback|raised|retry" "$LT_DIR/log/worker.log" | sort | uniq -c | sort -rn | head -50 > "$OUT/worker-problems.log" || true
sleep "${SETTLE:-15}"
./stack.sh app python ../loadtest/check.py "$OUT" > "$OUT/check.log" 2>&1 && echo "books: right" || echo "books: PROBLEMS, see $OUT/check.json"
