#!/bin/bash
# 把下載好的 CC0 音效（build/audio_src/，用 build/audio_src/fetch.sh 下載）整理成遊戲用的檔案。
# 每個檔案都調到差不多的音量，轉成 ogg 放到 godot/assets/audio/。
# 來源與授權寫在 docs/credits.md。代理聽不到聲音：這裡只依檔名、長度和音量挑選，合不合用要由人聽過。
cd "$(dirname "$0")/../.."
SRC=build/audio_src
OUT=godot/assets/audio
mkdir -p "$OUT"

# conv <輸出名> <來源檔> <峰值要調到幾 dB> [額外的濾鏡]
conv() {
  local peak gain filter
  peak=$(ffmpeg -hide_banner -nostats -i "$2" -af volumedetect -f null - 2>&1 | grep -oE "max_volume: [-0-9.]+" | grep -oE "[-0-9.]+$")
  gain=$(awk -v p="$peak" -v t="$3" 'BEGIN { printf "%.1f", t - p }')
  filter="volume=${gain}dB"
  if [ -n "$4" ]; then filter="$4,$filter"; fi
  ffmpeg -y -loglevel error -i "$2" -af "$filter" -ac 1 -ar 44100 -c:a libvorbis -q:a 4 "$OUT/$1.ogg"
  echo "[audio] $1.ogg ← $2（${gain} dB）"
}

M="$SRC/oga_mechanical"
conv place  "$M/lightclunk1.wav"   -3
conv take   "$M/squeakyclick1.wav" -5
conv drop   "$M/clank1.wav"        -3
conv ui     "$M/lightclunk2.wav"   -8
conv shift  "$M/rattle1.wav"       -3
# 得分的聲音：使用者聽過原本的叮聲（pleasing-bell）之後覺得和機房的氣氛不搭，改用金屬機械聲。
conv tick   "$M/mechanical2.wav" -3
# 鈴和編鐘還是要有鈴聲，但放慢成一半速度，音色比較低沉、比較像舊金屬鈴。
conv bell   "$SRC/oga_bell/pleasing-bell.wav" -2 "asetrate=44100*0.5,aresample=44100"
conv ignite "$SRC/oga_steam/files/steam hisses - Marker #1.wav" -2
conv steam  "$SRC/oga_steam/files/steam hisses - Marker #3.wav" -5
conv gears  "$SRC/oga_loops/files/machine_06.ogg" -8 "afade=t=out:st=2.4:d=0.7"
conv ambience "$SRC/oga_loops/files/ambient_01.ogg" -12
# 下面兩個是把現成的錄音放慢（音調變低）做出來的，不是合成：
#   hour：把叮聲放慢成四分之一速度，變成低沉的鐘聲。
#   fail：把機械撞擊聲放慢，變成悶悶的一聲。
conv hour "$SRC/oga_bell/pleasing-bell.wav" -3 "asetrate=44100*0.25,aresample=44100"
conv fail "$M/mechanical1.wav" -4 "asetrate=44100*0.6,aresample=44100"
ls -la "$OUT"/*.ogg | awk '{print $5, $9}'
