#!/usr/bin/env bash
# Keep the Phantom touch server alive inside the droidloom cell.
#
# droidloom's adbd tears down the whole process group when the shell that
# started a command exits, so a server started through `adb shell` does not
# survive. This watcher keeps one server running and re-establishes the
# adb forward tunnel whenever it drops.

set -u

SERIAL=${DSERIAL:-}
PORT=${DPORT:-27183}
CONTAINER_PORT=${DCONTAINER_PORT:-27183}
JAR=${DJAR:-/data/local/tmp/phantom-server.jar}
LOG=${DLOG:-/data/local/tmp/phantom-server.log}
CLASS=${DCLASS:-com.phantom.server.PhantomServer}

adb_cmd() {
  if [ -n "${SERIAL}" ]; then
    adb -s "${SERIAL}" "$@"
  else
    adb "$@"
  fi
}

start_server() {
  adb_cmd shell "cd /data/local/tmp && setsid sh -c 'nohup env CLASSPATH=${JAR} app_process / ${CLASS} >> ${LOG} 2>&1' < /dev/null > /dev/null 2>&1 &"
  sleep 2
}

# Re-adding a forward replaces the tunnel and drops whatever connection the
# daemon already established, so only add it when it is actually missing.
forward_present() {
  adb_cmd forward --list 2>/dev/null | grep -q "tcp:${PORT}[[:space:]]"
}

ensure_forward() {
  if forward_present; then
    return 0
  fi
  adb_cmd forward "tcp:${PORT}" "tcp:${CONTAINER_PORT}" >/dev/null 2>&1
}

# The container server accepts a single client at a time, so probing the port
# from the host would occupy that slot and lock the daemon out. The check
# therefore asks the container itself whether the port is listening.
container_port_open() {
  adb_cmd shell "netstat -tln 2>/dev/null | grep -c ':${CONTAINER_PORT}'" 2>/dev/null | grep -q '^[1-9]'
}

echo "phantom-droidloom server watcher: serial=${SERIAL:-auto} port=${PORT}"

while true; do
  if ! container_port_open; then
    echo "$(date -Is) port ${PORT} is closed, restarting the container server"
    start_server
    ensure_forward
  else
    ensure_forward
  fi
  sleep 10
done
