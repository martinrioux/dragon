#!/bin/bash
# Opens the scene builder and the show's screens on their displays, as listed in ~/.config/dragon-table/screens.conf
conf=$HOME/.config/dragon-table/screens.conf
url=http://localhost:8800
export DISPLAY=${DISPLAY:-:0}
until curl -sfo /dev/null "$url/"; do sleep 1; done
sleep 2                                    # let the desktop place its displays

while read -r output page _; do
    case "$output" in ""|\#*) continue ;; esac
    [ "$output" = primary ] && match='$2 == "connected" && $3 == "primary"' || match='$1 == name && $2 == "connected"'
    geometry=$(xrandr | awk -v name="$output" "$match" | grep -oE '[0-9]+x[0-9]+\+[0-9]+\+[0-9]+' | head -1)
    [ -n "$geometry" ] || { echo "$output: not connected, $page not opened"; continue; }
    IFS='x+' read -r width height x y <<< "$geometry"
    if [ "$page" = builder ]; then address=$url/ mode=--start-maximized; else address=$url/screen/$page mode=--kiosk; fi
    echo "$output ($geometry): $page"
    chromium --app="$address" "$mode" --window-position="$x,$y" --window-size="$width,$height" \
        --user-data-dir="$HOME/.cache/table-$page" --no-first-run --no-default-browser-check \
        --password-store=basic --autoplay-policy=no-user-gesture-required >/dev/null 2>&1 &
done < "$conf"
wait
