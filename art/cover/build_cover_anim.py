# -*- coding: utf-8 -*-
"""
itch.io 動態封面（GIF）的候選：一欄零件先往下滑一格，斷掉的光路接起來，動力一顆一顆傳過去，兩個鈴亮起來。
最下面的發條盒被推出面板。全部是 Blender 算出來的畫面，只有標題和滑動箭頭是後製疊上去的（和遊戲的 HUD 一樣）。

三種鏡頭／光線：
  a  時鐘加光路：鏡頭往右拉，藍色鐘面在右邊，琥珀色的光路在左邊
  b  機制特寫：鏡頭貼近面板，只看滑動和通電
  c  夜晚轉天亮：和 b 同一個鏡頭，最後一段天亮的暖光從右邊照進來（多算一層 dawn）

執行（不開視窗）：
  D:\\Blender\\blender.exe -b --factory-startup --python art/cover/build_cover_anim.py -- --shot=a [選項]
  --frames=0,22,41   只算這幾格（預設全部）
  --preview          630×500、低樣本，快速看構圖
  --check            不算圖，檢查每一格零件有沒有互相穿插、有沒有穿進面板
  --compose          不算圖，把已經算好的光層疊成成品畫格（a、b、c 各一套）

輸出：build/cover_anim/<a|bc>/layers/*.png，成品畫格在 build/cover_anim/out_<a|b|c>/
"""
import os
import sys
from math import radians, sin, cos, pi

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT_DIR, "art", "lookdev"))
import build_lookdev as B                           # noqa: E402

ARGS = B.ARGS
VIEW = ([a.split("=")[1] for a in ARGS if a.startswith("--shot=")] or ["b"])[0]
SHOT = "a" if VIEW == "a" else "bc"                  # b 和 c 用同一組算圖
PREVIEW = "--preview" in ARGS
BASE_OUT = os.path.join(ROOT_DIR, "build", "cover_anim")
LAYER_DIR = os.path.join(BASE_OUT, SHOT + ("_preview" if PREVIEW else ""), "layers")
os.makedirs(LAYER_DIR, exist_ok=True)
B.OUT = LAYER_DIR
B.W, B.H = (630, 500) if PREVIEW else (945, 750)          # 正式版 1.5 倍，最後縮成 630×500

# 鏡頭（Godot 座標）
CAMS = {
    "a": ((0.9, -0.2, 13.4), (2.7, 0.25, 0.4), 42.0),
    "bc": ((-0.3, -1.0, 11.1), (-0.35, -0.6, 0.0), 41.0),      # 面板在上面四分之三，下方留給標題和桌子
}
cam_override = [a.split("=")[1] for a in ARGS if a.startswith("--cam=")]
if cam_override:
    v = [float(x) for x in cam_override[0].split(",")]
    CAMS[SHOT] = ((v[0], v[1], v[2]), (v[3], v[4], v[5]), v[6])

# ---------------------------------------------------------------- 時間軸（15 格／秒）
FPS = 15
N = 58
SLIDE0, SLIDE1 = 12, 22          # 第 3 欄往下滑一格
DAWN0, DAWN1 = 28, 42                # c：鈴響時天開始亮，第 42 格全亮
FALL1 = 31                       # 被推出去的發條盒落到桌上的那一格
LIFT = 0.45                      # 滑動時整欄抬高，齒才不會從隔壁的齒中間穿過去
SLIDE_COL = 3
# 通電順序：(格子, 開始亮的那一格)
LIGHT_AT = {(2, 3): 22, (2, 4): 25, (1, 4): 28, (3, 4): 28}


def theta(f):
    """通電齒輪的轉角：第 22 格剛好轉了 60 度（12 齒，30 度一循環），新接上的齒輪才咬得起來。"""
    return radians(60.0) * f / SLIDE1


def ease(t):
    t = min(max(t, 0.0), 1.0)
    return t * t * (3 - 2 * t)


def phase(r, c):
    return radians(15.0) if (r + c) % 2 == 1 else 0.0


def spin_sign(r, c):
    return 1.0 if (r + c) % 2 == 0 else -1.0


# ---------------------------------------------------------------- 零件
PIECES = []      # dict(objs, cell, kind, base_rz, start)


