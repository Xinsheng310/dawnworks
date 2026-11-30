# -*- coding: utf-8 -*-
"""
Clock Shift 定裝畫面：新的機房背景加上重做的零件，用 Cycles 分光層算圖，再照遊戲的方式疊起來。

執行：
  D:\\Blender\\blender.exe -b --factory-startup --python art/lookdev/build_lookdev.py
  加 `-- --quick`：樣本數降低，快速看構圖。
  加 `-- --save`：另外存一份 .blend 方便打開檢查。

輸出在 build/lookdev/：
  layer_*.png          各光層（1280×720）：base 頂燈、fire 爐火、moon 月光、glow 通電、haze / hazefire 霧氣、mask 零件遮罩
  lookdev_dark.png     點火前（1280×720，加上遊戲的上下黑邊）。零件清晰，背景有顆粒。
  lookdev_ignite.png   點火瞬間
  lookdev_*_allgrain.png   對照用：零件也跟背景一樣有顆粒
  加 `-- --check`：不算圖，只檢查每個零件有沒有超出自己那一格、畫面上有沒有互相疊到。
"""
import bpy
import math
import os
import random
import sys
from math import sin, cos, pi, tau, radians, sqrt
from mathutils import Vector, Matrix

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT_DIR, "art", "parts"))
import ld_lib as L                                  # noqa: E402
from ld_lib import MB, circ, fillet                 # noqa: E402
import gear_profile                                 # noqa: E402
import ld_parts as P                                # noqa: E402

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
QUICK = "--quick" in ARGS
OUT = os.path.join(ROOT_DIR, "build", "lookdev")
os.makedirs(OUT, exist_ok=True)
random.seed(7)

# ---------------------------------------------------------------- 場景常數（Godot 座標）
W, H = 1280, 720                   # 零件用這個解析度；背景會先縮成 640×360 再放大（有顆粒）
CAM_POS = (0.0, 0.9, 13.05)
CAM_LOOK = (0.0, -0.67, 0.0)
CAM_VFOV = 40.0
DESK_Y = -3.75
BW = 0.22                          # 面板外框的寬度
EDGE = 0.08                        # 格子外面多留的一圈底板：最外圈齒輪的齒會伸出格子 0.055，不能碰到外框
FRAME = 2.5 + EDGE + BW            # 面板外框：上、下、右
FRAME_L = 3.5 + EDGE + BW          # 左邊多一道一格寬的滑槽（中心 x = −3），鍋爐的出力齒輪在裡面換排
GEAR_TIP = 0.556                   # 標準齒輪的齒頂半徑（節圓 0.5、12 齒，相鄰兩格剛好咬合）
BODY_FIT = 0.44                    # 不是齒的部分（鈴、發條盒、廢鐵…）只能在 ±0.44 以內，才不會碰到隔壁伸過來的齒
BX = -0.7                          # 鍋爐和它旁邊的管線整組往左移，讓出滑槽的位置
BOILER = (-6.05 + BX, 0.6)         # 鍋爐中心的 x、z
BOILER_R = 2.2
SIDE_DEG = 35.0
KEY_CONE = 72.0                    # 主燈的光圈角度
KEY_BLEND = 0.45
HAZE = 0.03                        # 空氣裡霧氣的濃度
HAZE_MIX = 1.0                     # 霧氣那一層疊上去的強度
HAZE_STAGE_CUT = 0.85              # 霧氣在面板格子上要淡多少                    # 霧氣那一層疊上去的強度
DIRX, DIRZ = cos(radians(SIDE_DEG)), sin(radians(SIDE_DEG))
NRMX, NRMZ = -sin(radians(SIDE_DEG)), cos(radians(SIDE_DEG))
CLOCK_T, CLOCK_Y, CLOCK_R = 2.1, 1.0, 2.6
HAND_Y = DESK_Y + 0.585
HAND_Z = 1.3
HAND_TILT = radians(-24.0)

SPLIT_HANDS = False      # 匯出給遊戲時設成 True：時鐘的指針另外做成會轉的物件，這裡就不做
M = {}          # 材質
EMIT = {}       # 會發光的材質的強度
LIGHTS = {}


def cell(r, c):
    return (c - 2.0, 2.0 - r, 0.10)


# ---------------------------------------------------------------- 材質
def make_materials():
    s = L.surface
    # 機房
    M["concrete"] = s("M_Concrete", (0.095, 0.09, 0.084), rough=0.9, rust=0.3, rust_a=(0.035, 0.03, 0.025),
                      rust_b=(0.075, 0.06, 0.045), grime=0.9, wear=0.25,
                      wear_col=(0.26, 0.25, 0.23), wear_rough=0.85, wear_metal=0.0, scale=0.45, var=0.5,
                      bump=0.3, ao_dist=1.4, streak=0.95, edge_r=0.04, grain=0.3)
    M["panel"] = s("M_PanelPaint", (0.022, 0.04, 0.034), rough=0.55, rust=0.35, rust_a=(0.03, 0.012, 0.006), rust_b=(0.085, 0.03, 0.011), grime=0.95, wear=0.9,
                   wear_col=(0.3, 0.3, 0.28), wear_rough=0.4, wear_metal=0.8, scale=1.4, var=0.4,
                   bump=0.4, ao_dist=0.35, spots=0.5, grain=0.4)
    M["panel_floor"] = s("M_PanelFloor", (0.013, 0.013, 0.014), rough=0.85, rust=0.25, rust_a=(0.025, 0.01, 0.005), rust_b=(0.06, 0.022, 0.009), grime=0.9, wear=0.5,
                         wear_col=(0.2, 0.19, 0.17), wear_rough=0.5, wear_metal=0.7, scale=1.6, var=0.5,
                         bump=0.3, ao_dist=0.3, spots=0.3, grain=0.3)
    M["peg"] = s("M_Peg", (0.1, 0.095, 0.09), rough=0.5, metal=0.6, rust=0.3, grime=0.8, wear=0.8,
                 wear_col=(0.45, 0.44, 0.42), wear_rough=0.3, scale=4.0, bump=0.2, ao_dist=0.2)
    M["iron"] = s("M_Iron", (0.085, 0.075, 0.068), rough=0.62, metal=0.35, rust=0.5, grime=0.8, wear=0.7,
                  wear_col=(0.42, 0.40, 0.37), wear_rough=0.35, scale=1.0, var=0.35, bump=0.35, ao_dist=0.45, spots=0.4)
    M["boiler"] = s("M_Boiler", (0.085, 0.066, 0.055), rough=0.6, metal=0.3, rust=0.52, rust_b=(0.2, 0.072, 0.028),
                    grime=0.85, wear=0.6,
                    wear_col=(0.45, 0.38, 0.3), wear_rough=0.35, scale=0.55, var=0.45, bump=0.5, ao_dist=0.5,
                    streak=0.5, spots=0.5, grain=0.45)
    M["copper"] = s("M_Copper", (0.42, 0.17, 0.075), rough=0.42, metal=0.75, rust=0.35,
                    rust_a=(0.05, 0.17, 0.13), rust_b=(0.16, 0.34, 0.26), grime=0.8, wear=0.6,
                    wear_col=(0.85, 0.48, 0.3), wear_rough=0.25, scale=1.3, var=0.3, bump=0.2, ao_dist=0.35)
    M["steel_room"] = s("M_SteelRoom", (0.3, 0.3, 0.31), rough=0.45, metal=0.7, rust=0.25, grime=0.8, wear=0.7,
                        wear_col=(0.75, 0.75, 0.78), wear_rough=0.25, scale=2.0, bump=0.2, ao_dist=0.25)
    M["wood"] = s("M_Wood", (0.055, 0.03, 0.016), rough=0.7, rust=0.35, rust_a=(0.02, 0.014, 0.01),
                  rust_b=(0.05, 0.03, 0.018), grime=0.85, wear=0.75, wear_col=(0.2, 0.12, 0.06), wear_rough=0.6,
                  wear_metal=0.0, scale=1.0, stretch=(0.35, 9.0, 9.0), var=0.5, bump=0.5, ao_dist=0.4, edge_r=0.03)
    M["enamel"] = s("M_Enamel", (0.03, 0.10, 0.07), rough=0.35, rust=0.3, grime=0.6, wear=0.8,
                    wear_col=(0.3, 0.28, 0.25), wear_rough=0.4, wear_metal=0.6, scale=2.0, bump=0.15)
    M["red"] = s("M_RedPaint", (0.38, 0.035, 0.02), rough=0.5, rust=0.3, grime=0.7, wear=0.85,
                 wear_col=(0.4, 0.37, 0.33), wear_rough=0.4, wear_metal=0.7, scale=2.5, bump=0.2, ao_dist=0.2)
    M["paper"] = s("M_Paper", (0.52, 0.42, 0.26), rough=0.9, rust=0.25, rust_a=(0.2, 0.13, 0.06),
                   rust_b=(0.3, 0.2, 0.1), grime=0.5, wear=0.0, scale=2.0, var=0.2, bump=0.1)
    M["dial"] = L.plain("M_Dial", (0.62, 0.56, 0.42), rough=0.5)
    M["dark"] = L.plain("M_Dark", (0.012, 0.012, 0.014), rough=0.8)
    P.make_materials(M)          # 零件用的材質在 ld_parts.py
    # 會發光的
    M["bulb"], EMIT["bulb"] = L.emissive("M_Emit_Lamp", (1.0, 0.72, 0.36), (1.0, 0.9, 0.62), scale=3.0)
    M["fire"], EMIT["fire"] = L.emissive("M_Emit_Fire", (0.28, 0.008, 0.0), (1.0, 0.11, 0.0), scale=6.0, lo=0.3, hi=0.75)
    M["glass"], EMIT["glass"] = L.emissive("M_Glass", (0.10, 0.17, 0.3), (0.34, 0.47, 0.68), scale=0.8, lo=0.25, hi=0.8)


