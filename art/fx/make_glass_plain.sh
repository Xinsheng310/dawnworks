#!/bin/bash
# 把有數字的鐘面貼圖糊掉，做成沒有數字的霧玻璃（鐘面只留刻度，刻度是模型，不在貼圖上）。
cd "$(dirname "$0")/../.."
ffmpeg -y -loglevel error -i godot/assets/tex/glass_clock.png -vf "gblur=sigma=42" godot/assets/tex/glass_plain.png
echo "[tex] glass_plain.png"
