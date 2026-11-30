# -*- coding: utf-8 -*-
"""
零件總覽：檢查全部零件和變體標記的造型規則，再把 15 種零件排成 5×3 算一張圖。

執行：
  D:\\Blender\\blender.exe -b --factory-startup --python art/lookdev/part_sheet.py
  加 `-- --check`：只檢查，不算圖。
  加 `-- --render`：只算圖。
  加 `-- --quick`：樣本數降低，快速看造型。

檢查（最後一行印 PARTS OK 或 PARTS FAIL）：
  1. 齒的外輪廓和 gear_loop 完全一樣；不是齒的部分在半徑 0.44 以內（沒有齒的零件在 ±0.43 以內）。
  2. 高度在 0.03～0.6（低於 0.03 的部分只要不碰到格子中央的插座就算過，會另外註明）；
     不轉的部分不低於底座齒輪的頂面 0.185。
  3. 和四邊相鄰的標準齒輪（間距 1.0、相位差 15 度）模型不相交。自己的相位 0 和 15 度都測。
  4. 會轉的部分轉一整圈，都不會撞到不轉的部分。貼著轉軸的細軸（半徑 0.075 以內）穿過軸承座不算。
  5. 變體標記在半徑 0.085、z 0～0.12 以內，放在格子右下角時不碰到周圍四顆齒輪。
另外印 WARN（不算失敗）：得分那一下不轉的部分脹大、抖動、擺到最大時，會不會碰到隔壁的齒或自己會轉的部分。
動作的幅度抄自 export_game.py 的 trigger_motion，那邊改了這裡要跟著改。

輸出在 build/lookdev/：
  part_sheet.png            一格 290 像素（1560×940）
  part_sheet_small.png      一格 78 像素：遊戲裡實際的大小（1280×720 的畫面）
  part_sheet_small_x4.png   上面那張放大四倍，方便看每個像素
"""
import bpy
import math
import os
import sys
from math import radians, hypot, atan
from mathutils import Vector, Matrix
from mathutils.bvhtree import BVHTree

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT_DIR, "art", "parts"))
import ld_lib as L                                  # noqa: E402
from ld_lib import MB                               # noqa: E402
import ld_parts as P                                # noqa: E402

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
QUICK = "--quick" in ARGS
OUT = os.path.join(ROOT_DIR, "build", "lookdev")
os.makedirs(OUT, exist_ok=True)

# ---------------------------------------------------------------- 規格
GEAR_TIP = 0.556            # 標準齒輪的齒頂半徑
BODY_FIT = 0.44             # 不是齒的部分的最大半徑
FLAT_FIT = 0.43             # 沒有齒的零件：±0.43 的方形以內
TOOTH_Z = (0.12, 0.23)      # 齒只能在這個高度範圍
Z_MIN, Z_MAX = 0.03, 0.6
FIX_MIN = 0.185             # 底座齒輪的頂面：不轉的部分從這裡往上
BADGE_R, BADGE_Z = 0.085, 0.12
BADGE_AT = (0.45, -0.45)
EPS = 1e-4
SOCKET_R, SOCKET_Z = 0.11, 0.021    # 格子中央的插座圓環
AXLE_R = 0.075              # 貼著轉軸、比這個細的軸可以穿過不轉的軸承座（轉動時形狀不變）
# 已核可的造型量到的超出量（鈴的喇叭口半徑 0.442、最高 0.604）。新零件一律是 0。
LEGACY_TOL = {"bell": 0.005}
HALF_TOOTH = radians(15.0)
RUNS = ("z", "x", None)
TRIGGERS = ("kick", "swing", "pulse", "shake")
# 得分動作的最大幅度（export_game.py 的 trigger_motion）
KICK_SCALE, PULSE_SCALE, SHAKE_MOVE, SWING_DEG = 1.08, 1.16, (0.035, 0.02), 17.0
# 零件的類型：gear 有標準齒（預設）、shaft 傳動軸（針輪伸到格子邊）、flat 沒有齒
KIND = {"shaft": "shaft", "scrap": "flat", "vise": "flat"}