# ---------------------------------------------------------------- 機房
def build_walls():
    mb = MB().use(M["concrete"])
    mb.box((-5.35, 0.5, -0.3), (23.3, 20, 0.6))           # 正面的牆（只到右邊牆角）
    mb.box((-9.9, 0.5, 7), (0.6, 20, 15))                 # 左牆
    mb.box((0, 7.3, 7), (34, 0.6, 15))                    # 天花板
    mb.box((0, -8.0, 7), (34, 0.6, 15))                   # 地板
    # 牆上一條一條的模板接縫
    for y in (-2.0, 1.35, 4.75):
        mb.box((-5.5, y, 0.0), (23, 0.035, 0.03))
    mb.obj("Wall")

    # 右邊斜出去的牆，上面有一個圓窗
    base = Matrix(((DIRX, 0, NRMX, 6.0), (0, 1, 0, 0), (DIRZ, 0, NRMZ, 0.0), (0, 0, 0, 1)))
    mb = MB().use(M["concrete"]).at(base=base)
    wall = [(-0.2, -8.3), (13, -8.3), (13, 7.6), (-0.2, 7.6)]
    mb.prism([wall, circ(CLOCK_T, CLOCK_Y, 2.75, 48)], -0.6, 0.0)
    mb.use(M["iron"])
    mb.prism([circ(CLOCK_T, CLOCK_Y, 2.98, 48), circ(CLOCK_T, CLOCK_Y, 2.7, 48)], -0.05, 0.14)
    for i in range(12):
        a = tau * i / 12 + 0.26
        mb.rivet((CLOCK_T + 2.84 * cos(a), CLOCK_Y + 2.84 * sin(a), 0.14), 0.05)
    mb.obj("SideWall")

    # 鐘面（從鐘塔裡面看到的是背面）：會透光的玻璃，前面是鐵框、刻度、指針
    mb = MB().use(M["glass"]).at(base=base)
    mb.prism([circ(CLOCK_T, CLOCK_Y, 3.3, 48)], -0.95, -0.9)
    glass = mb.obj("ClockGlass")
    glass.visible_shadow = False
    mb = MB().use(M["dark"]).at(base=base)
    mb.prism([circ(CLOCK_T, CLOCK_Y, 2.62, 64), circ(CLOCK_T, CLOCK_Y, 2.44, 64)], -0.86, -0.8)
    mb.prism([circ(CLOCK_T, CLOCK_Y, 1.62, 64), circ(CLOCK_T, CLOCK_Y, 1.56, 64)], -0.86, -0.8)
    for i in range(60):
        a = tau * i / 60
        big = i % 5 == 0
        r0, r1, wd = (1.95, 2.46, 0.11) if big else (2.26, 2.46, 0.035)
        mid = (r0 + r1) * 0.5
        mb.box((CLOCK_T + mid * cos(a), CLOCK_Y + mid * sin(a), -0.83), (r1 - r0, wd, 0.05), rz=a)
    if not SPLIT_HANDS:
        for ang, ln, wd in ((radians(118), 1.5, 0.16), (radians(38), 2.2, 0.11)):      # 時針、分針
            mb.box((CLOCK_T + ln * 0.42 * cos(ang), CLOCK_Y + ln * 0.42 * sin(ang), -0.76), (ln, wd, 0.04), rz=ang)
        mb.cyl((CLOCK_T, CLOCK_Y, -0.8), (CLOCK_T, CLOCK_Y, -0.7), 0.2)
    mb.obj("ClockFace")


def build_panel():
    mb = MB()
    wide, mid = FRAME + FRAME_L, (FRAME - FRAME_L) * 0.5
    inner = 2.5 + EDGE
    mb.use(M["panel_floor"]).box((mid, 0, 0.05), (wide, FRAME * 2, 0.10))
    # 外框
    mb.use(M["panel"])
    mb.box((mid, inner + BW / 2, 0.15), (wide, BW, 0.10))
    mb.box((mid, -inner - BW / 2, 0.15), (wide, BW, 0.10))
    mb.box((inner + BW / 2, 0, 0.15), (BW, inner * 2, 0.10))
    mb.box((-inner - 1.0 - BW / 2, 0, 0.15), (BW, inner * 2, 0.10))
    # 格線：只是底板上淺淺的線。齒輪的齒要跨過格線和隔壁咬合，所以格線不能凸出來。
    mb.use(M["peg"])
    for k in (-2.5, -1.5, -0.5, 0.5, 1.5, 2.5):
        mb.box((k, 0, 0.104), (0.03, 5.0, 0.008))
    for k in (-2.5, -1.5, -0.5, 0.5, 1.5, 2.5):
        mb.box((0, k, 0.104), (5.0, 0.03, 0.008))
    for x in (-3.5, ):                                     # 滑槽的外側邊線
        mb.box((x, 0, 0.104), (0.03, 5.0, 0.008))
    # 螺栓和鉚釘
    mb.use(M["steel_room"])
    for x in (-inner - 1.0 - BW / 2, inner + BW / 2):
        for y in (-inner - BW / 2, inner + BW / 2):
            mb.bolt((x, y, 0.20), 0.075, 0.06)
    for k in (-2.0, -1.0, 0.0, 1.0, 2.0):
        mb.rivet((k, inner + BW / 2, 0.20), 0.04).rivet((k, -inner - BW / 2, 0.20), 0.04)
        mb.rivet((inner + BW / 2, k, 0.20), 0.04).rivet((-inner - 1.0 - BW / 2, k, 0.20), 0.04)
    for x in (-1.5, -0.5, 0.5, 1.5):                       # 格線交叉的地方一顆小鉚釘（離齒輪最遠的位置）
        for y in (-1.5, -0.5, 0.5, 1.5):
            mb.rivet((x, y, 0.10), 0.03)
    # 空格的插座：一個平的圓環，不凸出來（不會拖出長影子）
    for r in range(5):
        for c in range(5):
            x, y, _ = cell(r, c)
            mb.use(M["peg"]).cyl((x, y, 0.10), (x, y, 0.118), 0.11, segs=20)
            mb.use(M["dark"]).cyl((x, y, 0.118), (x, y, 0.121), 0.062, segs=16)
    mb.obj("Panel")

    # 把面板固定在牆上的四個托架
    mb = MB().use(M["iron"])
    for sx in (-1, 1):
        for sy in (-1, 1):
            x = FRAME + 0.08 if sx > 0 else -FRAME_L - 0.08
            mb.box((x, sy * 2.0, 0.09), (0.16, 0.44, 0.18))
            mb.use(M["steel_room"]).bolt((x, sy * 2.0, 0.18), 0.05, 0.05).use(M["iron"])
    mb.obj("PanelBrackets")


