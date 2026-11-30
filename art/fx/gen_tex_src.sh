#!/usr/bin/env bash
# 用 Codex 的生圖功能產生貼圖原圖，放到 build/tex_src/（Git Bash 執行）。
# 之後再跑 art/fx/make_textures.py 把原圖處理成遊戲用的貼圖。
#
# 用法：art/fx/gen_tex_src.sh [名稱...]      不給名稱就八張全部重生
# 注意：生圖每次結果都不同，重跑會蓋掉 build/tex_src/ 裡的原圖；build/ 不進版控。
# Codex 執行檔路徑會變，先用 PowerShell 查：Get-Process codex | Select-Object -First 1 -ExpandProperty Path
set -u
CODEX="${CODEX:?先把 CODEX 設成 codex 執行檔的路徑}"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
WORK="$ROOT/build/tex_src"
mkdir -p "$WORK"
cd "$WORK" || exit 1

COMMON="Style requirements: a flat, straight-on (orthographic, top-down) photograph of a material surface filling the entire frame edge to edge. Square image. Even, diffuse, shadowless lighting with no highlights, no vignette, no light gradient across the frame. No perspective, no objects, no borders, no frame, no text, no letters, no logos, no numbers. Old, dirty, grimy, scratched, worn, industrial. Desaturated, dark, muted colours, like a low-resolution photo texture from a 1990s PlayStation 1 game. Detail must be uniformly distributed with large, chunky features and no single dominant landmark, so the image can tile seamlessly in all four directions (left edge matches right edge, top edge matches bottom edge)."

subject() {
  case "$1" in
    brass) echo "a sheet of old tarnished brass plate: dull dark gold-brown metal with fine random scratches, scuffs, dark oxidation blotches, greasy fingerprints-like smears and small greenish-brown tarnish spots. No rivets, no seams." ;;
    iron) echo "old cast iron plate: very dark brown-grey rough pitted metal with patches of brown rust bleeding through, oily black stains, casting pits and scratches. No rivets, no bolts, no seams." ;;
    steel) echo "worn bare steel sheet: mid-dark grey brushed metal with many random scratches in different directions, dull oil stains, small dark pitting and faint rust specks. No rivets, no seams." ;;
    rust) echo "heavily rusted, corroded iron sheet: deep orange-brown and dark brown flaking rust covering the whole surface, with blistered scale, dark pits and a few remnants of dark metal. No rivets, no holes." ;;
    wood) echo "old oil-stained workbench wood planks: dark brown weathered boards running horizontally, with plank gaps, grain, gouges, scratches, black oil and grease stains. Four or five planks of equal height across the frame. No nails, no tools." ;;
    concrete) echo "old stained concrete wall: mid-dark grey rough concrete with water stains, vertical drip streaks, soot, hairline cracks, small pits and patches of grime. No formwork holes, no seams, no graffiti." ;;
    paper) echo "old kraft paper: beige-brown manila paper surface with creases, wrinkles, visible fibres, coffee-coloured stains, grease spots and smudges of dirt. No writing, no printing, no torn edges; the paper fills the whole frame." ;;
  esac
}

write_prompt() {
  local name="$1"
  {
    echo "Use your image generation tool to create ONE image and save it as $name.png in the current directory. Do not write code."
    echo
    if [ "$name" = "glass_clock" ]; then
      echo "Subject: the BACK side of a huge clock tower dial seen from inside the tower: a large circular frosted, dirty, milky blue-grey glass clock face that fills the square frame, viewed perfectly straight-on with no perspective. The clock has dark iron Roman numerals I to XII around the rim and thin dark iron radial frame bars and two concentric iron rings (a minute track), all seen as dark silhouettes against the faintly back-lit glass. Because we are looking from behind, the whole dial is MIRRORED left-to-right: the numerals read backwards and run counter-clockwise (XII at the top, I to the LEFT of XII, III at the far left, VI at the bottom, IX at the far right). No clock hands. The glass is frosted and grimy with streaks, water stains, dust and dirt, cold desaturated blue-grey moonlight glow from behind, darker towards the edges. Outside the circle the corners are nearly black. Square image, the dial centred, the circle touching the image edges. Low-resolution 1990s PlayStation 1 photo-texture look, dark and muted. No other text, no logos."
    else
      echo "Subject: $(subject "$name")"
      echo
      echo "$COMMON"
    fi
  } > "prompt_$name.txt"
}

NAMES=("$@")
[ ${#NAMES[@]} -eq 0 ] && NAMES=(brass iron steel rust wood concrete paper glass_clock)
for name in "${NAMES[@]}"; do
  write_prompt "$name"
  "$CODEX" exec --skip-git-repo-check --sandbox workspace-write -C "$(cygpath -w "$WORK")" --json - \
    < "prompt_$name.txt" > "out_$name.jsonl" 2> "out_$name.err" &
done
wait
# out_*.err 裡的 rmcp ... 127.0.0.1:8081/mcp 錯誤可以忽略
ls -la "$WORK"/*.png
