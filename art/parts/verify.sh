#!/usr/bin/env bash
# 在暫存專案 build/parts_verify/ 裡用 Godot 4.6.2 匯入 15 個零件 glb，列出節點與動畫名稱。
# 不會碰 godot/ 正式專案（只從那裡複製 glb 出來）。用法（Git Bash，專案根目錄）：
#   art/parts/verify.sh
set -u
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
GODOT="/d/Godot/Godot_v4.6.2-stable_win64_console.exe"
PROJ="$ROOT/build/parts_verify"

rm -rf "$PROJ"
mkdir -p "$PROJ/parts"
cp "$ROOT/art/parts/verify_godot/project.godot" "$PROJ/project.godot"
cp "$ROOT/art/parts/verify_godot/check_parts.gd" "$PROJ/check_parts.gd"
cp "$ROOT"/godot/assets/parts/*.glb "$PROJ/parts/"

echo "### import"
"$GODOT" --headless --path "$PROJ" --import > "$PROJ/import.log" 2>&1
echo "import exit code: $?"
grep -ciE "error|failed" "$PROJ/import.log" | sed 's/^/import.log lines with error\/failed: /'
grep -iE "error|failed" "$PROJ/import.log" | head -20

echo "### check"
"$GODOT" --headless --path "$PROJ" --script res://check_parts.gd > "$PROJ/check.log" 2>&1
code=$?
cat "$PROJ/check.log"
echo "check exit code: $code"