def build_boiler():
    bx, bz = BOILER
    R = BOILER_R
    mb = MB().use(M["boiler"]).at((bx, 0, bz))
    mb.lathe([(R, -8.0), (R, 1.3), (R - 0.07, 1.72), (R - 0.33, 2.16), (R - 0.82, 2.5), (0.8, 2.7), (0.62, 2.74)], 56)
    # 煙囪
    mb.cyl((0, 2.6, 0), (0, 8.0, 0), 0.6, segs=32)
    mb.use(M["iron"])
    mb.cyl((0, 2.78, 0), (0, 2.96, 0), 0.8, segs=32)
    mb.cyl((0, 4.3, 0), (0, 4.44, 0), 0.68, segs=32)
    for i in range(10):
        a = tau * i / 10
        mb.bolt((0.7 * cos(a), 2.96, 0.7 * sin(a)), 0.05, 0.06, axis=(0, 1, 0))
    # 箍環和鉚釘
    for y in (1.18, -0.75, -2.7):
        mb.use(M["iron"]).lathe([(R, y - 0.14), (R + 0.07, y - 0.14), (R + 0.07, y + 0.14), (R, y + 0.14)], 56)
        mb.use(M["steel_room"])
        for i in range(36):
            a = tau * i / 36
            mb.rivet(((R + 0.07) * cos(a), y, (R + 0.07) * sin(a)), 0.062, axis=(cos(a), 0, sin(a)))
    # 圓頂上的一圈鉚釘
    for i in range(28):
        a = tau * i / 28
        mb.rivet(((R - 0.2) * cos(a), 1.95, (R - 0.2) * sin(a)), 0.055, axis=(cos(a), 0.6, sin(a)))
    mb.obj("Boiler")

    def face(theta_deg, y):
        """鍋爐表面上朝外的局部座標：x 沿著表面、y 往上、z 朝外。"""
        th = radians(theta_deg)
        return dict(loc=(bx + R * sin(th), y, bz + R * cos(th)), rot_y=th)

    # 爐門：拱形鐵框、鐵柵、後面是火
    mb = MB().at(**face(40, -2.3))
    outer = [(-0.8, -0.72), (0.8, -0.72)] + circ(0, 0.25, 0.8, 14, 0, pi)
    inner = [(-0.55, -0.46), (0.55, -0.46)] + circ(0, 0.2, 0.55, 14, 0, pi)
    mb.use(M["iron"]).prism([outer, inner], -0.22, 0.15)
    mb.use(M["fire"]).box((0, 0.05, 0.03), (1.3, 1.5, 0.02))
    mb.use(M["part_iron"])
    for x in (-0.37, -0.185, 0.0, 0.185, 0.37):
        top = 0.2 + sqrt(0.55 ** 2 - x ** 2)
        mb.cyl((x, -0.46, 0.09), (x, top, 0.09), 0.045, segs=10)
    mb.box((0, -0.05, 0.09), (1.1, 0.07, 0.05))
    mb.use(M["steel_room"])
    for y in (-0.38, 0.32):
        mb.cyl((-0.84, y - 0.17, 0.14), (-0.84, y + 0.17, 0.14), 0.075, segs=12)
        mb.box((-0.66, y, 0.16), (0.3, 0.11, 0.03))
    mb.box((0.78, -0.05, 0.19), (0.34, 0.12, 0.06))
    mb.cyl((0.9, -0.05, 0.2), (0.9, -0.05, 0.42), 0.04, segs=10)
    mb.sphere((0.9, -0.05, 0.44), 0.07)
    for a in (0.5, 1.05, 1.57, 2.1, 2.65):
        mb.rivet((0.675 * cos(a), 0.225 + 0.675 * sin(a), 0.15), 0.045)
    for x in (-0.68, 0.68):
        mb.rivet((x, -0.6, 0.15), 0.045)
    mb.use(M["iron"]).box((0, -0.86, 0.12), (1.5, 0.12, 0.34))            # 爐門下的灰盤
    mb.obj("BoilerDoor")

    # 壓力錶
    mb = MB().at(**face(42, 0.3))
    mb.use(M["iron"]).cyl((0, 0, -0.1), (0, 0, 0.1), 0.2, segs=16)
    mb.use(M["copper"]).cyl((0, 0, 0.08), (0, 0, 0.3), 0.43, segs=32)
    mb.prism([circ(0, 0, 0.47, 32), circ(0, 0, 0.36, 32)], 0.26, 0.37)
    mb.use(M["dial"]).cyl((0, 0, 0.3), (0, 0, 0.31), 0.37, segs=32)
    mb.use(M["dark"])
    for i in range(9):
        a = radians(-45 + 270 * i / 8) + pi / 2 + radians(45) - radians(90)
        a = radians(225 - 270 * i / 8)
        mb.box((0.29 * cos(a), 0.29 * sin(a), 0.315), (0.08, 0.03, 0.01), rz=a)
    mb.box((0.07, 0.09, 0.32), (0.36, 0.035, 0.012), rz=radians(52))
    mb.cyl((0, 0, 0.31), (0, 0, 0.335), 0.05, segs=10)
    mb.obj("Gauge")

    # 補過的鐵板
    mb = MB().at(**face(14, -1.3))
    mb.use(M["iron"]).box((0, 0, -0.02), (1.15, 0.8, 0.14))
    mb.use(M["steel_room"])
    for sx in (-1, 0, 1):
        for sy in (-1, 1):
            mb.rivet((sx * 0.47, sy * 0.3, 0.05), 0.055)
    mb.obj("BoilerPatch")
    # 直的接縫
    mb = MB().at(**face(72, -0.8))
    mb.use(M["iron"]).box((0, 0, 0.0), (0.3, 3.6, 0.08))
    mb.use(M["steel_room"])
    for k in range(10):
        mb.rivet((0, -1.6 + k * 0.36, 0.04), 0.05)
    mb.obj("BoilerSeam")