def place(kind, r, c, start=None, phase_cell=None, rz=0.0):
    pr, pc = phase_cell or (r, c)
    objs = B.add_part(kind, B.cell(r, c), rz=rz, phase=phase(pr, pc))
    p = dict(objs=objs, cell=(r, c), kind=kind, rz=rz, start=start)
    PIECES.append(p)
    return p


def build_parts():
    # 一開始就通電：鍋爐 → (2,0) → (2,1) → (2,2)
    for c in (0, 1, 2):
        place("gear", 2, c, start=0)
    # 會滑動的第 3 欄：(1,3) 的齒輪滑到 (2,3)，(4,3) 的發條盒被推出面板
    place("gear", 1, SLIDE_COL, phase_cell=(2, SLIDE_COL))
    place("spring", 4, SLIDE_COL)
    # 右邊一群：還沒接上鍋爐，所以是暗的
    place("gear", 2, 4)
    place("bell", 1, 4)
    place("bell", 3, 4)
    # 沒接到動力的零件
    place("scrap", 0, 0)
    place("scrap", 0, 2, rz=radians(90))
    place("gear", 4, 0)
    place("vise", 4, 1)
    # 鍋爐的出力齒輪（左邊滑槽）：底座不動，齒輪跟著轉
    fix, rot = B.MB(), B.MB()
    fix.use(B.M["part_iron"]).box((0, 0, 0.06), (0.5, 0.9, 0.1))
    B.P.part_gear(rot, rot, phase(2, -1), hub="part_iron")
    objs = []
    for mb, name in ((fix, "BoilerOutBase"), (rot, "BoilerOut_rotor")):
        ob = mb.obj(name, loc=(-3.0, 0.0, 0.10), hull=B.M["outline"])
        B.PARTS.append(ob)
        objs.append(ob)
    PIECES.append(dict(objs=objs, cell=(2, -1), kind="boiler", rz=0.0, start=0))


def is_rotor(ob):
    return "_rotor" in ob.name


def set_frame(f):
    """把零件擺成第 f 格的樣子，並設定誰通電、亮多少。"""
    k = ease((f - SLIDE0) / float(SLIDE1 - SLIDE0))
    for p in PIECES:
        r, c = p["cell"]
        x, y, z = B.cell(r, c) if c >= 0 else (-3.0, 0.0, 0.10)
        rx, extra = 0.0, 0.0
        moving = c == SLIDE_COL and p["kind"] in ("gear", "spring") and r in (1, 4)
        if moving:
            # 抬起來 → 往下滑一格 → 放下（只有在中間那段才往下滑，上下兩端是垂直起落）
            slide = ease((k - 0.2) / 0.6)
            y -= slide
            if p["kind"] == "gear":
                # 一直抬著，直到第 22 格才一口氣放下（那一格左右兩邊的齒都剛好對準）
                z += LIFT * min(1.0, 4.0 * k) if f < SLIDE1 else 0.0
                # 在 (1,3) 時要和右邊的鈴咬合；放下到 (2,3) 時要對準左邊正在轉的 (2,2)
                land = spin_sign(2, SLIDE_COL) * (theta(min(f, SLIDE1)) - theta(SLIDE1))
                extra = radians(15.0) * (1.0 - slide) + land * slide
            else:
                # 被推出面板：抬起來越過外框，之後落回桌上（遊戲裡被推出的零件會回到桌上），姿勢和桌上的零件一樣
                z += LIFT * min(1.0, 4.0 * max(k, 0.0))
                if f >= SLIDE1:
                    t = min(1.0, (f - SLIDE1) / float(FALL1 - SLIDE1))
                    e = ease(t)
                    y += (B.HAND_Y - y) * e
                    z += (B.HAND_Z - z) * e + 0.55 * sin(pi * t)
                    rx = B.HAND_TILT * e
        cell_now = (r + (1 if moving and f >= SLIDE1 else 0), c)
        start, light_at = p["start"], p["start"]
        if moving and p["kind"] == "gear":
            start, light_at = SLIDE1, LIGHT_AT[(2, SLIDE_COL)]
        elif p["cell"] in LIGHT_AT:
            start, light_at = SLIDE1, LIGHT_AT[p["cell"]]       # 接上的那一刻一起開始轉，光一顆一顆傳過去
        level = 0.0
        if light_at is not None:
            level = 1.0 if light_at == 0 else min(1.0, max(0.0, (f - light_at + 1) / 3.0))
        ang = 0.0
        if start is not None and f >= start:
            sr, sc = cell_now
            ang = spin_sign(sr, sc) * (theta(f) - theta(start))
        hide = False
        for ob in p["objs"]:
            ob.location = (x, y, z)
            spin = ang if is_rotor(ob) else 0.0
            ob.rotation_euler = (rx, 0.0, p["rz"] + extra + spin)
            ob["powered"] = level > 0.0
            ob["level"] = level
            ob.hide_render = hide
            for ch in ob.children:
                ch.hide_render = hide
    # 時鐘：04:59，零件開始滑動的那一格分針跳到 05:00（每到整點，機器就動一次）
    hours = 4.0 + (59.0 / 60.0 if f < SLIDE0 else 1.0)
    for ob, per in HANDS:
        ob.rotation_euler = (0.0, 0.0, 2 * pi * ((hours % per) / per))


