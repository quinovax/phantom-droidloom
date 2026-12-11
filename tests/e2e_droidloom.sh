#!/usr/bin/env bash
# End-to-end check against a live droidloom cell.
#
# The verdict is a state change inside Android: the Settings home page has a
# search field; tapping it opens the search activity. The container exposes no
# /dev/input and droidloom renders through GPU forwarding, so neither
# getevent nor the show-touches overlay can be used as a signal.
set -euo pipefail

ROOT=$(cd $(dirname ${BASH_SOURCE[0]})/.. && pwd)
BIN=${ROOT}/target/debug/phantom-droidloom-cli
SERIAL=${DSERIAL:-10.177.0.2:5555}
PORT=${DPORT:-27183}

if [ ! -x ${BIN} ]; then
  echo 'build the workspace first: cargo build --workspace' >&2
  exit 1
fi

echo '== doctor =='
${BIN} doctor --json

adb -s ${SERIAL} forward tcp:${PORT} tcp:${PORT} >/dev/null

echo '== prepare the target =='
adb -s ${SERIAL} shell am start -n com.android.settings/.Settings >/dev/null
sleep 4
# Make sure we are on the home page and not already inside the search.
adb -s ${SERIAL} shell input keyevent KEYCODE_BACK >/dev/null
sleep 2
adb -s ${SERIAL} shell am start -n com.android.settings/.Settings >/dev/null
sleep 4

python3 - ${PORT} ${SERIAL} <<'PYEOF'
import socket
import struct
import subprocess
import sys
import time

port = int(sys.argv[1])
serial = sys.argv[2]


def focus():
    out = subprocess.run(
        ['adb', '-s', serial, 'shell', 'dumpsys window | grep -i mCurrentFocus'],
        capture_output=True, text=True, timeout=90).stdout
    return out.strip()


before = focus()
print('focus before:', before[:130])

if 'SearchActivity' in before:
    print('FAIL: the search page is already open, the test cannot tell')
    sys.exit(1)

target = (240, 60)
s = socket.create_connection(('127.0.0.1', port), timeout=5)
s.sendall(bytes([0x00]) + struct.pack('<Bii', 0, target[0], target[1]))
time.sleep(0.35)
s.sendall(bytes([0x02]) + struct.pack('<Bii', 0, target[0], target[1]))
time.sleep(2.5)
s.close()

after = focus()
print('focus after: ', after[:130])

if 'SearchActivity' not in after:
    print('FAIL: the injected tap did not open the search page')
    sys.exit(1)
print('OK: the injected tap reached Android and changed the UI')
PYEOF
