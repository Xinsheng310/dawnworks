# -*- coding: utf-8 -*-
"""
itch.io 封面的底圖：黑暗的面板上，從鍋爐出發的一條齒輪亮著琥珀光，最末端的一顆正被推出面板邊緣。

借用定裝畫面（art/lookdev/build_lookdev.py）的機房、零件和燈，只換零件的擺法、鏡頭和合成方式。
標題和箭頭另外用網頁疊上去（字型和遊戲一樣），這裡只算 3D 的部分。

執行（不開視窗）：
  D:\\Blender\\blender.exe -b --factory-startup --python art/cover/build_cover.py
  加 `-- --quick`：樣本數降低，快速看構圖。
  加 `-- --tight`：鏡頭拉近，只拍光路（輸出 cover_render_tight.png）。
  加 `-- --check`：不算圖，只檢查零件有沒有互相穿插、有沒有穿進面板。

輸出在 build/cover/：
  cover_render.png     1260×1000（封面 630×500 的兩倍），之後縮小、疊上標題
  layer_*.png          各光層
"""
import os
import sys
from math import radians

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT_DIR, "art", "lookdev"))
import build_lookdev as B                           # noqa: E402

OUT = os.path.join(ROOT_DIR, "build", "cover")
os.makedirs(OUT, exist_ok=True)
B.OUT = OUT
B.W, B.H = 1260, 1000

# 鏡頭：比遊戲裡近一點、稍微從左下往上看，鍋爐的火和整條光路都在畫面裡。
CAM_POS = (-2.6, -0.7, 11.8)
CAM_LOOK = (-1.5, 0.45, 0.0)
CAM_VFOV = 39.0
if "--tight" in B.ARGS:
    # 拉近：光路佔滿畫面，縮成列表的小圖時零件還夠大
    CAM_POS = (-1.5, -0.6, 10.8)
    CAM_LOOK = (-0.4, 0.5, 0.0)
    CAM_VFOV = 34.0


def phase(r, c):
    """相鄰兩格的齒輪差半齒（15 度），才咬得起來。"""
    return radians(15.0) if (r + c) % 2 == 1 else 0.0


def build_parts():
    add = B.add_part
    # 亮著的那條路：鍋爐 → (2,0) → (2,1) → (1,1) → (1,2) → (1,3) → (1,4)，(0,2) 的鈴也接到動力
    for r, c, kind in ((2, 0, "gear"), (2, 1, "gear"), (1, 1, "chain_gear"), (1, 2, "gear"), (1, 3, "gear"), (1, 4, "gear")):
        add(kind, B.cell(r, c), phase=phase(r, c), powered=True)
    add("bell", B.cell(0, 2), phase=phase(0, 2), powered=True)
    # 被推出面板的那一顆：第 1 排往右滑，原本在最右邊的齒輪帶著餘光越過外框、往外翻下去（抬高到外框上面，不穿進外框）
    x, y, _ = B.cell(1, 4)
    add("gear", (x + 1.02, y - 0.3, 0.66), rz=radians(-24.0), rx=radians(50.0), phase=phase(1, 5), powered=True)
    # 沒接到動力的零件：留在黑暗裡
    add("scrap", B.cell(3, 3), rz=radians(90))
    add("gear", B.cell(4, 1), phase=phase(4, 1))
    add("vise", B.cell(4, 3))
    add("spring", B.cell(3, 4), phase=phase(3, 4))
    add("scrap", B.cell(0, 4))
    # 鍋爐的出力齒輪（左邊滑槽，第 2 排）
    mb = B.MB()
    mb.use(B.M["part_iron"]).box((0, 0, 0.06), (0.5, 0.9, 0.1))
    B.P.part_gear(mb, mb, phase(2, -1), hub="part_iron")
    ob = mb.obj("BoilerOut", loc=(-3.0, 0.0, 0.10), hull=B.M["outline"])
    ob["powered"] = True
    B.PARTS.append(ob)


def compose():
    """黑暗為主：頂燈只留一點，爐火照亮左下，通電的零件燒成琥珀色並暈開。"""
    import numpy as np
    img = {name: B.load(os.path.join(OUT, "layer_%s.png" % name)) for name in ("base", "fire", "moon", "glow")}
    k = 2.0
    base = img["base"]
    hot = np.clip(img["glow"].max(axis=2, keepdims=True) * 1.6, 0.0, 1.0)
    ember = np.array([1.0, 0.5, 0.1], dtype=np.float32) * (0.16 + 1.15 * B.luma(base))
    dim = base * 0.09
    out = dim * (1.0 - hot) + ember * hot
    out = B.screen(out, img["fire"] * 0.85)
    out = B.screen(out, img["moon"] * 0.25)
    out = B.screen(out, B.bloom(img["glow"] * 1.0, int(10 * k)) * 0.55)
    out = B.screen(out, B.bloom(img["fire"] * 0.6, int(14 * k)) * 0.3)
    # 四周壓暗，視線集中在光路上
    h, w = out.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    t = np.sqrt(((xx / w) - 0.5) ** 2 * 0.7 + ((yy / h) - 0.5) ** 2) / 0.62
    out = out * (1.0 - np.clip((t - 0.4) / 0.6, 0.0, 1.0)[:, :, None] * 0.85)
    B.save(B.grade(out), os.path.join(OUT, "cover_render_tight.png" if "--tight" in B.ARGS else "cover_render.png"))


def main():
    L = B.L
    L.init_scene()
    B.setup_render()
    B.make_materials()
    B.M["brass_room"] = B.M["copper"]
    B.build_walls()
    B.build_panel()
    B.build_boiler()
    B.build_pipes()
    B.build_lamp()
    B.build_desk()
    build_parts()
    B.build_lights()
    L.make_camera(CAM_POS, CAM_LOOK, CAM_VFOV)
    if "--check" in B.ARGS:
        B.check_layout()          # 模型有沒有互相穿插（只檢查，不算圖）
        return
    for name in ("base", "fire", "moon", "glow"):
        B.render_layer(name)
    compose()
    print("cover done")


if __name__ == "__main__":
    main()