HANDS = []       # (物件, 轉一圈幾小時)


def add_hands():
    """鐘面的時針、分針：和遊戲一樣另外做成會轉的物件（原點在鐘面中心，0 度朝上）。"""
    from mathutils import Matrix
    base = Matrix(((B.DIRX, 0, B.NRMX, 6.0), (0, 1, 0, 0), (B.DIRZ, 0, B.NRMZ, 0.0), (0, 0, 0, 1)))
    pivot = __import__("bpy").data.objects.new("ClockPivot", None)
    __import__("bpy").context.scene.collection.objects.link(pivot)
    pivot.parent = B.L.ROOT
    pivot.matrix_local = base @ Matrix.Translation((B.CLOCK_T, B.CLOCK_Y, -0.76))
    for name, length, width, per in (("HandHour", 1.5, 0.16, 12.0), ("HandMinute", 2.2, 0.11, 1.0)):
        mb = B.MB().use(B.M["dark"])
        mb.box((0, length * 0.42, 0.0), (width, length, 0.04))
        HANDS.append((mb.obj(name, parent=pivot), per))
    mb = B.MB().use(B.M["dark"])
    mb.cyl((0, 0, -0.04), (0, 0, 0.06), 0.2)
    mb.obj("HandHub", parent=pivot)


def set_layer(name):
    B.set_layer(name)
    if name == "glow":
        for ob in B.PARTS:
            lv = float(ob.get("level", 0.0))
            ob.color = (1.0, 1.0, 1.0, 1.0 - lv)
    dawn = name == "dawn"
    if "dawn" in B.LIGHTS:
        B.LIGHTS["dawn"].energy = 5000.0 if dawn else 0.0
        B.LIGHTS["dawn_fill"].energy = 260.0 if dawn else 0.0


def add_dawn_lights():
    """天亮的光：從右邊鐘面的方向斜斜照進來的暖光，加一盞很淡的暖色補光。"""
    from mathutils import Vector
    cw = Vector((6.0 + B.CLOCK_T * B.DIRX, B.CLOCK_Y + 0.6, B.CLOCK_T * B.DIRZ + 1.0))
    aim = Vector((-0.5, 0.0, 0.2))
    d = (aim - cw).normalized()
    B.LIGHTS["dawn"] = B.L.make_light("Dawn", 'SPOT', tuple(cw - d * 6.0), tuple(aim), (1.0, 0.62, 0.38),
                                      spot_size=radians(55), spot_blend=0.6, shadow_soft_size=0.5)
    B.LIGHTS["dawn_fill"] = B.L.make_light("DawnFill", 'AREA', (4.0, 3.0, 9.0), (0.0, 0.0, 0.0), (1.0, 0.8, 0.6), size=6.0)
    B.LAYERS["dawn"] = dict(lights={"dawn": 2600.0, "dawn_fill": 260.0}, emit={}, glow=0.0, world=(0.0, 0.0, 0.0))