def build_pipes():
    def flange(mb, p, axis, r, t=0.07):
        p, ax = Vector(p), Vector(axis).normalized()
        mb.cyl(p - ax * t, p + ax * t, r, segs=16)

    # 主蒸汽管：從鍋爐頂出來，沿著牆走到面板左下角
    mb = MB().use(M["copper"])
    px = -4.3                                                         # 主蒸汽管的 x（在鍋爐和面板中間）
    path = [(-4.55 + BX, 1.6, 1.3), (-4.55 + BX, 3.05, 1.3), (px, 3.05, 0.3), (px, -2.3, 0.3), (-4.05, -2.3, 0.3)]
    mb.tube(fillet(path, 0.22), 0.12, segs=14)
    mb.use(M["iron"])
    for p, ax in (((-4.55 + BX, 2.2, 1.3), (0, 1, 0)), ((px, 2.3, 0.3), (0, 1, 0)), ((px, -0.3, 0.3), (0, 1, 0)),
                  ((px, -1.5, 0.3), (0, 1, 0))):
        flange(mb, p, ax, 0.2)
    mb.box((-FRAME_L - 0.1, -2.3, 0.25), (0.2, 0.4, 0.4))                    # 接到面板的接頭盒（貼著外框左邊）
    for y in (1.6, -1.0):                                             # 管夾
        mb.box((px, y, 0.12), (0.34, 0.1, 0.24))
    mb.obj("SteamPipe")

    # 紅色的閥門手輪
    mb = MB().at((px, 0.75, 0.3))
    mb.use(M["iron"]).cyl((0, 0, 0), (0, 0, 0.3), 0.05, segs=10)
    mb.box((0, 0, 0.0), (0.3, 0.3, 0.3))
    mb.use(M["red"])
    mb.tube([(0.22 * cos(tau * i / 24), 0.22 * sin(tau * i / 24), 0.3) for i in range(24)], 0.032, segs=8, closed=True)
    for i in range(3):
        a = tau * i / 3 + 0.4
        mb.cyl((-0.22 * cos(a), -0.22 * sin(a), 0.3), (0.22 * cos(a), 0.22 * sin(a), 0.3), 0.022, segs=8)
    mb.cyl((0, 0, 0.27), (0, 0, 0.34), 0.07, segs=12)
    mb.obj("Valve")

    # 牆上的橫管和細管
    mb = MB().use(M["iron"])
    mb.tube(fillet([(-4.6, 3.62, 0.22), (5.35, 3.62, 0.22), (5.35, -8, 0.22)], 0.3), 0.1, segs=12)
    for x in (-2.5, 2.5):
        mb.box((x, 3.62, 0.1), (0.12, 0.34, 0.2))
        flange(mb, (x + 0.6, 3.62, 0.22), (1, 0, 0), 0.16, 0.05)
    for y in (1.9, -0.4, -2.7):
        mb.box((5.35, y, 0.1), (0.34, 0.12, 0.2))
    mb.use(M["copper"])
    mb.tube(fillet([(-4.6, 3.95, 0.14), (5.75, 3.95, 0.14), (5.75, -8, 0.14)], 0.25), 0.055, segs=10)
    # 鍋爐左後方往上的粗管
    mb.use(M["iron"])
    mb.tube(fillet([(-7.5 + BX, 1.5, 1.9), (-7.5 + BX, 3.4, 1.9), (-8.6 + BX, 3.4, 0.4), (-8.6 + BX, 8, 0.4)], 0.4), 0.2, segs=14)
    flange(mb, (-7.5 + BX, 2.4, 1.9), (0, 1, 0), 0.3)
    flange(mb, (-8.6 + BX, 4.4, 0.4), (0, 1, 0), 0.3)
    mb.obj("WallPipes")


def build_lamp():
    lx, lz = 0.0, 0.8
    mb = MB().at((lx, -0.25, lz))
    mb.use(M["iron"]).tube(fillet([(0, 4.75, -0.8), (0, 4.75, 0), (0, 4.1, 0)], 0.25), 0.055, segs=10)
    mb.box((0, 4.75, -0.76), (0.3, 0.3, 0.08))
    mb.use(M["enamel"]).lathe([(0.07, 4.12), (0.13, 4.02), (0.19, 3.9), (0.5, 3.64), (0.52, 3.58),
                               (0.47, 3.6), (0.16, 3.86), (0.07, 3.98)], 32)
    mb.use(M["iron"]).cyl((0, 3.62, 0), (0, 3.86, 0), 0.2, segs=20)
    mb.use(M["bulb"]).lathe([(0.0, 3.64), (0.17, 3.63), (0.21, 3.45), (0.2, 3.25), (0.13, 3.13), (0.0, 3.1)], 20)
    # 鐵絲罩
    mb.use(M["iron"])
    for i in range(8):
        a = tau * i / 8
        prof = [(0.21, 3.63), (0.265, 3.45), (0.255, 3.22), (0.17, 3.07), (0.0, 3.04)]
        mb.tube([(r * cos(a), y, r * sin(a)) for r, y in prof], 0.014, segs=6)
    for r, y in ((0.265, 3.45), (0.255, 3.22)):
        mb.tube([(r * cos(tau * i / 20), y, r * sin(tau * i / 20)) for i in range(20)], 0.014, segs=6, closed=True)
    mb.obj("Lamp").visible_shadow = False


def build_desk():
    mb = MB().use(M["wood"])
    z = 0.5
    k = 0
    while z < 9.0:
        depth = random.uniform(0.8, 1.05)
        x0 = -4.45 if z < 3.0 else -10.5          # 鍋爐前面那一段桌子比較短
        dy = random.uniform(-0.012, 0.012)
        mb.box(((x0 + 10.5) * 0.5, DESK_Y - 0.13 + dy, z + depth * 0.5), (10.5 - x0, 0.26, depth - 0.035),
               rz=random.uniform(-0.0012, 0.0012))
        z += depth
        k += 1
    mb.box((0, DESK_Y - 0.5, 1.0), (21, 0.5, 0.3))
    # 釘子
    mb.use(M["steel_room"])
    for x in (-3.9, -0.9, 2.3, 5.2):
        for zz in (0.85, 1.85, 2.8, 3.75):
            mb.rivet((x + random.uniform(-0.05, 0.05), DESK_Y + 0.0, zz + random.uniform(-0.1, 0.1)), 0.04, axis=(0, 1, 0))
    mb.obj("Desk")

    # 油壺
    mb = MB().at((5.15, DESK_Y, 2.2), rot_y=radians(25))
    mb.use(M["red"]).lathe([(0.0, 0.0), (0.33, 0.0), (0.34, 0.05), (0.34, 0.5), (0.3, 0.56), (0.09, 0.78), (0.07, 0.86), (0.0, 0.86)], 24)
    mb.use(M["brass_room"]).cyl((0, 0.84, 0), (0, 0.92, 0), 0.09, segs=14)
    mb.tube(fillet([(0, 0.9, 0), (0, 1.05, 0), (-0.75, 1.32, 0)], 0.1), 0.028, segs=8)
    mb.use(M["iron"]).tube(fillet([(0.33, 0.48, 0), (0.58, 0.48, 0), (0.58, 0.1, 0), (0.33, 0.1, 0)], 0.08), 0.03, segs=8)
    mb.obj("OilCan")

    # 扳手
    mb = MB().at((6.55, DESK_Y + 0.0, 1.55), rot_y=radians(-18), rot_x=-pi / 2)
    head = circ(0, 0, 0.26, 16, radians(35), radians(325))
    jaw = [(0.12, -0.1), (0.3, -0.1)][::-1]
    shape = head + [(0.31, -0.11), (0.1, -0.11), (0.1, 0.11), (0.31, 0.11)]
    mb.use(M["steel_room"]).prism([shape], 0.0, 0.07)
    mb.box((-0.95, 0, 0.035), (1.5, 0.15, 0.06))
    mb.prism([circ(-1.78, 0, 0.19, 16), circ(-1.78, 0, 0.1, 6)], 0.0, 0.07)
    mb.obj("Wrench")

    # 牆上的配電箱和值班表
    mb = MB().use(M["iron"])
    mb.box((4.45, 0.75, 0.16), (0.9, 1.2, 0.32))
    mb.use(M["panel"]).box((4.45, 0.75, 0.33), (0.78, 1.08, 0.03))
    mb.use(M["steel_room"]).cyl((4.86, 0.9, 0.2), (5.1, 0.9, 0.2), 0.04, segs=8)
    mb.cyl((5.08, 0.9, 0.2), (5.08, 1.3, 0.38), 0.035, segs=8).sphere((5.08, 1.3, 0.38), 0.07)
    for sx in (-1, 1):
        for sy in (-1, 1):
            mb.rivet((4.45 + sx * 0.32, 0.75 + sy * 0.46, 0.345), 0.035)
    mb.use(M["iron"]).tube([(4.45, 1.35, 0.14), (4.45, 3.62, 0.14)], 0.045, segs=8)
    mb.use(M["wood"]).box((4.4, -1.35, 0.03), (0.86, 1.1, 0.05), rz=radians(-3))
    mb.use(M["paper"]).box((4.4, -1.4, 0.06), (0.72, 0.92, 0.012), rz=radians(-3))
    mb.box((4.43, -1.44, 0.07), (0.7, 0.9, 0.01), rz=radians(2))
    mb.use(M["steel_room"]).box((4.42, -0.88, 0.08), (0.3, 0.1, 0.05), rz=radians(-3))
    mb.obj("WallProps")


