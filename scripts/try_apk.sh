#!/usr/bin/env bash
# Installs an APK on a fresh Android emulator, starts it, and fails if it crashes. Usage: try_apk.sh <apk> <package>
# For GitHub's Ubuntu runners (Android SDK and KVM are there). Pictures and the log go to screens/.
set -euo pipefail
apk=$1 pkg=$2
sdk=${ANDROID_HOME:?} image="system-images;android-30;google_apis;x86_64"
export PATH="$sdk/cmdline-tools/latest/bin:$sdk/platform-tools:$sdk/emulator:$PATH"
export ANDROID_AVD_HOME="${RUNNER_TEMP:-/tmp}/avd"; mkdir -p screens "$ANDROID_AVD_HOME"
sudo chmod 666 /dev/kvm
yes | sdkmanager --licenses >/dev/null || true
sdkmanager "$image" emulator platform-tools >/dev/null
echo no | avdmanager create avd -n try -k "$image" -d pixel --force >/dev/null
emulator -avd try -no-window -no-audio -no-boot-anim -no-snapshot -gpu swiftshader_indirect >screens/emulator.log 2>&1 &
timeout 420 adb wait-for-device
timeout 420 bash -c 'until [ "$(adb shell getprop sys.boot_completed 2>/dev/null | tr -d "\r")" = 1 ]; do sleep 3; done'
adb install "$apk"
adb logcat -c
adb shell am start -W -n "$pkg/.MainActivity"
sleep 20
adb exec-out screencap -p > screens/start.png
adb logcat -d > screens/logcat.txt
adb shell pidof "$pkg" || { echo "::error::The app is not running"; grep -A25 "FATAL EXCEPTION" screens/logcat.txt; exit 1; }
# the engine also logs "EGL Error: Success" on an emulator, which is no error of the app
if grep -E "FATAL EXCEPTION|E flutter.*(Unhandled Exception|Exception caught|Error: )" screens/logcat.txt | grep -v "EGL Error: Success"; then echo "::error::The app reported errors"; exit 1; fi
echo "Started without errors"
