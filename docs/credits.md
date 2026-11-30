# 素材來源與授權

## 音效
全部是 CC0（公眾領域），2026-11-28 從 OpenGameArt 下載，下載前在各頁面確認過授權欄位是 CC0。
原始檔留在 `build/audio_src/`（不進版控）；整理成遊戲用檔案的腳本是 `art/audio/make_audio.sh`。

**代理聽不到聲音**：下面的對應只依檔名、長度和音量挑選，合不合用要由人實際聽過。

| 遊戲裡的聲音 | 檔案（`godot/assets/audio/`） | 原始檔 | 素材包 |
|---|---|---|---|
| 掛上零件 | `place.ogg` | `lightclunk1.wav` | Mechanical Sounds |
| 拿下零件 | `take.ogg` | `squeakyclick1.wav` | Mechanical Sounds |
| 丟掉廢鐵 | `drop.ogg` | `clank1.wav` | Mechanical Sounds |
| 介面點選、第一次按點火 | `ui.ogg` | `lightclunk2.wav` | Mechanical Sounds |
| 盤面滑動 | `shift.ogg` | `rattle1.wav` | Mechanical Sounds |
| 沒達標 | `fail.ogg` | `mechanical1.wav`（放慢成 0.6 倍速） | Mechanical Sounds |
| 零件得分（連鎖越長音調越高） | `tick.ogg` | `mechanical2.wav` | Mechanical Sounds |
| 鈴、編鐘得分 | `bell.ogg` | `pleasing-bell.wav`（放慢成 0.5 倍速） | Pleasing Bell Sound Effect |
| 整點報時 | `hour.ogg` | `pleasing-bell.wav`（放慢成 0.25 倍速） | Pleasing Bell Sound Effect |
| 鍋爐點火 | `ignite.ogg` | `steam hisses - Marker #1.wav` | Steam release sounds |
| 過關時的蒸汽 | `steam.ogg` | `steam hisses - Marker #3.wav` | Steam release sounds |
| 點火時的機械聲 | `gears.ogg` | `machine_06.ogg`（結尾淡出） | 30 CC0 SFX loops |
| 機房環境聲（循環） | `ambience.ogg` | `ambient_01.ogg` | 30 CC0 SFX loops |

素材包：
- Mechanical Sounds，作者 BMacZero，CC0：https://opengameart.org/content/mechanical-sounds
- Pleasing Bell Sound Effect，作者 Spring Spring，CC0：https://opengameart.org/content/pleasing-bell-sound-effect
- Steam release sounds，作者 bart，CC0：https://opengameart.org/content/steam-release-sounds
- 30 CC0 SFX loops，作者 rubberduck，CC0：https://opengameart.org/content/30-cc0-sfx-loops

說明：
- 得分的聲音原本用 `pleasing-bell.wav`，使用者聽過之後覺得和機房的氣氛不搭（2026-11-28），改成金屬機械聲 `mechanical2.wav`。鈴和編鐘的聲音也跟著放慢成一半速度，讓音色低沉一點。
- `hour.ogg` 和 `fail.ogg` 是把現成的錄音放慢（音調變低）做出來的，不是合成的。
- Kenney 的 Impact Sounds 和 Interface Sounds 原本也想用，但網站的下載位址要從瀏覽器按下載才拿得到，指令抓不到，所以這次沒有用。要用的話請使用者自己從網頁下載。
- 其他候選（包含需要登入的 Freesound）列在 `docs/audio_candidates.md`。

## 字型
俐方體 11 號（Cubic 11），可以自由使用、複製、散布、修改，包含商業用途。授權文字在 `godot/assets/fonts/OFL.txt`。

## 模型、場景、蒸汽與火花
用 `art/parts/`、`art/room/`、`art/fx/` 裡的 Blender 腳本產生，是這個專案自己做的。

## 貼圖
用生圖工具（Codex）產生原圖，再用 `art/fx/make_textures.py` 處理成可以連續拼接的 256×256 貼圖。
