#!/bin/bash
# Installs the dragon table on this PC and starts it at every login. Safe to run again, e.g. after a git pull.
# Needs Linux Mint / Ubuntu with automatic login. Undo with ./uninstall.sh
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
ROOT=$PWD
VENV=$HOME/.venvs/dragon
CONF=$HOME/.config/dragon-table
UNITS=$HOME/.config/systemd/user
VOICE=fr_FR-tom-medium
VOICES=$HOME/.local/share/dragonvoice/voices
[ "$(id -u)" != 0 ] || { echo "Run this as the normal user, not with sudo."; exit 1; }
step() { printf '\n== %s\n' "$*"; }

step "System packages (asks for your password)"
packages=(git curl sox alsa-utils mosquitto mosquitto-clients python3-venv python3-pygame python3-numpy chromium)
if ! dpkg -s "${packages[@]}" >/dev/null 2>&1; then
    sudo apt-get update -q
    sudo DEBIAN_FRONTEND=noninteractive apt-get install -yq "${packages[@]}"
fi
id -nG | grep -qw dialout || { sudo usermod -aG dialout "$USER"; echo "Added $USER to dialout (USB serial): reboot once."; }

step "Python programs"
[ -x "$VENV/bin/python" ] || python3 -m venv --system-site-packages "$VENV"   # pygame comes from the system
"$VENV/bin/pip" install -q --disable-pip-version-check -e "$ROOT/dragonvoice" -e "$ROOT/stage[voice,test]"
mkdir -p "$VOICES" "$CONF" "$UNITS"
[ -s "$VOICES/$VOICE.onnx" ] || (cd "$VOICES" && "$VENV/bin/python" -m piper.download_voices "$VOICE")

step "Configuration (existing files are kept)"
if [ ! -e dragonvoice/dragon.toml ]; then
    cp dragonvoice/dragon.example.toml dragonvoice/dragon.toml
    echo "created dragonvoice/dragon.toml"
fi
if [ ! -e stage/stage.toml ]; then
    password=$(python3 -c 'import secrets; print(secrets.token_hex(8))')
    (umask 077; sed -e "/^\[mqtt\]/,/^\[/ s|^host = \"\".*|host = \"localhost\"\nuser = \"table\"\npassword = \"$password\"|" \
        -e '/^\[dragon\]/,/^\[/ s|^url = "".*|url = "http://127.0.0.1:8765"|' stage/stage.example.toml > stage/stage.toml)
    echo "created stage/stage.toml"
fi
[ -e "$CONF/screens.conf" ] || cp scripts/screens.example.conf "$CONF/screens.conf"
"$VENV/bin/stage" -c stage/stage.toml check

step "MQTT server"
# the login is the one in stage.toml: change it there and run this again
{ read -r user; read -r password; } < <("$VENV/bin/python" - <<'PY'
from dragonstage.config import load
mqtt = load("stage/stage.toml")[0].mqtt
print(mqtt.user, mqtt.password, sep="\n")
PY
)
if [ -z "$user" ] || [ -z "$password" ]; then
    echo "error: set user and password in [mqtt] of stage/stage.toml: the server controls the smoke, so it needs a login"
    exit 1
fi
hashes=$(mktemp)
printf '%s:%s\n' "$user" "$password" > "$hashes"
mosquitto_passwd -U "$hashes"
sudo install -o mosquitto -g mosquitto -m 600 "$hashes" /etc/mosquitto/dragon-table.passwd
rm -f "$hashes"
sudo install -m 644 scripts/mosquitto.conf /etc/mosquitto/conf.d/dragon-table.conf
sudo systemctl enable -q mosquitto
sudo systemctl restart mosquitto

step "Start at login"
for unit in stage dragon screens; do
    sed -e "s|@ROOT@|$ROOT|g" -e "s|@VENV@|$VENV|g" "scripts/table-$unit.service" > "$UNITS/table-$unit.service"
done
systemctl --user daemon-reload
systemctl --user reenable -q table-stage table-dragon table-screens
systemctl --user restart table-stage table-dragon
if systemctl --user -q is-active graphical-session.target; then systemctl --user restart table-screens; fi
if gsettings writable org.cinnamon.desktop.session idle-delay >/dev/null 2>&1; then   # a show must not blank or lock
    gsettings set org.cinnamon.desktop.session idle-delay 0
    gsettings set org.cinnamon.settings-daemon.plugins.power sleep-display-ac 0
fi
grep -rqs "^autologin-user=$USER" /etc/lightdm || echo "WARNING: automatic login is off, so nothing starts until someone logs in."

cat <<MSG

Installed. Scene builder: http://localhost:8800
  status   systemctl --user status 'table-*'
  logs     journalctl --user -u table-stage -u table-dragon -f
  restart  systemctl --user restart table-stage      (after editing stage/stage.toml)
  screens  edit $CONF/screens.conf, then restart table-screens
  dragon   retries every 10 s until its controller is plugged in (port in dragonvoice/dragon.toml)
MSG