# ---------------------------------------------------------------- 零件
PARTS = []      # (物件, 是否通電)


def add_part(kind, loc, rz=0.0, rx=0.0, scale=1.0, powered=False, phase=0.0, **kw):
    """放一個零件。會轉的部分和不轉的部分各是一個物件，回傳這幾個物件。"""
    rot, fix = MB(), MB()
    P.PART_BUILD[kind](rot, fix, phase, **kw)
    made = []
    for mb, tag in ((fix, ""), (rot, "_rotor")):
        if len(mb.bm.verts) == 0:
            continue
        ob = mb.obj("Part_" + kind + tag, loc=loc, rot=(rx, 0.0, rz), scale=scale, hull=M["outline"])
        ob["powered"] = powered
        PARTS.append(ob)
        made.append(ob)
    return made


def build_parts():
    def phase(r, c):
        """相鄰兩格的齒輪相位差半齒（15 度），齒才會剛好卡進對面的齒縫。"""
        return radians(15.0) if (r + c) % 2 == 1 else 0.0

    for r, c in ((2, 0), (2, 1), (1, 1), (2, 3), (3, 3)):
        add_part("gear", cell(r, c), phase=phase(r, c), powered=True)
    add_part("shaft", cell(2, 2), phase=phase(2, 2), powered=True)
    add_part("shaft", cell(4, 3), rz=pi / 2, phase=phase(4, 3), powered=True)
    add_part("bell", cell(0, 1), phase=phase(0, 1), powered=True)
    add_part("bell", cell(1, 3), phase=phase(1, 3), powered=True)
    add_part("spring", cell(3, 4), phase=phase(3, 4), powered=True)
    add_part("scrap", cell(4, 0))
    add_part("scrap", cell(0, 4), rz=pi / 2)
    # 鍋爐的出力齒輪：在面板左邊的滑槽裡，和第一欄的零件咬合
    mb = MB()
    mb.use(M["part_iron"]).box((0, 0, 0.06), (0.5, 0.9, 0.1))
    P.part_gear(mb, mb, phase(2, -1), hub="part_iron")
    ob = mb.obj("BoilerOut", loc=(-3.0, 0.0, 0.10), hull=M["outline"])
    ob["powered"] = True
    PARTS.append(ob)
    # 桌上的零件：立起來對著鏡頭，在畫面上和牆上的一樣大
    cam = Vector(CAM_POS)
    s = (cam - Vector((0, HAND_Y, HAND_Z))).length / (cam - Vector((0, 0, 0.1))).length
    kinds = ["gear", "bell", "spring", "shaft"]
    for k, kind in enumerate(kinds):
        x = (k - (len(kinds) - 1) * 0.5) * 1.4
        for ob in add_part(kind, (x, HAND_Y, HAND_Z), rx=HAND_TILT, scale=s):
            ob["hand"] = True


# ---------------------------------------------------------------- 燈
def build_lights():
    mk = L.make_light
    LIGHTS["key"] = mk("Key", 'SPOT', (0.0, 4.9, 8.2), (-0.3, -0.5, 0.2), (1.0, 0.84, 0.62),
                       spot_size=radians(KEY_CONE), spot_blend=KEY_BLEND, shadow_soft_size=0.7)
    LIGHTS["beam"] = mk("Beam", 'SPOT', (0.0, 2.87, 0.8), (0.0, -4.0, 1.5), (1.0, 0.8, 0.5),
                        spot_size=radians(84), spot_blend=0.7, shadow_soft_size=0.12)
    LIGHTS["bulb"] = mk("Bulb", 'POINT', (0.0, 3.18, 0.8), None, (1.0, 0.8, 0.5), shadow_soft_size=0.16)
    LIGHTS["fill"] = mk("Fill", 'AREA', (0.0, 2.0, 12.0), (0.0, -1.0, 0.0), (0.55, 0.66, 1.0), size=10.0)
    th = radians(40)
    fx, fz = BOILER[0] + (BOILER_R + 0.06) * sin(th), BOILER[1] + (BOILER_R + 0.06) * cos(th)
    LIGHTS["fire"] = mk("Fire", 'POINT', (fx, -2.25, fz), None, (1.0, 0.33, 0.04), shadow_soft_size=0.25)
    LIGHTS["spill"] = mk("FireSpill", 'POINT', (fx + 0.9, -1.9, fz + 1.7), None, (1.0, 0.17, 0.01), shadow_soft_size=0.6)
    # 月光從鐘面後面斜斜照進來，落在桌子和面板右下角
    cw = Vector((6.0 + CLOCK_T * DIRX, CLOCK_Y, CLOCK_T * DIRZ))
    aim = Vector((2.2, DESK_Y, 2.6))
    d = (aim - cw).normalized()
    LIGHTS["moon"] = mk("Moon", 'SPOT', tuple(cw - d * 10.0), tuple(aim), (0.38, 0.55, 1.0),
                        spot_size=radians(30), spot_blend=0.4, shadow_soft_size=0.06)


# 每個光層：燈的強度、發光材質的強度、零件通電發光、環境光
LAYERS = {
    "base": dict(lights={"key": 18500.0, "bulb": 70.0, "fill": 110.0}, emit={"bulb": 2.4}, glow=0.0,
                 world=(0.003, 0.004, 0.007)),
    "fire": dict(lights={"fire": 0.0, "spill": 1100.0}, emit={"fire": 1.0}, glow=0.0, world=(0, 0, 0)),
    "moon": dict(lights={"moon": 30000.0}, emit={"glass": 0.13}, glow=0.0, world=(0, 0, 0)),
    "glow": dict(lights={}, emit={}, glow=0.8, world=(0, 0, 0)),
    # 空氣裡的霧：只算光打在霧上的樣子（吊燈的光束、月光的光柱、爐火的紅暈），表面不受光
    "haze": dict(lights={"beam": 4200.0, "moon": 26000.0, "bulb": 70.0}, emit={}, glow=0.0, world=(0, 0, 0)),
    "hazefire": dict(lights={"spill": 380.0}, emit={}, glow=0.0, world=(0, 0, 0)),
}
HAZE_OB = []


def set_layer(name):
    cfg = LAYERS[name]
    for key, light in LIGHTS.items():
        light.energy = cfg["lights"].get(key, 0.0)
    for key, sock in EMIT.items():
        sock.default_value = cfg["emit"].get(key, 0.0)
    for val in L.GLOW_VALUES:
        val.outputs[0].default_value = cfg["glow"]
    for ob in PARTS:
        on = cfg["glow"] > 0.0 and ob.get("powered", False)
        ob.color = (1.0, 1.0, 1.0, 0.0 if on else 1.0)
    bg = bpy.context.scene.world.node_tree.nodes["Background"]
    bg.inputs[0].default_value = (*cfg["world"], 1.0)
    haze = name.startswith("haze")
    for ob in HAZE_OB:
        ob.hide_render = not haze
    for ob in bpy.data.objects:
        if ob.type == 'LIGHT':
            ob.visible_diffuse = ob.visible_glossy = ob.visible_transmission = not haze
    # 霧那一層只要「光直接打在霧上」，不要霧再去照亮表面
    bpy.context.scene.cycles.diffuse_bounces = 0 if haze else 3
    bpy.context.scene.cycles.glossy_bounces = 0 if haze else 4