def check(frames):
    from mathutils.bvhtree import BVHTree
    bad = 0
    room = ["Panel", "PanelBrackets", "SteamPipe", "Valve", "Lamp", "Boiler", "Desk"]
    for f in frames:
        set_frame(f)
        import bpy
        bpy.context.view_layer.update()

        def tree(ob):
            me = ob.data
            return BVHTree.FromPolygons([ob.matrix_world @ v.co for v in me.vertices], [tuple(q.vertices) for q in me.polygons])
        live = [ob for ob in B.PARTS if not ob.hide_render]
        trees = {ob.name: tree(ob) for ob in live}
        for name in room:
            trees[name] = tree(bpy.data.objects[name])
        for i, a in enumerate(live):
            for b in live[i + 1:]:
                if (a.matrix_world.translation - b.matrix_world.translation).length < 1e-4:
                    continue
                hits = trees[a.name].overlap(trees[b.name])
                if hits:
                    bad += 1
                    print("FAIL  第 %d 格 %s 和 %s 互相穿插（%d 處）" % (f, a.name, b.name, len(hits)))
            for name in room:
                hits = trees[a.name].overlap(trees[name])
                if hits:
                    bad += 1
                    print("FAIL  第 %d 格 %s 和 %s 互相穿插（%d 處）" % (f, a.name, name, len(hits)))
    print("CHECK %s（%d 個問題，檢查 %d 格）" % ("OK" if bad == 0 else "FAIL", bad, len(frames)))


def render(frames):
    import bpy
    sc = bpy.context.scene
    layers = ["base", "fire", "moon", "glow"] + (["dawn"] if SHOT == "bc" else [])
    for f in frames:
        set_frame(f)
        for name in layers:
            set_layer(name)
            # 主光層要乾淨；其他光層疊上去時是一層淡淡的光，樣本少一點就夠
            sc.cycles.samples = 24 if PREVIEW else (64 if name == "base" else 32)
            sc.render.filepath = os.path.join(LAYER_DIR, "%s_%03d.png" % (name, f))
            bpy.ops.render.render(write_still=True)
        print("frame %d done" % f, flush=True)


# ---------------------------------------------------------------- 合成
def arrow_overlay(out, shape):
    """滑動箭頭（遊戲的 HUD）：第 3 欄上方一個朝下的琥珀色三角形。"""
    import numpy as np
    h, w = shape[:2]
    x0, y0 = B.to_px((1.0, 3.12, 0.12), shape)
    x1, _ = B.to_px((1.32, 3.12, 0.12), shape)
    s = max(6.0, abs(x1 - x0))
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    # 圖的第 0 列在最下面：尖端在下（y 比較小）
    t = (yy - (y0 - s * 0.6)) / (s * 1.2)
    inside = (t >= 0) & (t <= 1) & (np.abs(xx - x0) <= s * t)
    edge = (t >= -0.12) & (t <= 1.1) & (np.abs(xx - x0) <= s * t + s * 0.18) & ~inside
    amber = np.array([1.0, 0.56, 0.12], dtype=np.float32)
    out = np.where(edge[:, :, None], 0.0, out)
    out = np.where(inside[:, :, None], amber, out)
    return out


