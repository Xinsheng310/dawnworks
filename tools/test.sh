#!/bin/bash
# 自動測試：不開視窗，檢查規則並讓自動玩家跑完整班。有任何 FAIL 或程式錯誤就回傳失敗。
cd "$(dirname "$0")/.."
G="${GODOT:-/d/Godot/Godot_v4.6.2-stable_win64_console.exe}"
"$G" --headless --path godot --import > /dev/null 2>&1
mkdir -p build
timeout 280 "$G" --headless --fixed-fps 60 --path godot -- --autotest --seed 7 > build/test.log 2>&1
CODE=$?
grep -E '^\[test\]|SCRIPT ERROR|ERROR:|Parse Error|^   at:' build/test.log | grep -v -E 'resources still in use at exit|at: clear \(core/io/resource|at: cleanup \(core/object'
if grep -qE 'SCRIPT ERROR|Parse Error' build/test.log; then CODE=1; fi
echo "exit=$CODE"
exit $CODE
