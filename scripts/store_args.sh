#!/usr/bin/env bash
# The flutter build arguments of a store build: store_args.sh mobile|pos_tablet|pda [build number]
set -euo pipefail
dir=$1; build=${2:-}
version=$(sed -n 's/^version: *//p' "$(dirname "$0")/../$dir/pubspec.yaml")
build=${build:-${version#*+}}
[[ $build =~ ^[1-9][0-9]*$ ]] || { echo "build number must be a whole number: $build" >&2; exit 1; }
args="--build-name=${version%+*} --build-number=$build"
case $dir in
  mobile) args+=" --dart-define=API_URL=${API_URL:-https://qassa.kuw1.com} --dart-define=QASSA_VERSION=${version%+*} --dart-define=QASSA_CHANNEL=release" ;;
  pos_tablet) args+=" --dart-define=STORE_BUILD=true" ;;
  pda) ;;   # the KUW1 app: no address and no update check are built in
  *) echo "unknown app: $dir" >&2; exit 1 ;;
esac
echo "$args"
