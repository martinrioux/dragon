#!/bin/bash
# Stops the dragon table and removes it from startup. Keeps your settings, scenes, the voice and the system packages.
#   --venv   also delete the Python environment (~/.venvs/dragon)
set -euo pipefail
case "${1:-}" in ""|--venv) ;; *) echo "usage: $0 [--venv]"; exit 1 ;; esac
[ "$(id -u)" != 0 ] || { echo "Run this as the normal user, not with sudo."; exit 1; }

for unit in table-screens table-dragon table-stage; do
    systemctl --user disable -q --now "$unit" 2>/dev/null || true
    rm -f "$HOME/.config/systemd/user/$unit.service"
done
systemctl --user daemon-reload

if [ -e /etc/mosquitto/conf.d/dragon-table.conf ]; then
    sudo rm -f /etc/mosquitto/conf.d/dragon-table.conf /etc/mosquitto/dragon-table.passwd
    sudo systemctl restart mosquitto       # back to its default: this PC only
fi
if gsettings writable org.cinnamon.desktop.session idle-delay >/dev/null 2>&1; then
    gsettings reset org.cinnamon.desktop.session idle-delay
    gsettings reset org.cinnamon.settings-daemon.plugins.power sleep-display-ac
fi
[ "${1:-}" != --venv ] || rm -rf "$HOME/.venvs/dragon"
echo "Uninstalled. Kept: stage/stage.toml, dragonvoice/dragon.toml, ~/.config/dragon-table. ./install.sh puts it back."
