#!/bin/bash
# 匯出網頁版：tools/export_web.sh → build/web/index.html（單執行緒，不需要特別的伺服器標頭，可以直接放上 itch.io）。
# 另外壓一份 build/dawnworks-web.zip 給 itch.io 上傳用。
cd "$(dirname "$0")/.."
G="${GODOT:-/d/Godot/Godot_v4.6.2-stable_win64_console.exe}"
rm -rf build/web
mkdir -p build/web
"$G" --headless --path godot --import > /dev/null 2>&1
"$G" --headless --path godot --export-release "Web" "$(pwd -W)/build/web/index.html" > build/export_web.log 2>&1
grep -E 'ERROR|SCRIPT ERROR|Parse Error' build/export_web.log | grep -v "BUG: Unref"
if [ ! -f build/web/index.html ]; then
  echo "匯出失敗，看 build/export_web.log"
  exit 1
fi
rm -f build/dawnworks-web.zip
( cd build/web && powershell.exe -NoProfile -Command "Compress-Archive -Path * -DestinationPath ../dawnworks-web.zip -Force" )
ls -la build/web build/dawnworks-web.zip | awk '{print $5, $9}'