# 總覽圖的排法（5×3）和標記放在哪幾格的右下角
SHEET = [["gear", "chain_gear", "worn_gear", "anchor", "shaft"],
         ["bell", "tuning_fork", "chime", "flywheel", "rivet"],
         ["spring", "slider", "roller", "vise", "scrap"]]
SHEET_BADGE = {(0, 0): "brass", (0, 1): "polished", (0, 2): "magnet", (0, 3): "tuned",
               (1, 0): "tuned", (1, 1): "magnet", (1, 2): "polished", (1, 3): "brass"}
CELL_PX, SMALL_PX = 290, 78
SHEET_W, SHEET_H = 1560, 940


# ---------------------------------------------------------------- 檢查
def geo(mb, matrix=None):
    """MB 目前的網格：(頂點清單, 面的頂點編號清單)。"""
    bm = mb.bm
    bm.verts.index_update()
    verts = [v.co.copy() if matrix is None else matrix @ v.co for v in bm.verts]
    faces = [tuple(v.index for v in f.verts) for f in bm.faces]
    return verts, faces


def moved(g, matrix):
    return [matrix @ v for v in g[0]], g[1]


def tree(g):
    return BVHTree.FromPolygons(g[0], g[1]) if g[1] else None


def touch(a, b):
    """兩個網格相交的面有幾對。"""
    return len(a.overlap(b)) if a is not None and b is not None else 0


def socket_tree():
    """格子中央的插座，加上到 z = 0.03 的安全距離。"""
    mb = MB()
    mb.cyl((0, 0, -0.05), (0, 0, Z_MIN - 0.002), SOCKET_R, segs=24)
    g = geo(mb)
    mb.bm.free()
    return tree(g)


def is_axle(face, verts, pivot, axis):
    """這個面是不是貼著轉軸的細軸。"""
    for i in face:
        d = verts[i] - pivot
        r = hypot(d.x, d.y) if axis == "z" else hypot(d.y, d.z)
        if r > AXLE_R:
            return False
    return True


def build(kind, phase):
    rot, fix = MB(), MB()
    P.PART_BUILD[kind](rot, fix, phase)
    out = geo(rot), geo(fix)
    rot.bm.free()
    fix.bm.free()
    return out


def neighbour(dx, dy, phase):
    rot, fix = MB(), MB()
    P.part_gear(rot, fix, phase)
    g = geo(rot, Matrix.Translation((dx, dy, 0.0)))
    rot.bm.free()
    fix.bm.free()
    return tree(g)