def compose_frame(img, view, f, k):
    import numpy as np
    base, fire, moon, glow = img["base"], img["fire"], img["moon"], img["glow"]
    hot = np.clip(glow.max(axis=2, keepdims=True) * 1.6, 0.0, 1.0)
    ember = np.array([1.0, 0.5, 0.1], dtype=np.float32) * (0.16 + 1.15 * B.luma(base))
    h, w = base.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    if view == "a":
        dim = base * 0.11
        out = dim * (1.0 - hot) + ember * hot
        out = B.screen(out, fire * 0.7)
        blue = np.clip(moon * np.array([0.5, 0.8, 1.65], dtype=np.float32), 0.0, 1.0)   # 和標題畫面一樣偏藍
        out = B.screen(out, blue * 1.3)                                      # 鐘面的藍光要夠亮
        out = B.screen(out, B.bloom(blue * 0.55, int(16 * k)) * 0.55)
        out = B.screen(out, B.bloom(glow, int(10 * k)) * 0.55)
        out = B.screen(out, B.bloom(fire * 0.6, int(14 * k)) * 0.3)
        t = np.sqrt(((xx / w) - 0.45) ** 2 * 0.6 + ((yy / h) - 0.5) ** 2) / 0.66
    elif view == "b":
        dim = base * 0.09
        out = dim * (1.0 - hot) + ember * hot
        out = B.screen(out, fire * 0.85)
        out = B.screen(out, moon * 0.25)
        out = B.screen(out, B.bloom(glow, int(10 * k)) * 0.55)
        out = B.screen(out, B.bloom(fire * 0.6, int(14 * k)) * 0.3)
        t = np.sqrt(((xx / w) - 0.5) ** 2 * 0.7 + ((yy / h) - 0.5) ** 2) / 0.62
    else:
        # 夜晚轉天亮：鈴響的時候天開始亮。夜裡整體偏冷、只有月光；天亮時暖光從右邊照進來
        d = ease((f - DAWN0) / float(DAWN1 - DAWN0))
        cool = np.array([0.72, 0.86, 1.25], dtype=np.float32)
        warm = np.array([1.2, 0.98, 0.78], dtype=np.float32)
        bg = base * (0.09 + 0.1 * d) * (cool * (1.0 - d) + warm * d)
        out = bg * (1.0 - hot) + ember * hot
        out = B.screen(out, fire * 0.85 * (1.0 - 0.5 * d))
        blue = np.clip(moon * np.array([0.5, 0.8, 1.65], dtype=np.float32), 0.0, 1.0)
        out = B.screen(out, blue * 0.9 * (1.0 - d))
        out = B.screen(out, img["dawn"] * 1.5 * d)
        out = B.screen(out, B.bloom(img["dawn"], int(20 * k)) * 0.45 * d)
        out = B.screen(out, B.bloom(glow, int(10 * k)) * 0.55)
        out = B.screen(out, B.bloom(fire * 0.6, int(14 * k)) * 0.3)
        t = np.sqrt(((xx / w) - 0.5) ** 2 * 0.7 + ((yy / h) - 0.5) ** 2) / 0.62
    out = out * (1.0 - np.clip((t - 0.4) / 0.6, 0.0, 1.0)[:, :, None] * 0.85)
    out = B.grade(out)
    return arrow_overlay(out, out.shape)


def compose_all():
    import bpy
    shot_dir = os.path.join(BASE_OUT, SHOT + ("_preview" if PREVIEW else ""))
    views = ["a"] if SHOT == "a" else ["b", "c"]
    frames = sorted({int(n.split("_")[1][:3]) for n in os.listdir(LAYER_DIR) if n.startswith("base_")})
    for view in views:
        out_dir = os.path.join(shot_dir, "out_" + view)
        os.makedirs(out_dir, exist_ok=True)
        for f in frames:
            names = ["base", "fire", "moon", "glow"] + (["dawn"] if view == "c" else [])
            img = {n: B.load(os.path.join(LAYER_DIR, "%s_%03d.png" % (n, f))) for n in names}
            k = img["base"].shape[1] / 630.0
            set_frame(f)
            bpy.context.view_layer.update()
            out = compose_frame(img, view, f, k)
            B.save(out, os.path.join(out_dir, "f_%03d.png" % f))       # 縮成 630×500 交給 make_cover_gif.py
        print("composed", view, len(frames))


def main():
    L = B.L
    L.init_scene()
    B.setup_render()
    B.make_materials()
    B.M["brass_room"] = B.M["copper"]
    B.SPLIT_HANDS = True
    B.build_walls()
    add_hands()
    B.build_panel()
    B.build_boiler()
    B.build_pipes()
    B.build_lamp()
    B.build_desk()
    build_parts()
    B.build_lights()
    if SHOT == "bc":
        add_dawn_lights()
    pos, look, vfov = CAMS[SHOT]
    L.make_camera(pos, look, vfov)
    sel = [a.split("=")[1] for a in ARGS if a.startswith("--frames=")]
    frames = [int(x) for x in sel[0].split(",")] if sel else list(range(N))
    if "--check" in ARGS:
        check(frames)
        return
    if "--compose" in ARGS:
        compose_all()
        return
    render(frames)
    compose_all()
    print("cover anim done")


if __name__ == "__main__":
    main()
