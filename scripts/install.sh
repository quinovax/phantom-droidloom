#!/usr/bin/env bash
# Install phantom-droidloom on this host.
#
# Layout:
#   ~/.local/bin/phantom-droidloom           the daemon
#   ~/.local/bin/phantom-droidloom-cli       doctor / quickstart / export / check
#   ~/.local/bin/phantom-droidloom-editor    the overlay editor
#   ~/.local/share/phantom-droidloom/        the android touch server jar
#   ~/.config/phantom-droidloom/config.toml  the configuration
#   ~/.config/systemd/user/phantom-droidloom-server.service  keeps the
#       container touch server alive

set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
BIN_DIR=${BIN_DIR:-${HOME}/.local/bin}
DATA_DIR=${DATA_DIR:-${HOME}/.local/share/phantom-droidloom}
CONFIG_DIR=${CONFIG_DIR:-${HOME}/.config/phantom-droidloom}
UNIT_DIR=${UNIT_DIR:-${HOME}/.config/systemd/user}

mkdir -p ${BIN_DIR} ${DATA_DIR} ${CONFIG_DIR} ${UNIT_DIR}

echo '== binaries =='
install -m755 ${ROOT}/target/release/phantom-droidloom ${BIN_DIR}/
install -m755 ${ROOT}/target/release/phantom-droidloom-cli ${BIN_DIR}/
install -m755 ${ROOT}/scripts/phantom-droidloom-editor ${BIN_DIR}/
install -m644 ${ROOT}/qt/phantom_droidloom_editor.py ${DATA_DIR}/
echo "  ${BIN_DIR}/phantom-droidloom"
echo "  ${BIN_DIR}/phantom-droidloom-cli"
echo "  ${BIN_DIR}/phantom-droidloom-editor"

echo '== android touch server jar =='
JAR_SOURCE=${ROOT}/crates/phantom-droidloom-core/contrib/android-server/build/phantom-server.jar
if [ -f ${JAR_SOURCE} ]; then
  install -m644 ${JAR_SOURCE} ${DATA_DIR}/phantom-server.jar
else
  # Fall back to the jar the upstream release ships.
  UPSTREAM=${HOME}/.local/lib/phantom/phantom-server.jar
  if [ -f ${UPSTREAM} ]; then
    install -m644 ${UPSTREAM} ${DATA_DIR}/phantom-server.jar
  else
    echo "  MISSING: build the jar with crates/phantom-droidloom-core/contrib/android-server/build.sh"
  fi
fi
[ -f ${DATA_DIR}/phantom-server.jar ] && echo "  ${DATA_DIR}/phantom-server.jar"

echo '== configuration =='
if [ ! -f ${CONFIG_DIR}/config.toml ]; then
  cat > ${CONFIG_DIR}/config.toml <<'TOML'
# phantom-droidloom configuration

[container]
# "droidloom", "waydroid", or unset to auto-detect from the host
kind = "droidloom"

[screen]
width = 1920
height = 1080

[droidloom]
# adb serial of the cell; empty means auto-detect from `adb devices`
serial = ""
host_port = 27183
container_port = 27183

[android]
server_jar = "__DATA_DIR__/phantom-server.jar"
server_class = "com.phantom.server.PhantomServer"
auto_launch = true
container_server_jar = "/data/local/tmp/phantom-server.jar"
container_log_path = "/data/local/tmp/phantom-server.log"
TOML
  sed -i "s|__DATA_DIR__|${DATA_DIR}|" ${CONFIG_DIR}/config.toml
  echo "  wrote ${CONFIG_DIR}/config.toml"
else
  echo "  kept ${CONFIG_DIR}/config.toml"
fi

echo '== server watchdog unit =='
cat > ${UNIT_DIR}/phantom-droidloom-server.service <<'UNIT'
[Unit]
Description=Phantom touch server inside the droidloom cell
After=network.target

[Service]
Type=simple
ExecStart=__HOME__/.local/bin/phantom-droidloom-server-watchdog
Restart=always
RestartSec=5

[Install]
WantedBy=default.target
UNIT
sed -i "s|__HOME__|${HOME}|" ${UNIT_DIR}/phantom-droidloom-server.service
install -m755 ${ROOT}/scripts/phantom-server-watchdog.sh ${BIN_DIR}/phantom-droidloom-server-watchdog
echo "  ${UNIT_DIR}/phantom-droidloom-server.service"

echo '== desktop entry =='
mkdir -p ${HOME}/.local/share/applications
cat > ${HOME}/.local/share/applications/phantom-droidloom-editor.desktop <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=Phantom droidloom editor
GenericName=Keymap editor
Comment=Place and bind touch controls on top of a running Android game
Exec=phantom-droidloom-editor
Icon=input-keyboard
Terminal=false
Categories=Utility;Game;
Keywords=droidloom;android;keymap;touch;键位;映射;
StartupNotify=true
DESKTOP
echo "  ${HOME}/.local/share/applications/phantom-droidloom-editor.desktop"

echo
echo 'done. next:'
echo "  systemctl --user enable --now phantom-droidloom-server.service"
echo "  phantom-droidloom-cli doctor"
