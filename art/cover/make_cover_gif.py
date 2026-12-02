"""把 build_cover_anim.py 算好的畫格做成 itch 封面候選：GIF（滑鼠移上去才播）和同一張的靜態 PNG。

itch 平常只顯示 GIF 的第一格，所以第一格要是一張完整的封面：從「全部通電」的那段開始播，
接著是下一個整點（畫面暗一下）→ 一欄滑動 → 光一顆一顆傳過去 → 回到全部通電。
標題用遊戲的字型（cubic_11）疊上去，跟現在的封面一樣。

用法：python art/cover/make_cover_gif.py [a b c] [--preview]
輸出：build/cover_anim/final/cover_<x>.gif、cover_<x>.png、list_browse.png 和 list_jam.png（現在的封面和候選縮成列表大小並排）
"""
import os
import pathlib
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
FF = os.environ.get("FFMPEG") or shutil.which("ffmpeg") or "ffmpeg"     # 設環境變數 FFMPEG 指定 ffmpeg 的位置
FPS = 15
N = 58
START = 42                     # 從全部通電（c 是天亮）的那一格開始
FADE_OUT = {55: 0.72, 56: 0.45, 57: 0.25}      # 下一個整點：畫面暗一下
FADE_IN = {0: 0.35, 1: 0.65, 2: 0.88}
AMBER = "0xff8f1f"
GIF_FPS = 10
GIF_COLORS = 192
LIMIT = 3_000_000              # itch 封面圖片上限 3 MB（2026-12-02 上傳 4 MB 時被擋下的訊息）


def build(view, preview):
    shot = "a" if view == "a" else "bc"
    src = ROOT / "build" / "cover_anim" / (shot + ("_preview" if preview else "")) / ("out_" + view)
    out = ROOT / "build" / "cover_anim" / ("final_preview" if preview else "final")
    work = out / ("seq_" + view)
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    order = list(range(START, N)) + list(range(0, START))
    dim = {}
    for i, f in enumerate(order):
        p = src / ("f_%03d.png" % f)
        if not p.exists():
            raise SystemExit("缺少畫格 %s" % p)
        shutil.copy(p, work / ("s_%03d.png" % i))
        if f in FADE_OUT:
            dim[i] = FADE_OUT[f]
        if f in FADE_IN:
            dim[i] = FADE_IN[f]
    shutil.copy(ROOT / "godot" / "assets" / "fonts" / "cubic_11.ttf", work / "font.ttf")
    fades = ",".join("lutrgb=r='val*%.2f':g='val*%.2f':b='val*%.2f':enable='eq(n,%d)'" % (v, v, v, i)
                     for i, v in sorted(dim.items()))
    title = ("drawtext=fontfile=font.ttf:text='DAWNWORKS':fontsize=96:fontcolor=%s:borderw=6:bordercolor=black"
             ":x=(w-text_w)/2:y=h-text_h-26" % AMBER)
    base = "scale=630:500:flags=lanczos," + fades + "," + title
    # 靜態 PNG：第一格（全部通電）
    subprocess.run([FF, "-y", "-v", "error", "-i", "s_000.png", "-vf", "scale=630:500:flags=lanczos," + title,
                    str(out / ("cover_%s.png" % view))], check=True, cwd=work)
    # GIF：itch 封面上限 3 MB。畫格每 3 格丟 1 格（15 → 10 格／秒，總長不變），192 色，
    # 誤差擴散抖色（暗部的光暈才不會一圈一圈），只更新有變的區塊。
    gif = out / ("cover_%s.gif" % view)
    subprocess.run([FF, "-y", "-v", "error", "-framerate", str(FPS), "-i", "s_%03d.png", "-filter_complex",
                    base + ",select='not(eq(mod(n\\,3)\\,2))',setpts=N/%d/TB,split[a][b];"
                    "[a]palettegen=max_colors=%d:stats_mode=full[p];"
                    "[b][p]paletteuse=dither=sierra2_4a:diff_mode=rectangle" % (GIF_FPS, GIF_COLORS),
                    "-r", str(GIF_FPS), "-loop", "0", str(gif)], check=True, cwd=work)
    size = gif.stat().st_size
    print(view, gif, round(size / 1e6, 2), "MB", "" if size < LIMIT else "超過 itch 的 3 MB 上限")
    return out


def main():
    preview = "--preview" in sys.argv
    views = [a for a in sys.argv[1:] if not a.startswith("--")] or ["a", "b", "c"]
    out = None
    for v in views:
        out = build(v, preview)
    # 縮小對照：itch 瀏覽頁約 315×250，jam 的作品列表約 180×143（2026-12-02 量的）
    pngs = [ROOT / "docs" / "itch" / "cover.png"] + [out / ("cover_%s.png" % v) for v in views]
    if all(p.exists() for p in pngs):
        args = []
        for p in pngs:
            args += ["-i", str(p)]
        n = len(pngs)
        for size, name in (("315:250", "list_browse.png"), ("180:143", "list_jam.png")):
            chain = "".join("[%d]scale=%s:flags=area,pad=iw+12:ih:6:0[s%d];" % (i, size, i) for i in range(n))
            chain += "".join("[s%d]" % i for i in range(n)) + "hstack=%d" % n
            subprocess.run([FF, "-y", "-v", "error", *args, "-filter_complex", chain, str(out / name)], check=True)


if __name__ == "__main__":
    main()
