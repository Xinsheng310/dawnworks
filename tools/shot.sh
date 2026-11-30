#!/bin/bash
# 截圖：tools/shot.sh <名稱> → build/shots/<名稱>/*.png（固定畫面，要開視窗）。
cd "$(dirname "$0")/.."
G="${GODOT:-/d/Godot/Godot_v4.6.2-stable_win64_console.exe}"
NAME=${1:-latest}
mkdir -p "build/shots/$NAME"
"$G" --path godot --resolution 1280x720 -- --shot "$(pwd -W)/build/shots/$NAME" --seed 7 > build/shot.log 2>&1
grep -E '^\[shot\]|SCRIPT ERROR|ERROR|WARNING' build/shot.log