def spin_pivot(verts, axis):
    """轉軸通過哪一點：齒輪類繞格子中心的 Z 軸；傳動軸繞自己的軸心（X 方向）。"""
    if axis == "z" or not verts:
        return Vector((0, 0, 0))
    lo = [min(v[i] for v in verts) for i in range(3)]
    hi = [max(v[i] for v in verts) for i in range(3)]
    return Vector(((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, (lo[2] + hi[2]) / 2))


def trigger_poses(style):
    """得分那一下，不轉的部分動到最大時的幾個姿勢。"""
    if style == "swing":
        return [Matrix.Rotation(radians(s * SWING_DEG), 4, 'Z') for s in (-1, 1)]
    if style == "shake":
        return [Matrix.Translation((sx * SHAKE_MOVE[0], sy * SHAKE_MOVE[1], 0.0)) for sx in (-1, 1) for sy in (-1, 1)]
    k = PULSE_SCALE if style == "pulse" else KICK_SCALE
    return [Matrix.Diagonal((k, k, 1.0, 1.0))]


def check_part(kind):
    errs, warns = [], []

    def fail(msg):
        if msg not in errs:
            errs.append(msg)

    def warn(msg):
        if msg not in warns:
            warns.append(msg)

    anim = P.PART_ANIM.get(kind)
    if anim is None:
        fail("PART_ANIM 沒有這個零件")
        anim = dict(run="z", trigger="kick")
    if anim.get("run") not in RUNS:
        fail("run 不是 z、x、None：%r" % (anim.get("run"),))
    if anim.get("trigger") not in TRIGGERS:
        fail("trigger 不認得：%r" % (anim.get("trigger"),))
    typ = KIND.get(kind, "gear")
    tol = LEGACY_TOL.get(kind, 0.0)
    note = ""
    socket = socket_tree()
    for phase in (0.0, HALF_TOOTH):
        tag = "相位 %d 度" % round(math.degrees(phase))
        (rv, rf), (fv, ff) = build(kind, phase)
        allv = rv + fv
        if not allv:
            fail("沒有模型")
            break
        zlo, zhi = min(v.z for v in allv), max(v.z for v in allv)
        body = [hypot(v.x, v.y) for v in allv if not (typ == "gear" and v.z <= TOOTH_Z[1] + EPS)] or [0.0]
        note = "z %.3f～%.3f、齒的高度以上最遠 %.3f、%d 面" % (zlo, zhi, max(body), len(rf) + len(ff))
        rt, ft = tree((rv, rf)), tree((fv, ff))
        if zlo < -EPS:
            fail("最低點 %.3f 低於格子底面" % zlo)
        elif touch(rt, socket) + touch(ft, socket):
            fail("壓到格子中央的插座（最低點 %.3f）" % zlo)
        elif zlo < Z_MIN - EPS:
            note += "、最低 %.3f 但在插座外" % zlo
        if zhi > Z_MAX + tol + EPS:
            fail("最高點 %.3f 超過 %.2f" % (zhi, Z_MAX))
        if typ == "gear":
            loop = P.gear_loop(phase)
            teeth = 0
            for v in rv:
                r = hypot(v.x, v.y)
                if r <= BODY_FIT + tol + EPS:
                    continue
                teeth += 1
                if not (TOOTH_Z[0] - EPS <= v.z <= TOOTH_Z[1] + EPS):
                    fail("會轉的部分在 z=%.3f 超出半徑 0.44（%.3f）" % (v.z, r))
                elif r > GEAR_TIP + EPS:
                    fail("齒超出標準齒頂（%.3f）" % r)
                elif min(hypot(v.x - x, v.y - y) for x, y in loop) > EPS:
                    fail("齒形不是 gear_loop（%s）" % tag)
            for x, y in loop:               # 整圈齒都要在，而且從 z = 0.12 開始
                if not any(abs(v.z - TOOTH_Z[0]) < EPS and hypot(v.x - x, v.y - y) < EPS for v in rv):
                    fail("少了標準齒輪的外輪廓（%s）" % tag)
                    break
            if teeth == 0:
                fail("沒有齒")
            over = [hypot(v.x, v.y) for v in fv if hypot(v.x, v.y) > BODY_FIT + tol + EPS]
            if over:
                fail("不轉的部分超出半徑 0.44（%.3f）" % max(over))
            if fv and min(v.z for v in fv) < FIX_MIN - EPS:
                fail("不轉的部分低於底座齒輪頂面 0.185（%.3f）" % min(v.z for v in fv))
        elif typ == "flat":
            side = max(max(abs(v.x), abs(v.y)) for v in allv)
            if side > FLAT_FIT + EPS:
                fail("超出 ±0.43（%.3f）" % side)
        else:                               # 傳動軸：針輪伸到格子邊，上下不超過 0.44
            if max(abs(v.x) for v in allv) > 0.5 + EPS:
                fail("左右超出格子邊 0.5")
            if max(abs(v.y) for v in allv) > BODY_FIT + EPS:
                fail("上下超出 0.44")
        # 和四邊相鄰的標準齒輪
        other = HALF_TOOTH - phase
        nbs = []
        for dx, dy, name in ((1, 0, "右"), (-1, 0, "左"), (0, 1, "上"), (0, -1, "下")):
            nb = neighbour(dx, dy, other)
            nbs.append(nb)
            n = touch(rt, nb) + touch(ft, nb)
            if n:
                fail("和%s邊的齒輪相交 %d 處（%s）" % (name, n, tag))
        # 會轉的部分和不轉的部分：轉一整圈都不能撞到
        if rt is not None and ft is not None:
            axis = anim.get("run")
            steps = range(0, 360, 5) if axis else (0,)
            pivot = spin_pivot(rv, axis)
            worst = 0
            for deg in steps:
                if deg == 0:
                    pairs = rt.overlap(ft)
                else:
                    m = Matrix.Translation(pivot) @ Matrix.Rotation(radians(deg), 4, axis.upper()) \
                        @ Matrix.Translation(-pivot)
                    pairs = tree(moved((rv, rf), m)).overlap(ft)
                if axis:        # 細軸穿過軸承座不算（面的編號轉動前後一樣，用沒轉的頂點量）
                    pairs = [q for q in pairs if not is_axle(rf[q[0]], rv, pivot, axis)]
                n = len(pairs)
                worst = max(worst, n)
                if n and deg == 0:
                    fail("會轉的和不轉的部分相交 %d 處（%s）" % (n, tag))
                    break
            if worst and not any("會轉的和不轉的部分相交" in e for e in errs):
                fail("轉動時會轉的部分撞到不轉的部分（%s）" % tag)
        # 得分那一下：不轉的部分動到最大的姿勢（只提醒，不算失敗）
        if ft is not None and anim.get("trigger") in TRIGGERS:
            axis = anim.get("run")
            pivot = spin_pivot(rv, axis)
            for m in trigger_poses(anim.get("trigger")):
                pose = tree(moved((fv, ff), m))
                if any(touch(pose, nb) for nb in nbs):
                    warn("得分動作（%s）最大時，不轉的部分碰到隔壁的齒" % anim.get("trigger"))
                if rt is not None:
                    pairs = rt.overlap(pose)
                    if axis:
                        pairs = [q for q in pairs if not is_axle(rf[q[0]], rv, pivot, axis)]
                    if pairs:
                        warn("得分動作（%s）最大時，不轉的部分碰到自己會轉的部分" % anim.get("trigger"))
    return errs, note, warns


def check_badge(name):
    errs = []
    mb = MB()
    P.BADGE_BUILD[name](mb)
    verts, faces = geo(mb)
    mb.bm.free()
    if not verts:
        return ["沒有模型"], ""
    reach = max(hypot(v.x, v.y) for v in verts)
    zlo, zhi = min(v.z for v in verts), max(v.z for v in verts)
    note = "z %.3f～%.3f、半徑 %.3f、%d 面" % (zlo, zhi, reach, len(faces))
    if reach > BADGE_R + EPS:
        errs.append("超出半徑 %.3f（%.3f）" % (BADGE_R, reach))
    if zlo < -EPS or zhi > BADGE_Z + EPS:
        errs.append("高度超出 0～%.2f（%.3f～%.3f）" % (BADGE_Z, zlo, zhi))
    # 放在格子右下角時，周圍四格都是齒輪也不能碰到
    bt = tree(moved((verts, faces), Matrix.Translation((BADGE_AT[0], BADGE_AT[1], 0.0))))
    for phase in (0.0, HALF_TOOTH):
        for dx, dy in ((0, 0), (1, 0), (0, -1), (1, -1)):
            ph = phase if (dx + dy) % 2 == 0 else HALF_TOOTH - phase
            if touch(bt, neighbour(dx, dy, ph)):
                msg = "碰到旁邊的齒輪"
                if msg not in errs:
                    errs.append(msg)
    return errs, note


def run_check():
    bad = 0
    print("---- 零件 ----")
    for kind in P.PART_BUILD:
        errs, note, warns = check_part(kind)
        anim = P.PART_ANIM.get(kind, {})
        if errs:
            bad += 1
            print("FAIL  %-12s %s" % (kind, "；".join(errs)))
        else:
            print("OK    %-12s %s、run=%s trigger=%s" % (kind, note, anim.get("run"), anim.get("trigger")))
        for w in warns:
            print("WARN  %-12s %s" % (kind, w))
    missing = [k for line in SHEET for k in line if k not in P.PART_BUILD]
    if missing or len(P.PART_BUILD) != 15:
        bad += 1
        print("FAIL  零件應該是 15 種，現在 %d 種；總覽圖缺 %s" % (len(P.PART_BUILD), missing))
    print("---- 變體標記 ----")
    badges = getattr(P, "BADGE_BUILD", {})
    for name in ("brass", "polished", "magnet", "tuned"):
        if name not in badges:
            bad += 1
            print("FAIL  %-12s BADGE_BUILD 沒有這個標記" % name)
            continue
        errs, note = check_badge(name)
        if errs:
            bad += 1
            print("FAIL  %-12s %s" % (name, "；".join(errs)))
        else:
            print("OK    %-12s %s" % (name, note))
    print("PARTS %s" % ("OK" if bad == 0 else "FAIL"))
    return bad == 0


# ---------------------------------------------------------------- 算圖
M = {}


def cell(r, c):
    return (c - 2.0, 1.0 - r, 0.10)


def make_materials():
    s = L.surface
    # 面板的底板、插座和鉚釘：和 build_lookdev.py 的一樣
    M["panel_floor"] = s("M_PanelFloor", (0.013, 0.013, 0.014), rough=0.85, rust=0.25, rust_a=(0.025, 0.01, 0.005),
                         rust_b=(0.06, 0.022, 0.009), grime=0.9, wear=0.5, wear_col=(0.2, 0.19, 0.17), wear_rough=0.5,
                         wear_metal=0.7, scale=1.6, var=0.5, bump=0.3, ao_dist=0.3, spots=0.3, grain=0.3)
    M["peg"] = s("M_Peg", (0.1, 0.095, 0.09), rough=0.5, metal=0.6, rust=0.3, grime=0.8, wear=0.8,
                 wear_col=(0.45, 0.44, 0.42), wear_rough=0.3, scale=4.0, bump=0.2, ao_dist=0.2)
    M["steel_room"] = s("M_SteelRoom", (0.3, 0.3, 0.31), rough=0.45, metal=0.7, rust=0.25, grime=0.8, wear=0.7,
                        wear_col=(0.75, 0.75, 0.78), wear_rough=0.25, scale=2.0, bump=0.2, ao_dist=0.25)
    M["dark"] = L.plain("M_Dark", (0.012, 0.012, 0.014), rough=0.8)
    P.make_materials(M)


def build_board():
    cols, rows = len(SHEET[0]), len(SHEET)
    mb = MB()
    mb.use(M["panel_floor"]).box((0, 0, 0.05), (cols + 1.2, rows + 1.2, 0.10))
    mb.use(M["peg"])
    for k in range(cols + 1):
        mb.box((k - cols / 2, 0, 0.104), (0.03, rows, 0.008))
    for k in range(rows + 1):
        mb.box((0, k - rows / 2, 0.104), (cols, 0.03, 0.008))
    mb.use(M["steel_room"])
    for kx in range(1, cols):
        for ky in range(1, rows):
            mb.rivet((kx - cols / 2, ky - rows / 2, 0.10), 0.03)
    for r in range(rows):
        for c in range(cols):
            x, y, _ = cell(r, c)
            mb.use(M["peg"]).cyl((x, y, 0.10), (x, y, 0.118), 0.11, segs=20)
            mb.use(M["dark"]).cyl((x, y, 0.118), (x, y, 0.121), 0.062, segs=16)
    mb.obj("Board")


def build_sheet():
    for r, line in enumerate(SHEET):
        for c, kind in enumerate(line):
            phase = HALF_TOOTH if (r + c) % 2 == 1 else 0.0
            rot, fix = MB(), MB()
            P.PART_BUILD[kind](rot, fix, phase)
            for mb, tag in ((fix, ""), (rot, "_rotor")):
                if len(mb.bm.verts):
                    mb.obj("Part_" + kind + tag, loc=cell(r, c), hull=M["outline"])
    for (r, c), name in SHEET_BADGE.items():
        mb = MB()
        P.BADGE_BUILD[name](mb)
        x, y, z = cell(r, c)
        mb.obj("Badge_%s_%d%d" % (name, r, c), loc=(x + BADGE_AT[0], y + BADGE_AT[1], z), hull=M["outline"])


def setup_render():
    sc = bpy.context.scene
    sc.render.engine = 'CYCLES'
    sc.render.resolution_percentage = 100
    sc.cycles.samples = 40 if QUICK else 200
    sc.cycles.use_denoising = True
    sc.cycles.max_bounces = 6
    sc.cycles.diffuse_bounces = 3
    sc.cycles.transparent_max_bounces = 8
    sc.render.image_settings.file_format = 'PNG'
    sc.render.image_settings.color_mode = 'RGB'
    try:
        prefs = bpy.context.preferences.addons['cycles'].preferences
        for kind in ('OPTIX', 'CUDA'):
            try:
                prefs.compute_device_type = kind
                prefs.get_devices()
                if any(d.type == kind for d in prefs.devices):
                    for d in prefs.devices:
                        d.use = d.type == kind
                    sc.cycles.device = 'GPU'
                    print("render device:", kind)
                    break
            except Exception as e:          # noqa: BLE001
                print("device", kind, "not usable:", e)
    except Exception as e:                  # noqa: BLE001
        print("gpu setup skipped:", e)
    sc.view_settings.view_transform = 'Standard'
    sc.view_settings.exposure = 0.0
    world = bpy.data.worlds.new("World")
    world.use_nodes = True
    sc.world = world
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.003, 0.004, 0.007, 1.0)


