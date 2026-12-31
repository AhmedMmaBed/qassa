#!/bin/sh
# Runs a built web image (built with BLOG_DRAFTS=1) next to a stub backend and checks its routes. Usage: run_routes.sh <image>
set -eu
here=$(cd "$(dirname "$0")" && pwd); n=qassa-routes-$$
trap 'docker rm -f $n-web $n-api >/dev/null 2>&1 || true; docker network rm $n >/dev/null 2>&1 || true' EXIT
docker network create $n >/dev/null
docker run -d --name $n-api --network $n --network-alias backend -v "$here/stub_backend.py:/stub.py:ro" python:3.13-alpine python /stub.py >/dev/null
docker run -d --name $n-web --network $n -p 127.0.0.1:8099:80 -e PLATFORM_HOST="platform.test www.platform.test" -e NGINX_ENVSUBST_FILTER="PLATFORM_HOST|SHOP_DOMAIN" "$1" >/dev/null
python3 "$here/test_routes.py" 127.0.0.1 8099 || { docker logs $n-web; exit 1; }