def build_haze():
    """整個機房裡一層很淡的霧，光穿過去才看得到光束。只在 haze 那一層算。"""
    mat = bpy.data.materials.new("M_Haze")
    mat.use_nodes = True
    nt = mat.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    vol = nt.nodes.new('ShaderNodeVolumeScatter')
    vol.inputs['Density'].default_value = HAZE
    vol.inputs['Anisotropy'].default_value = 0.3
    out = nt.nodes.new('ShaderNodeOutputMaterial')
    nt.links.new(vol.outputs[0], out.inputs['Volume'])
    mb = MB().use(mat)
    mb.box((0.0, -0.5, 7.0), (19.0, 15.0, 13.7))
    ob = mb.obj("Haze")
    ob.visible_shadow = False
    ob.hide_render = True
    HAZE_OB.append(ob)
    # 兩團蒸汽：管線接頭往上冒的、爐門下面貼著地板的。都在面板外面，不擋零件。
    for name, center, size, dens in (("SteamPipeLeak", (-4.35, 2.75, 1.0), (1.9, 2.8, 1.5), 5.5),
                                     ("SteamFloor", (-5.0, -3.3, 3.4), (3.4, 1.5, 1.8), 3.0)):
        mat = bpy.data.materials.new("M_" + name)
        g = L.Graph(mat)
        tc = g.node('ShaderNodeTexCoord')
        norm = g.node('ShaderNodeVectorMath')
        norm.operation = 'MULTIPLY'
        norm.inputs[1].default_value = (2.0 / size[0], 2.0 / size[1], 2.0 / size[2])
        g.t.links.new(tc.outputs['Object'], norm.inputs[0])
        ln = g.node('ShaderNodeVectorMath')
        ln.operation = 'LENGTH'
        g.t.links.new(norm.outputs[0], ln.inputs[0])
        fall = g.node('ShaderNodeMapRange')                 # 中心濃、邊緣淡到 0
        fall.inputs['From Min'].default_value = 0.15
        fall.inputs['From Max'].default_value = 0.95
        fall.inputs['To Min'].default_value = 1.0
        fall.inputs['To Max'].default_value = 0.0
        g.t.links.new(ln.outputs['Value'], fall.inputs['Value'])
        noise = g.node('ShaderNodeTexNoise')
        noise.inputs['Scale'].default_value = 1.5
        noise.inputs['Detail'].default_value = 5.0
        noise.inputs['Roughness'].default_value = 0.62
        g.t.links.new(tc.outputs['Object'], noise.inputs['Vector'])
        wisp = g.node('ShaderNodeMapRange')
        wisp.inputs['From Min'].default_value = 0.42
        wisp.inputs['From Max'].default_value = 0.72
        g.t.links.new(noise.outputs['Fac'], wisp.inputs['Value'])
        mul = g.node('ShaderNodeMath')
        mul.operation = 'MULTIPLY'
        g.t.links.new(fall.outputs['Result'], mul.inputs[0])
        g.t.links.new(wisp.outputs['Result'], mul.inputs[1])
        mul2 = g.node('ShaderNodeMath')
        mul2.operation = 'MULTIPLY'
        mul2.inputs[1].default_value = dens
        g.t.links.new(mul.outputs[0], mul2.inputs[0])
        vol = g.node('ShaderNodeVolumeScatter')
        vol.inputs['Anisotropy'].default_value = 0.2
        g.t.links.new(mul2.outputs[0], vol.inputs['Density'])
        out = g.node('ShaderNodeOutputMaterial')
        g.t.links.new(vol.outputs[0], out.inputs['Volume'])
        mb = MB().use(mat)
        mb.box((0, 0, 0), size)
        ob = mb.obj(name, loc=center)
        ob.visible_shadow = False
        ob.hide_render = True
        HAZE_OB.append(ob)


# ---------------------------------------------------------------- 算圖
def setup_render():
    sc = bpy.context.scene
    sc.render.engine = 'CYCLES'
    sc.render.resolution_x, sc.render.resolution_y = W, H
    sc.render.resolution_percentage = 100
    sc.cycles.samples = 48 if QUICK else 320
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
    view = [a.split("=")[1] for a in ARGS if a.startswith("--view=")]
    sc.view_settings.view_transform = view[0] if view else 'Standard'
    if sc.view_settings.view_transform == 'AgX':
        for look in ('AgX - Medium High Contrast', 'Medium High Contrast'):
            try:
                sc.view_settings.look = look
                break
            except Exception:                   # noqa: BLE001
                pass
    sc.view_settings.exposure = 0.0
    world = bpy.data.worlds.new("World")
    world.use_nodes = True
    sc.world = world


def render_layer(name):
    set_layer(name)
    path = os.path.join(OUT, "layer_%s.png" % name)
    bpy.context.scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
    return path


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


def screen(a, b):
    """兩層光疊在一起（濾色），亮的地方不會一下就爆掉。"""
    return 1.0 - (1.0 - a) * (1.0 - b)


def bloom(a, radius=5):
    """亮的地方往外暈開（遊戲裡用預先模糊好的光暈圖來做）。"""
    import numpy as np
    ks = np.exp(-0.5 * (np.arange(-radius * 2, radius * 2 + 1) / float(radius)) ** 2)
    ks /= ks.sum()
    out = a
    for axis in (0, 1):
        pad = [(0, 0)] * 3
        pad[axis] = (radius * 2, radius * 2)
        p = np.pad(out, pad, mode='edge')
        acc = np.zeros_like(out)
        n = out.shape[axis]
        for i, k in enumerate(ks):
            acc += k * (p[i:i + n] if axis == 0 else p[:, i:i + n])
        out = acc
    return out


