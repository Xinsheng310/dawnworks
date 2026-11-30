#!/bin/bash
# 平衡模擬：tools/sim.sh <每個流派幾局>。印出通關率和每回合的分數分布，用來調目標分數。
cd "$(dirname "$0")/.."
G="${GODOT:-/d/Godot/Godot_v4.6.2-stable_win64_console.exe}"
mkdir -p build
timeout 580 "$G" --headless --path godot -- --sim "${1:-200}" > build/sim.log 2>&1
grep -E '^\[sim\]|SCRIPT ERROR|ERROR:|Parse Error|^   at:' build/sim.log | grep -v -E 'resources still in use at exit|at: clear \(core/io/resource|at: cleanup \(core/object'
