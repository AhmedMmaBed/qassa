#!/usr/bin/env bash
# The stand-in online shops beside the running copy (stack.sh up). storefront.sh start WORKERS CORES CACHE(0|1) | shoppers PAGES_PER_SECOND FOLDER [SECONDS] | stop
# SHARES=128 also gives them less than the others when the processor is busy, as `cpu_shares:` does.
# CORES limits the shops' processor time with a cgroup, as `cpus:` does for a container; 0 = no limit. They run on the server's cores either way.
set -euo pipefail
cd "$(dirname "$0")"; HERE=$PWD; export LT_DIR=${LT_DIR:-/tmp/lt/run}; VENV=${LT_VENV:-/tmp/lt/venv}; D=$LT_DIR/storefront; CG=/sys/fs/cgroup/cpu/lt-shops
in_ns() { ip netns exec "${LT_NS:-lt}" "$@"; }
halt() { for n in nginx gunicorn; do [ -f "$D/$n.pid" ] && kill "$(cat "$D/$n.pid")" 2>/dev/null || true; done; sleep 1; rm -rf "$D"; }
case "${1:-}" in
  start) halt; mkdir -p "$D/cache"; chmod 755 "$D"
    mkdir -p "$CG"; echo 100000 > "$CG/cpu.cfs_period_us"; [ "$3" = 0 ] && Q=-1 || Q=$(awk "BEGIN{print int($3*100000)}"); echo "$Q" > "$CG/cpu.cfs_quota_us"; echo "${SHARES:-1024}" > "$CG/cpu.shares"
    (cd ../backend && echo $BASHPID > "$CG/tasks" && exec ip netns exec "${LT_NS:-lt}" taskset -c "${SERVER_CPUS:-0-2}" env -i PATH="$VENV/bin:/usr/bin:/bin" LANG=C.UTF-8 PYTHONPATH="$HERE" $(./../loadtest/stack.sh env) \
      gunicorn storefront:application --bind 127.0.0.1:8001 --workers "$2" --timeout 30 --pid "$D/gunicorn.pid") > "$LT_DIR/log/storefront.log" 2>&1 &
    { echo "user www-data; worker_processes 1; pid $D/nginx.pid; error_log $LT_DIR/log/storefront-nginx.log warn; events { worker_connections 4096; }"
      echo "http { access_log off; gzip on; limit_conn_zone \$server_port zone=all:1m; proxy_cache_path $D/cache keys_zone=shops:10m max_size=200m;"
      echo " server { listen 127.0.0.1:8080; ${MOST:+limit_conn all $MOST;} location / { proxy_pass http://127.0.0.1:8001; proxy_set_header Host \$host;"
      [ "$4" = 0 ] || echo "  proxy_cache shops; proxy_cache_key \$host\$uri; proxy_cache_valid 200 60s; proxy_cache_lock on; proxy_cache_use_stale updating error timeout; proxy_cache_background_update on;"
      echo " } } }"; } > "$D/nginx.conf"
    in_ns taskset -c "${SERVER_CPUS:-0-2}" nginx -c "$D/nginx.conf"
    for _ in $(seq 50); do in_ns curl -sf -o /dev/null -H "Host: lt-001.loadtest.invalid" http://127.0.0.1:8080/ && exit 0; sleep .3; done; echo "the shops did not answer"; tail -5 "$LT_DIR/log/storefront.log"; exit 1 ;;
  shoppers) shift; in_ns taskset -c "${BOT_CPUS:-3}" env -u HTTP_PROXY -u HTTPS_PROXY -u http_proxy -u https_proxy "$VENV/bin/python" shoppers.py "$@" ;;
  stop) halt ;;
  *) sed -n 2,4p "$0"; exit 2 ;;
esac
