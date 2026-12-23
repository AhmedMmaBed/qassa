#!/usr/bin/env bash
# Is this APK/AAB signed with the Qassa release key? Prints the certificate SHA-256 and fails on any other key.
#   scripts/check_android_signature.sh app-release.apk
# An APK signed with another key cannot be installed over the till already on the salons' tablets.
set -euo pipefail
file=$1
starts=${QASSA_CERT_STARTS:-DB:75:25:50}
ends=${QASSA_CERT_ENDS:-AD:B1:88}
case "$file" in
  *.apk) # v2/v3 signatures: keytool cannot read them, apksigner can
    tool=$(command -v apksigner || ls -1 "${ANDROID_HOME:-${ANDROID_SDK_ROOT:-/none}}"/build-tools/*/apksigner 2>/dev/null | sort -V | tail -1)
    [ -n "$tool" ] || { echo "::error::apksigner not found (set ANDROID_HOME)"; exit 2; }
    hex=$("$tool" verify --print-certs "$file" | sed -n 's/^.*certificate SHA-256 digest: //p' | head -1)
    sha=$(echo "$hex" | tr 'a-f' 'A-F' | sed 's/../&:/g; s/:$//') ;;
  *.aab) sha=$(keytool -printcert -jarfile "$file" | sed -n 's/^.*SHA256: *//p' | head -1) ;;
  *) echo "usage: $0 file.apk|file.aab"; exit 2 ;;
esac
echo "certificate SHA-256: ${sha:-none}"
case "$sha" in
  "$starts"*"$ends") echo "signed with the Qassa release key" ;;
  *) echo "::error::NOT the Qassa release key (expected $starts…$ends)"; exit 1 ;;
esac