def build_lights():
    """和定裝畫面的主燈、補光一樣（build_lookdev.py 的 base 光層）。"""
    key = L.make_light("Key", 'SPOT', (0.0, 4.9, 8.2), (-0.3, -0.5, 0.2), (1.0, 0.84, 0.62),
                       spot_size=radians(72.0), spot_blend=0.45, shadow_soft_size=0.7)
    key.energy = 18500.0
    fill = L.make_light("Fill", 'AREA', (0.0, 2.0, 12.0), (0.0, -1.0, 0.0), (0.55, 0.66, 1.0), size=10.0)
    fill.energy = 110.0


def load(path):
    import numpy as np
    img = bpy.data.images.load(path, check_existing=False)
    w, h = img.size
    a = np.array(img.pixels[:], dtype=np.float32).reshape(h, w, 4)[:, :, :3].copy()
    bpy.data.images.remove(img)
    return a


def save(a, path):
    import numpy as np
    h, w = a.shape[:2]
    rgba = np.ones((h, w, 4), dtype=np.float32)
    rgba[:, :, :3] = np.clip(a, 0.0, 1.0)
    out = bpy.data.images.new("out", w, h, alpha=False)
    out.pixels = rgba.reshape(-1).tolist()
    out.filepath_raw = path
    out.file_format = 'PNG'
    out.save()
    bpy.data.images.remove(out)