BAYER = [[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]


def retro(a, levels=24):
    """把顏色減少成一階一階，交界處用規則的點陣過渡（老遊戲機的畫面質感）。"""
    import numpy as np
    h, w = a.shape[:2]
    b = (np.array(BAYER, dtype=np.float32) + 0.5) / 16.0
    tile = np.tile(b, (h // 4 + 1, w // 4 + 1))[:h, :w, None]
    return np.floor(np.clip(a, 0.0, 1.0) * (levels - 1) + tile) / (levels - 1)


def to_px(p, shape):
    """Godot 座標的點在圖上的位置（x 從左、y 從下，和圖的陣列一致）。"""
    from bpy_extras.object_utils import world_to_camera_view
    sc = bpy.context.scene
    v = world_to_camera_view(sc, sc.camera, L.g2b(p))
    return v.x * shape[1], v.y * shape[0]


def stage_mask(shape, soft=10.0):
    """面板格子在畫面上的範圍（邊緣柔和）。霧氣在這裡要淡，零件才看得清楚。"""
    import numpy as np
    h, w = shape[:2]
    pts = [to_px((x, y, 0.1), shape) for x in (-3.6, 2.6) for y in (-2.6, 2.6)]
    x0, x1 = min(q[0] for q in pts), max(q[0] for q in pts)
    y0, y1 = min(q[1] for q in pts), max(q[1] for q in pts)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    mx = np.clip((xx - x0) / soft + 0.5, 0, 1) * np.clip((x1 - xx) / soft + 0.5, 0, 1)
    my = np.clip((yy - y0) / soft + 0.5, 0, 1) * np.clip((y1 - yy) / soft + 0.5, 0, 1)
    return (mx * my)[:, :, None]


def luma(a):
    return a[:, :, 0:1] * 0.3 + a[:, :, 1:2] * 0.55 + a[:, :, 2:3] * 0.15


def grade(a):
    """最後的調色：暗部壓一點，對比多一點。"""
    import numpy as np
    return np.clip(a, 0.0, 1.0) ** 1.22


def shrink(a):
    """縮成一半（每 2×2 取平均）。"""
    h, w = a.shape[:2]
    return a.reshape(h // 2, 2, w // 2, 2, -1).mean(axis=(1, 3))


def grow(a):
    """放大兩倍（最近點，一格變四格）。"""
    import numpy as np
    return np.repeat(np.repeat(a, 2, axis=0), 2, axis=1)


def render_hud():
    """畫面上的字和按鈕（示意）：用遊戲的字型，照 1280×720 的位置擺，另外算一張透明底的圖疊上去。
    回傳 (顏色, 透明度)。按鈕：下方黑邊右邊是「預覽滑動」和「點火」。"""
    import numpy as np
    sc = bpy.context.scene
    font = bpy.data.fonts.load(os.path.join(ROOT_DIR, "godot", "assets", "fonts", "cubic_11.ttf"))
    made = []
    Z = 500.0

    def mat(name, rgb):
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        nt = m.node_tree
        nt.nodes.clear()
        e = nt.nodes.new('ShaderNodeEmission')
        e.inputs['Color'].default_value = (rgb[0] ** 2.2, rgb[1] ** 2.2, rgb[2] ** 2.2, 1.0)
        o = nt.nodes.new('ShaderNodeOutputMaterial')
        nt.links.new(e.outputs[0], o.inputs['Surface'])
        return m

    white, dim = mat("HUD_White", (0.93, 0.93, 0.9)), mat("HUD_Dim", (0.6, 0.6, 0.58))
    amber, black = mat("HUD_Amber", (1.0, 0.6, 0.15)), mat("HUD_Black", (0.0, 0.0, 0.0))

    def text(body, x, y, size, m, align='LEFT'):
        cu = bpy.data.curves.new("HudText", 'FONT')
        cu.body, cu.font, cu.size, cu.align_x = body, font, size, align
        cu.materials.append(m)
        ob = bpy.data.objects.new("HudText", cu)
        sc.collection.objects.link(ob)
        ob.location = (x, y, Z + 1.0)
        made.append(ob)

    def rect(x0, y0, x1, y1, m, z=0.0):
        me = bpy.data.meshes.new("HudRect")
        me.from_pydata([(x0, y0, Z + z), (x1, y0, Z + z), (x1, y1, Z + z), (x0, y1, Z + z)], [], [(0, 1, 2, 3)])
        me.materials.append(m)
        ob = bpy.data.objects.new("HudRect", me)
        sc.collection.objects.link(ob)
        made.append(ob)

    def frame(x0, y0, x1, y1, m, t=2.0):
        rect(x0, y0, x1, y0 + t, m)
        rect(x0, y1 - t, x1, y1, m)
        rect(x0, y0, x0 + t, y1, m)
        rect(x1 - t, y0, x1, y1, m)

    # 上方：時間、語言切換、目標和分數
    text("23:00", 20, 720 - 46, 44, white)
    frame(168, 720 - 48, 264, 720 - 10, dim)
    text("English", 176, 720 - 38, 22, dim)
    text("目標 14 ／ 分數 0", 1260, 720 - 46, 44, white, 'RIGHT')
    # 下方黑邊左邊：指到的零件（名稱、分類標籤、一句說明）
    text("鈴", 20, 54, 33, amber)
    frame(72, 50, 72 + 82, 82, white)
    text("會傳動", 80, 57, 22, white)
    text("同排同列每個「鈴」+2。", 20, 12, 33, white)
    # 下方黑邊右邊：兩個按鈕
    frame(836, 14, 1036, 78, amber)
    text("預覽滑動", 936, 34, 33, amber, 'CENTER')
    rect(1056, 14, 1260, 78, amber)
    text("點火", 1158, 30, 44, black, 'CENTER')

    cd = bpy.data.cameras.new("HudCam")
    cd.type = 'ORTHO'
    cd.ortho_scale = 1280.0
    cd.sensor_fit = 'HORIZONTAL'
    cam = bpy.data.objects.new("HudCam", cd)
    sc.collection.objects.link(cam)
    cam.location = (640.0, 360.0, Z + 20.0)
    old_cam, old_samples, old_denoise = sc.camera, sc.cycles.samples, sc.cycles.use_denoising
    hidden = []
    for ob in bpy.data.objects:
        if ob not in made and ob.type in ('MESH', 'FONT') and not ob.hide_render:
            ob.hide_render = True
            hidden.append(ob)
    for light in LIGHTS.values():
        light.energy = 0.0
    sc.camera = cam
    sc.cycles.samples, sc.cycles.use_denoising = 24, False
    sc.render.film_transparent = True
    sc.render.image_settings.color_mode = 'RGBA'
    path = os.path.join(OUT, "layer_hud.png")
    sc.render.filepath = path
    bpy.ops.render.render(write_still=True)
    sc.render.film_transparent = False
    sc.render.image_settings.color_mode = 'RGB'
    sc.camera, sc.cycles.samples, sc.cycles.use_denoising = old_cam, old_samples, old_denoise
    for ob in hidden:
        ob.hide_render = False
    for ob in made + [cam]:
        bpy.data.objects.remove(ob, do_unlink=True)
    return load(path), load_alpha(path)


HUD = []        # (顏色, 透明度)；有的話 present() 會把字和按鈕疊上去


def present(a, path, vignette=0.6):
    """加上遊戲的上下黑邊和四周變暗。a 是 1280×720。"""
    import numpy as np
    big = a.copy()
    h, w = big.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    t = np.sqrt(((xx / w) - 0.5) ** 2 + ((yy / h) - 0.5) ** 2) / 0.55
    alpha = np.clip((t - 0.45) / 0.55, 0.0, 1.0) * vignette
    big = big * (1.0 - alpha[:, :, None])
    # 圖的第 0 列在最下面
    top = np.clip((yy - (h - 96)) / 96.0, 0.0, 1.0) ** 1.5 * 0.8        # 上方：往上漸漸變黑，蓋不住吊燈
    big = big * (1.0 - top[:, :, None])
    big[:92, :, :] = 0.0
    if HUD:
        col, al = HUD[0]
        big = big * (1.0 - al) + col * al
    save(big, path)


def compose(img, k):
    """把各光層疊成「點火前」和「點火瞬間」。k 是相對於 640 寬的倍率（光暈的大小跟著放大）。"""
    import numpy as np
    shape = img["base"].shape
    stage = stage_mask(shape, 10.0 * k)
    # 霧氣：先扣掉一層均勻的底，只留下光束；在面板格子上再淡一點
    air = np.clip(img["haze"] - 0.06, 0.0, 1.0) * HAZE_MIX * (1.0 - HAZE_STAGE_CUT * stage)
    airfire = img["hazefire"] * (1.0 - HAZE_STAGE_CUT * stage)
    # 燈泡的光暈（只取燈泡附近）
    lx, ly = to_px((0.0, 3.17, 0.8), shape)
    gy, gx = np.mgrid[0:shape[0], 0:shape[1]].astype(np.float32)
    near_lamp = (np.hypot(gx - lx, gy - ly) < 30.0 * k).astype(np.float32)[:, :, None]
    warm = np.array([1.0, 0.7, 0.35], dtype=np.float32)
    halo = bloom(np.clip(img["base"] - 0.93, 0.0, 1.0) * near_lamp * 14.0 * warm, int(10 * k)) * 0.55
    dark = screen(screen(img["base"], img["fire"] * 0.45), img["moon"])
    dark = screen(dark, bloom(img["fire"] * 0.45, int(5 * k)) * 0.5)
    dark = screen(screen(screen(dark, air), airfire * 0.8), halo)
    hot = np.clip(img["glow"].max(axis=2, keepdims=True) * 1.6, 0.0, 1.0)
    # 通電的零件變成燒紅的顏色，但保留原本的明暗，形狀才看得出來
    ember = np.array([1.0, 0.5, 0.1], dtype=np.float32) * (0.38 + 0.95 * luma(img["base"]))
    ignite = screen(screen(img["base"] * (1.0 - hot) + ember * hot, img["fire"] * 0.6), img["moon"])
    ignite = screen(ignite, bloom(screen(img["glow"], img["fire"] * 0.6), int(5 * k)) * 0.5)
    ignite = screen(screen(screen(ignite, air), airfire * 0.9), halo)
    return dark, ignite


def render_mask():
    """零件的遮罩：只留零件（和它們的黑框、傳動接點），背景透明。合成時用它決定哪裡要保持清晰。"""
    sc = bpy.context.scene
    set_layer("glow")
    keep = set()
    for ob in PARTS:
        keep.add(ob)
        keep.update(ob.children)
    hidden = []
    for ob in bpy.data.objects:
        if ob.type == 'MESH' and ob not in keep and not ob.hide_render:
            ob.hide_render = True
            hidden.append(ob)
    sc.render.film_transparent = True
    sc.render.image_settings.color_mode = 'RGBA'
    sc.render.filepath = os.path.join(OUT, "layer_mask.png")
    bpy.ops.render.render(write_still=True)
    sc.render.film_transparent = False
    sc.render.image_settings.color_mode = 'RGB'
    for ob in hidden:
        ob.hide_render = False


def load_alpha(path):
    import numpy as np
    img = bpy.data.images.load(path, check_existing=False)
    w, h = img.size
    a = np.array(img.pixels[:], dtype=np.float32).reshape(h, w, 4)[:, :, 3:4].copy()
    bpy.data.images.remove(img)
    return a


def check_layout():
    """自動檢查模型有沒有破綻：
    1. 零件和零件、零件和面板/管線之間，模型有沒有互相穿進去（齒輪咬合是齒卡進齒縫，不算穿插）。
    2. 齒有沒有超出標準齒頂；不是齒的部分有沒有超出 ±0.44。
    3. 桌上的零件在畫面上有沒有碰到面板外框或下方黑邊。"""
    from bpy_extras.object_utils import world_to_camera_view
    from mathutils.bvhtree import BVHTree
    sc = bpy.context.scene
    bpy.context.view_layer.update()
    bad = 0

    def tree(ob):
        me = ob.data
        return BVHTree.FromPolygons([ob.matrix_world @ v.co for v in me.vertices], [tuple(q.vertices) for q in me.polygons])

    trees = {ob.name: tree(ob) for ob in PARTS}
    room = ["Panel", "PanelBrackets", "SteamPipe", "Valve", "Lamp", "Boiler", "Desk"]
    for name in room:
        trees[name] = tree(bpy.data.objects[name])
    board = [ob for ob in PARTS if not ob.get("hand")]
    for i, a in enumerate(PARTS):
        for b in PARTS[i + 1:]:
            if (a.matrix_world.translation - b.matrix_world.translation).length < 1e-4:
                continue                       # 同一個零件裡會轉的和不轉的兩塊
            hits = trees[a.name].overlap(trees[b.name])
            if hits:
                bad += 1
                print("FAIL  %s 和 %s 的模型互相穿插（%d 處）" % (a.name, b.name, len(hits)))
        for name in room:
            if a.get("hand") and name == "Desk":
                continue                       # 桌上的零件本來就立在桌面上
            hits = trees[a.name].overlap(trees[name])
            if hits:
                bad += 1
                print("FAIL  %s 和 %s 的模型互相穿插（%d 處）" % (a.name, name, len(hits)))
    for ob in board:
        reach = max(math.hypot(v.co.x, v.co.y) for v in ob.data.vertices)
        if reach > GEAR_TIP + 0.16:            # 傳動軸的針輪到格子邊（0.5），加上軸承座的對角
            bad += 1
            print("FAIL  %-14s 伸得太遠：%.3f" % (ob.name, reach))

    def py(p):
        return (1 - world_to_camera_view(sc, sc.camera, L.g2b(p)).y) * 720

    frame_top, frame_bottom = py((0, FRAME, 0.2)), py((0, -FRAME, 0.2))
    print("面板外框 上緣 %.1f  下緣 %.1f  （每格 %.1f 像素）" % (frame_top, frame_bottom, (py((0, -2.5, 0.1)) - py((0, 2.5, 0.1))) / 5))
    print("吊燈 頂 %.1f  底 %.1f" % (py((0, 3.87, 0.8)), py((0, 2.79, 0.8))))
    grow_px = L.OUTLINE * 78.0
    for ob in PARTS:
        if not ob.get("hand"):
            continue
        ps = [world_to_camera_view(sc, sc.camera, ob.matrix_world @ v.co) for v in ob.data.vertices]
        top, bottom = (1 - max(q.y for q in ps)) * 720 - grow_px, (1 - min(q.y for q in ps)) * 720 + grow_px
        print("桌上 %-14s 上 %.1f 下 %.1f" % (ob.name, top, bottom))
        if top < frame_bottom + 2:
            bad += 1
            print("FAIL  %s 碰到面板外框" % ob.name)
        if bottom > 720 - 92 - 2:
            bad += 1
            print("FAIL  %s 碰到下方黑邊" % ob.name)
    print("LAYOUT %s（%d 個問題）" % ("OK" if bad == 0 else "FAIL", bad))


def main():
    import numpy as np
    L.init_scene()
    setup_render()
    make_materials()
    M["brass_room"] = M["copper"]
    build_walls()
    build_panel()
    build_boiler()
    build_pipes()
    build_lamp()
    build_desk()
    build_parts()
    build_haze()
    build_lights()
    L.make_camera(CAM_POS, CAM_LOOK, CAM_VFOV)
    if "--check" in ARGS:
        check_layout()
        for ob in bpy.data.objects if "--bbox" in ARGS else []:
            if ob.type == 'MESH' and not ob.get("outline"):
                xs = [v.co for v in ob.data.vertices]
                lo = [round(min(v[i] for v in xs), 2) for i in range(3)]
                hi = [round(max(v[i] for v in xs), 2) for i in range(3)]
                print("BBOX %-16s %s %s verts=%d" % (ob.name, lo, hi, len(xs)))
        return
    if "--save" in ARGS:
        set_layer("base")
        bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, "lookdev.blend"))
    only = [a.split("=")[1] for a in ARGS if a.startswith("--only=")]
    names = only[0].split(",") if only else list(LAYERS.keys()) + ["mask"]
    for name in names:
        if name == "mask":
            render_mask()
        else:
            render_layer(name)
    HUD.append(render_hud())
    files = {name: os.path.join(OUT, "layer_%s.png" % name) for name in list(LAYERS.keys()) + ["mask"]}
    if all(os.path.exists(f) for f in files.values()):
        img = {name: load(files[name]) for name in LAYERS}
        mask = load_alpha(files["mask"])
        # 零件：用 1280×720 的清晰畫面。背景：先縮成 640×360、加上顆粒，再放大。
        d_hi, i_hi = compose(img, 2.0)
        d_lo, i_lo = compose({name: shrink(a) for name, a in img.items()}, 1.0)
        for tag, lo, hi in (("dark", d_lo, d_hi), ("ignite", i_lo, i_hi)):
            grain = grow(retro(grade(lo)))
            present(grain * (1.0 - mask) + grade(hi) * mask, os.path.join(OUT, "lookdev_%s.png" % tag))
            present(grain, os.path.join(OUT, "lookdev_%s_allgrain.png" % tag))
        save(d_lo, os.path.join(OUT, "plate_dark_640.png"))
    print("lookdev done")


if __name__ == "__main__":
    main()