def render(path, w, h):
    """算一張圖，再套上和定裝畫面一樣的調色（暗部壓一點）。"""
    import numpy as np
    sc = bpy.context.scene
    sc.render.resolution_x, sc.render.resolution_y = w, h
    sc.render.filepath = path
    bpy.ops.render.render(write_still=True)
    a = np.clip(load(path), 0.0, 1.0) ** 1.22
    save(a, path)
    return a


def run_render():
    import numpy as np
    L.init_scene()
    setup_render()
    make_materials()
    build_board()
    build_sheet()
    build_lights()
    dist = 12.95                                    # 和遊戲的鏡頭差不多遠，邊上的零件才有一樣的透視偏移
    vfov = math.degrees(2.0 * atan((SHEET_H / CELL_PX) * 0.5 / dist))
    L.make_camera((0.0, 0.0, 0.1 + dist), (0.0, 0.0, 0.1), vfov)
    render(os.path.join(OUT, "part_sheet.png"), SHEET_W, SHEET_H)
    k = SMALL_PX / CELL_PX
    small = render(os.path.join(OUT, "part_sheet_small.png"), round(SHEET_W * k), round(SHEET_H * k))
    save(np.repeat(np.repeat(small, 4, axis=0), 4, axis=1), os.path.join(OUT, "part_sheet_small_x4.png"))
    print("sheet done")


def main():
    do_check = "--render" not in ARGS
    do_render = "--check" not in ARGS
    if do_check:
        L.init_scene()
        if not P.M:
            P.make_materials()
        run_check()
    if do_render:
        run_render()


if __name__ == "__main__":
    main()
