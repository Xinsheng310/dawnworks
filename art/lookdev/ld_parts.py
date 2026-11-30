# -*- coding: utf-8 -*-
"""
Dawnworks 的零件造型。定裝畫面（build_lookdev.py）和遊戲用的匯出（export_game.py）共用這一份。

每個零件一個函式：part_xxx(rot, fix, phase)
  rot    會跟著動力轉的部分（ld_lib.MB）。匯出後是 glb 裡叫 Rotor 的物件。
  fix    不轉的部分（ld_lib.MB）。匯出後是 Body。
  phase  底座齒輪的相位（弧度）。只有定裝畫面用得到：相鄰兩格差半齒（15 度）才咬得起來。

座標（Godot）：+X 右、+Y 上、+Z 朝玩家。原點在格子中心，z = 0 是格子的底面。

造型規則（改之前先看 docs/asset_contract.md）：
  1. 會被動力帶動的零件，底下一定有一顆標準齒輪（節圓半徑 0.5、12 齒、齒頂 0.556），隔壁的齒輪就是咬著它帶動它。
     * 會把動力往外傳的（齒輪類）：整顆黃銅齒輪 part_gear 那種，齒是黃銅色。
     * 只接收、不往外傳的（鈴、彈簧這類）：灰色的底座齒輪 base_gear()，功能件裝在它上面。
  2. 不是齒的部分（鈴、發條盒、標記…）一律在半徑 0.44 以內，才不會碰到隔壁伸過來的齒。
  3. 底座齒輪佔 z 0.12～0.185。功能件從 0.185 往上長，最高不要超過 0.6。
  4. 傳動軸沒有底座齒輪：兩端各一個針輪伸到格子邊（x = ±0.5），上下碰不到，所以只往左右傳。
  5. 不接動力的（廢鐵、虎鉗）沒有齒，整個在 ±0.43 以內。
  6. 零件之間、零件和面板不可以互相穿進去。build_lookdev.py -- --check 會檢查。
  7. 最低點不低於 z = 0.03（格子中央有一個半徑 0.11、高到 0.021 的插座圓環）。
  8. 不轉的部分（fix）只要靠近邊緣（半徑大於 0.38），就從 z = 0.205 以上開始：得分那一下它會脹大或抖動，
     低於 0.2 會撞到隔壁伸過來的齒。
  9. 變體標記 badge_xxx(fix)：掛在格子右下角 (0.45, −0.45) 的小牌子。以原點為中心、半徑 0.085 以內、
     z 在 0～0.12（隔壁的齒從 0.12 開始）。畫面上只有 13 像素左右，靠顏色和大形狀分辨。

全部 15 種零件和 4 種標記的檢查與總覽圖：part_sheet.py。
"""
import math
from math import sin, cos, pi, tau, radians, atan2
from mathutils import Matrix, Vector

import ld_lib as L
from ld_lib import circ, fillet
import gear_profile

M = {}          # 材質；make_materials() 會填


def make_materials(target=None):
    """零件用的材質。凹處髒污只看零件自己（ao_local），之後才烤得進貼圖。"""
    global M
    if target is not None:
        M = target
    s = L.surface
    part = dict(ao_local=True, ao_dist=0.14, edge_r=0.016, glow=True)
    M["brass"] = s("M_Brass", (0.4, 0.255, 0.085), rough=0.42, metal=0.85, rust=0.4,
                   rust_a=(0.07, 0.05, 0.02), rust_b=(0.16, 0.12, 0.05), grime=0.95,
                   grime_col=(0.03, 0.022, 0.01), wear=0.9, wear_col=(0.95, 0.76, 0.42), wear_rough=0.22,
                   scale=4.0, var=0.25, bump=0.15, **part)
    M["steel"] = s("M_Steel", (0.36, 0.37, 0.39), rough=0.38, metal=0.85, rust=0.2, grime=0.9, wear=0.9,
                   wear_col=(0.9, 0.9, 0.93), wear_rough=0.2, scale=5.0, var=0.2, bump=0.12, **part)
    M["part_iron"] = s("M_PartIron", (0.11, 0.10, 0.095), rough=0.55, metal=0.5, rust=0.35, grime=0.9, wear=0.9,
                       wear_col=(0.55, 0.53, 0.5), wear_rough=0.3, scale=4.0, var=0.3, bump=0.25, spots=0.4, **part)
    M["rust"] = s("M_Rust", (0.075, 0.03, 0.013), rough=0.9, metal=0.0, rust=0.85, rust_a=(0.03, 0.011, 0.005),
                  rust_b=(0.115, 0.036, 0.011), grime=0.9, wear=0.6,
                  wear_col=(0.26, 0.15, 0.08), wear_rough=0.6, wear_metal=0.4, scale=3.0, var=0.45, bump=0.6, **part)
    # 鈴一族用偏紅的青銅，和黃銅的齒輪一族分開
    M["bronze"] = s("M_Bronze", (0.4, 0.17, 0.075), rough=0.4, metal=0.85, rust=0.35,
                    rust_a=(0.05, 0.1, 0.08), rust_b=(0.12, 0.2, 0.15), grime=0.95,
                    grime_col=(0.03, 0.018, 0.01), wear=0.9, wear_col=(1.0, 0.56, 0.36), wear_rough=0.22,
                    scale=4.0, var=0.25, bump=0.15, **part)
    M["part_red"] = s("M_PartRed", (0.42, 0.03, 0.018), rough=0.5, rust=0.25, grime=0.85, wear=0.9,
                      wear_col=(0.55, 0.5, 0.45), wear_rough=0.35, wear_metal=0.7, scale=4.0, bump=0.15, **part)
    # 深色的鑄鐵：鏈條、錨、飛輪的輪緣。part_iron 在主燈下是中灰色，這個才是真的「深色」。
    M["dark_iron"] = s("M_DarkIron", (0.035, 0.034, 0.037), rough=0.5, metal=0.6, rust=0.25, grime=0.9, wear=0.9,
                       wear_col=(0.5, 0.48, 0.46), wear_rough=0.3, scale=4.0, var=0.3, bump=0.25, spots=0.3, **part)
    # 磨合齒輪用的舊青銅：比黃銅暗、偏褐
    M["old_bronze"] = s("M_OldBronze", (0.095, 0.062, 0.032), rough=0.55, metal=0.8, rust=0.5,
                        rust_a=(0.035, 0.028, 0.015), rust_b=(0.085, 0.06, 0.03), grime=0.95,
                        grime_col=(0.02, 0.014, 0.008), wear=0.9, wear_col=(0.62, 0.4, 0.2), wear_rough=0.3,
                        scale=4.0, var=0.35, bump=0.3, spots=0.4, **part)
    # 變體標記：畫面上很小，顏色要乾淨、彼此差很多，所以鏽和髒污都很少
    badge = dict(rust=0.0, grime=0.5, wear=0.5, scale=6.0, var=0.12, bump=0.08, grain=0.0, **part)
    M["badge_gold"] = s("M_BadgeGold", (0.45, 0.27, 0.035), rough=0.35, metal=0.7,
                        wear_col=(1.0, 0.8, 0.4), wear_rough=0.2, **badge)
    M["badge_white"] = s("M_BadgeWhite", (0.72, 0.75, 0.8), rough=0.25,
                         wear_col=(1.0, 1.0, 1.0), wear_rough=0.1, wear_metal=0.0, **badge)
    M["badge_red"] = s("M_BadgeRed", (0.42, 0.018, 0.012), rough=0.45,
                       wear_col=(0.7, 0.3, 0.25), wear_rough=0.35, wear_metal=0.3, **badge)
    M["badge_teal"] = s("M_BadgeTeal", (0.015, 0.3, 0.25), rough=0.4, metal=0.3,
                        wear_col=(0.4, 0.8, 0.7), wear_rough=0.25, wear_metal=0.5, **badge)
    M["outline"] = L.outline_material()
    return M


# ---------------------------------------------------------------- 共用的形狀
def gear_loop(phase=0.0):
    """標準齒輪的外輪廓（節圓半徑 0.5、12 齒）。相鄰兩格相位差半齒，剛好咬合不穿插。"""
    return gear_profile.to_xy(gear_profile.gear_outline_polar(), phase)


def base_gear(rot, phase, mat="part_iron"):
    """只接收動力的零件底下那顆灰色齒輪：隔壁的齒輪咬著它帶動它。功能件裝在它上面。"""
    holes = [circ(0.3 * cos(tau * i / 6 + phase), 0.3 * sin(tau * i / 6 + phase), 0.07, 12) for i in range(6)]
    rot.use(M[mat]).prism([gear_loop(phase)] + holes, 0.12, 0.185)


def band(cx, cy, r_in, r_out, a0, a1, n=16):
    """一段圓弧形帶子的外框（角度 a0 到 a1，弧度）。"""
    return circ(cx, cy, r_out, n, a0, a1) + circ(cx, cy, r_in, n, a1, a0)


def stadium(p0, p1, r, n=6):
    """兩端是半圓的長條外框：從 p0 到 p1、半寬 r。"""
    a = atan2(p1[1] - p0[1], p1[0] - p0[0])
    return circ(p1[0], p1[1], r, n, a - pi / 2, a + pi / 2) + circ(p0[0], p0[1], r, n, a + pi / 2, a + pi * 1.5)


def rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def link_path(center, along, side, half_len, half_wid, n=5):
    """一節鏈環的中心線（長圓形）。along 是長的方向、side 是寬的方向，half_len、half_wid 量到中心線。"""
    center, along, side = Vector(center), Vector(along), Vector(side)
    c = half_len - half_wid
    pts = []
    for sign, a0 in ((1.0, -pi / 2), (-1.0, pi / 2)):
        for k in range(n + 1):
            a = a0 + pi * k / n
            pts.append(center + along * (sign * c + half_wid * cos(a)) + side * (half_wid * sin(a)))
    return pts


def lathe_z(mb, prof, segs=32):
    """prof 是 (半徑, z) 的清單，繞 Z 軸（朝玩家的那個軸）轉一圈。"""
    mb.at(rot_x=pi / 2)
    mb.lathe(prof, segs)
    mb.at()


def brass_hub(rot, hub="steel"):
    """黃銅齒輪中央的輪轂和六角螺帽（齒輪一族共用）。"""
    rot.use(M["brass"]).cyl((0, 0, 0.12), (0, 0, 0.265), 0.135, segs=24)
    rot.use(M[hub]).cyl((0, 0, 0.265), (0, 0, 0.32), 0.08, segs=6)
    rot.cyl((0, 0, 0.32), (0, 0, 0.35), 0.04, segs=10)


# ---------------------------------------------------------------- 零件
def part_gear(rot, fix, phase=0.0, hub="steel"):
    """齒輪：整顆黃銅，會把動力往四邊傳。"""
    holes = [circ(0.265 * cos(tau * i / 5 + 0.3 + phase), 0.265 * sin(tau * i / 5 + 0.3 + phase), 0.092, 14)
             for i in range(5)]
    rot.use(M["brass"]).prism([gear_loop(phase)] + holes, 0.12, 0.2)
    rot.prism([circ(0, 0, 0.415, 40), circ(0, 0, 0.372, 40)], 0.2, 0.228)       # 輪緣凸環
    rot.cyl((0, 0, 0.12), (0, 0, 0.265), 0.135, segs=24)                        # 輪轂
    rot.use(M[hub]).cyl((0, 0, 0.265), (0, 0, 0.32), 0.08, segs=6)
    rot.cyl((0, 0, 0.32), (0, 0, 0.35), 0.04, segs=10)


def part_shaft(rot, fix, phase=0.0):
    """傳動軸：只有左右兩端的針輪能和隔壁的齒咬合，上下碰不到，所以只往左右傳。轉的是軸本身（繞 X 軸）。"""
    z = 0.27
    rot.use(M["steel"]).cyl((-0.4, 0, z), (0.4, 0, z), 0.07, segs=16)
    for sx in (-1, 1):
        fix.use(M["part_iron"]).box((sx * 0.2, 0, 0.204), (0.13, 0.36, 0.4))    # 軸承座
        fix.use(M["steel"])
        for sy in (-1, 1):
            fix.bolt((sx * 0.2, sy * 0.13, 0.4), 0.034, 0.035)
        # 針輪：一片圓盤加四根針，隔壁齒輪的齒伸進針和針中間
        rot.use(M["brass"]).cyl((sx * 0.365, 0, z), (sx * 0.405, 0, z), 0.165, segs=20)
        # 奇數格的隔壁有一顆齒正對過來：四根針斜放，夾住那顆齒。偶數格的隔壁是齒縫：一根針正好伸進去。
        for a in ((45, 135, 225, 315) if phase > 0.0 else (0, 90, 180, 270)):
            y, dz = 0.12 * cos(radians(a)), 0.12 * sin(radians(a))
            rot.cyl((sx * 0.405, y, z + dz), (sx * 0.5, y, z + dz), 0.017, segs=8)
    rot.use(M["brass"]).cyl((-0.05, 0, z), (0.05, 0, z), 0.11, segs=16)


def part_bell(rot, fix, phase=0.0):
    """鈴：掛在底座齒輪前面。齒輪轉動時敲鈴。"""
    base_gear(rot, phase)
    rot.use(M["part_iron"]).cyl((0, 0, 0.185), (0, 0, 0.215), 0.1, segs=16)
    fix.use(M["part_iron"]).cyl((0, 0.245, 0.19), (0, 0.245, 0.4), 0.03, segs=8)        # 吊鈴的支柱
    flat = Matrix.Translation((0, 0, 0.42)) @ Matrix.Diagonal((1.0, 1.0, 0.55, 1.0))
    fix.at(base=flat)
    prof = [(0.0, 0.29), (0.05, 0.29), (0.065, 0.24), (0.11, 0.21), (0.155, 0.16), (0.19, 0.06),
            (0.215, -0.07), (0.245, -0.17), (0.305, -0.25), (0.335, -0.285), (0.32, -0.305), (0.0, -0.28)]
    fix.use(M["bronze"]).lathe(prof, 28)
    fix.lathe([(0.215, 0.0), (0.23, -0.02), (0.215, -0.04)], 28)                 # 鈴身上的一圈線
    fix.use(M["steel"]).sphere((0, -0.33, 0), 0.055)
    fix.at()


def part_spring(rot, fix, phase=0.0):
    """彈簧：鐘錶的發條盒。齒輪轉動時把發條上緊。"""
    base_gear(rot, phase)
    fix.use(M["part_red"]).prism([circ(0, 0, 0.4, 40), circ(0, 0, 0.345, 40)], 0.19, 0.27)
    fix.use(M["part_iron"]).cyl((0, 0, 0.19), (0, 0, 0.2), 0.345, segs=40)
    pts = []
    turns, n = 3.25, 110
    for i in range(n + 1):
        t = i / n
        a = tau * turns * t
        r = 0.085 + 0.225 * t
        pts.append((r * cos(a), r * sin(a), 0.235))
    rot.use(M["steel"]).tube(pts, 0.028, segs=8)
    rot.use(M["part_iron"]).cyl((0, 0, 0.205), (0, 0, 0.29), 0.075, segs=16)
    rot.use(M["steel"]).cyl((0, 0, 0.29), (0, 0, 0.32), 0.04, segs=6)


def part_scrap(rot, fix, phase=0.0):
    """廢鐵：沒有齒，不接動力。"""
    fix.use(M["rust"]).box((0, 0, 0.065), (0.8, 0.76, 0.07), rz=radians(4))
    fix.box((0.1, -0.06, 0.115), (0.44, 0.32, 0.05), rz=radians(-13))
    fix.box((-0.2, 0.2, 0.11), (0.32, 0.07, 0.04), rz=radians(38))
    fix.use(M["part_iron"])
    for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        fix.bolt((sx * 0.29, sy * 0.28, 0.1), 0.055, 0.05)


def part_chain_gear(rot, fix, phase=0.0):
    """鏈齒輪：整顆黃銅、沒有減重孔，面上繞著一圈粗鐵鏈（平放和立著的鏈環交替）。"""
    rot.use(M["brass"]).prism([gear_loop(phase)], 0.12, 0.2)
    brass_hub(rot)
    rot.use(M["dark_iron"])
    ring, thick, z = 0.29, 0.03, 0.276
    for i in range(10):
        a = tau * i / 10 + phase
        c = (ring * cos(a), ring * sin(a), z)
        along = (-sin(a), cos(a), 0.0)
        if i % 2 == 0:      # 平放的鏈環：正面看是一個長圓圈
            rot.tube(link_path(c, along, (cos(a), sin(a), 0.0), 0.126, 0.07), thick, segs=8, closed=True)
        else:               # 立著的鏈環：正面看是一根粗條，兩頭穿進隔壁的圈裡
            rot.tube(link_path(c, along, (0.0, 0.0, 1.0), 0.113, 0.04), thick, segs=8, closed=True)


def part_worn_gear(rot, fix, phase=0.0):
    """磨合齒輪：舊的暗青銅齒輪，三個大三角形鏤空，上面釘著補丁。齒形和標準齒輪一樣（要咬合）。"""
    wins = []
    for i in range(3):
        c = tau * i / 3 + radians(30)
        wins.append([(0.115 * cos(c), 0.115 * sin(c))] + circ(0, 0, 0.35, 10, c - radians(47), c + radians(47)))
    rot.use(M["old_bronze"]).prism([gear_loop(phase)] + wins, 0.12, 0.2)
    rot.cyl((0, 0, 0.12), (0, 0, 0.25), 0.095, segs=20)
    rot.use(M["part_iron"]).cyl((0, 0, 0.25), (0, 0, 0.295), 0.06, segs=6)
    # 補丁一：橫釘在上面那根輻條上的鐵板（比輻條寬，蓋住一點鏤空）
    rot.box((0.0, 0.235, 0.215), (0.25, 0.135, 0.03), rz=radians(7))
    rot.use(M["steel"])
    for sx in (-1, 1):
        for sy in (-1, 1):
            x, y = sx * 0.09, sy * 0.036
            rot.rivet((x * cos(radians(7)) - y * sin(radians(7)), 0.235 + x * sin(radians(7)) + y * cos(radians(7)), 0.23),
                      0.03)
    # 補丁二：右下輪緣上一段新的黃銅
    rot.use(M["brass"]).prism([band(0, 0, 0.365, 0.435, radians(292), radians(338), 8)], 0.2, 0.224)
    rot.use(M["steel"])
    for deg in (299, 315, 331):
        rot.rivet((0.4 * cos(radians(deg)), 0.4 * sin(radians(deg)), 0.224), 0.028)


def part_anchor(rot, fix, phase=0.0):
    """錨：整顆黃銅齒輪，面上鑄著一個深色鐵的船錨。每一塊的高度差一點點，表面才不會重疊閃爍。"""
    rot.use(M["brass"]).prism([gear_loop(phase)], 0.12, 0.2)
    rot.use(M["dark_iron"])
    rot.prism([circ(0, 0.3, 0.092, 20), circ(0, 0.3, 0.04, 14)], 0.2, 0.25)                 # 錨環
    rot.prism([stadium((-0.2, 0.15), (0.2, 0.15), 0.04)], 0.2, 0.256)                      # 橫桿
    rot.prism([rect(-0.046, -0.33, 0.046, 0.235)], 0.2, 0.268)                             # 錨桿
    cy, r_in, r_out = -0.03, 0.235, 0.335
    a0, a1 = radians(203), radians(337)
    rot.prism([band(0, cy, r_in, r_out, a0, a1, 20)], 0.2, 0.26)                           # 錨臂
    mid = (r_in + r_out) * 0.5
    for a, turn in ((a0, -1.0), (a1, 1.0)):                                                # 兩邊的錨爪
        ex, ey = mid * cos(a), cy + mid * sin(a)
        tx, ty = -sin(a) * turn, cos(a) * turn          # 沿著錨臂往上的方向
        rx, ry = cos(a), sin(a)
        tri = [(ex + rx * 0.095, ey + ry * 0.095), (ex + tx * 0.15, ey + ty * 0.15), (ex - rx * 0.095, ey - ry * 0.095)]
        rot.prism([tri], 0.2, 0.264)
    rot.prism([[(-0.07, -0.34), (0.07, -0.34), (0.0, -0.41)]], 0.2, 0.252)                 # 錨冠（最下面的尖）


def part_flywheel(rot, fix, phase=0.0):
    """飛輪：底座齒輪上一個厚重的大圓盤。粗輪緣、三根輻條、一塊紅漆配重。整個跟著轉。"""
    base_gear(rot, phase)
    rot.use(M["part_iron"]).cyl((0, 0, 0.185), (0, 0, 0.2), 0.31, segs=32)                  # 背板，蓋住底座的孔
    rot.use(M["dark_iron"]).prism([circ(0, 0, 0.425, 44), circ(0, 0, 0.295, 44)], 0.185, 0.34)
    for deg in (90, 210, 330):
        a = radians(deg)
        rot.box((0.18 * cos(a), 0.18 * sin(a), 0.25), (0.26, 0.085, 0.1), rz=a)
    rot.use(M["part_red"]).prism([band(0, 0, 0.125, 0.3, radians(223), radians(317), 12)], 0.2, 0.325)
    rot.use(M["steel"]).cyl((0, 0, 0.2), (0, 0, 0.355), 0.1, segs=20)
    rot.cyl((0, 0, 0.355), (0, 0, 0.4), 0.055, segs=6)


def part_tuning_fork(rot, fix, phase=0.0):
    """音叉：底座齒輪前面一片青銅共鳴板，上面立著一支鋼音叉（正面看是直立的 U）。"""
    base_gear(rot, phase)
    fix.use(M["bronze"]).cyl((0, 0, 0.19), (0, 0, 0.215), 0.37, segs=36)
    half, w, top = 0.118, 0.085, 0.385                  # 兩叉中心線離中間多遠、叉的粗細、叉頂
    r_in, r_out = half - w / 2, half + w / 2
    u = [(r_out, top)] + circ(0, 0.0, r_out, 12, 0.0, -pi) + [(-r_out, top), (-r_in, top)] \
        + circ(0, 0.0, r_in, 10, pi, tau) + [(r_in, top)]
    fix.use(M["steel"]).prism([u], 0.215, 0.305)
    fix.prism([rect(-0.045, -0.33, 0.045, -0.13)], 0.215, 0.295)                           # 握柄
    fix.sphere((0, -0.34, 0.262), 0.068, scale=(1, 1, 0.65))


def part_chime(rot, fix, phase=0.0):
    """編鐘：底座齒輪前面一根橫桿，掛著三根長短不同的青銅管。"""
    base_gear(rot, phase)
    rot.use(M["part_iron"]).cyl((0, 0, 0.185), (0, 0, 0.2), 0.1, segs=16)
    z, bar_y, top = 0.28, 0.32, 0.245
    fix.use(M["part_iron"]).cyl((-0.25, bar_y, z), (0.25, bar_y, z), 0.036, segs=10)
    fix.use(M["bronze"])
    for x, bottom in ((-0.2, -0.32), (0.0, -0.17), (0.2, -0.02)):
        fix.cyl((x, bottom, z), (x, top, z), 0.07, segs=14)
        fix.cyl((x, top - 0.065, z), (x, top - 0.035, z), 0.078, segs=14)                   # 管口附近的一圈箍
    fix.use(M["steel"])
    for x in (-0.2, 0.0, 0.2):
        fix.cyl((x, top, z), (x, bar_y, z), 0.016, segs=6)                                  # 吊線


def part_rivet(rot, fix, phase=0.0):
    """鉚釘：底座齒輪上一片深色墊板和一圈小鉚釘（跟著轉），中央一顆很大的鋼圓頭（不轉）。"""
    base_gear(rot, phase)
    rot.use(M["dark_iron"]).cyl((0, 0, 0.185), (0, 0, 0.21), 0.42, segs=40)
    rot.use(M["steel"])
    for i in range(8):
        a = tau * (i + 0.5) / 8
        rot.rivet((0.372 * cos(a), 0.372 * sin(a), 0.21), 0.042)
    fix.use(M["steel"])
    lathe_z(fix, [(0.0, 0.215), (0.3, 0.215), (0.3, 0.24), (0.288, 0.3), (0.252, 0.355), (0.195, 0.4),
                  (0.105, 0.432), (0.0, 0.443)], 32)


def part_slider(rot, fix, phase=0.0):
    """滑塊：底座齒輪前面兩條橫的鋼軌，軌上一塊紅漆方塊。"""
    base_gear(rot, phase)
    z = 0.265
    fix.use(M["steel"])
    for y in (-0.16, 0.16):
        fix.cyl((-0.35, y, z), (0.35, y, z), 0.036, segs=10)
    fix.use(M["part_iron"])
    for sx in (-1, 1):
        fix.box((sx * 0.35, 0, z), (0.06, 0.42, 0.11))                                      # 兩頭的擋塊
    fix.use(M["part_red"]).box((-0.04, 0, 0.292), (0.3, 0.46, 0.17))
    fix.use(M["steel"]).bolt((-0.04, 0, 0.377), 0.05, 0.04)


def part_roller(rot, fix, phase=0.0):
    """滾輪：底座齒輪上一個橫放的鋼圓筒，兩端是紅漆支架。整組跟著底座轉（Rotor 只有一個轉軸）。"""
    base_gear(rot, phase)
    z, r = 0.345, 0.14
    rot.use(M["steel"]).cyl((-0.275, 0, z), (0.275, 0, z), r, segs=20)
    rot.cyl((-0.395, 0, z), (0.395, 0, z), 0.04, segs=10)                                   # 軸
    rot.use(M["dark_iron"])
    for x in (-0.14, 0.0, 0.14):
        rot.cyl((x - 0.018, 0, z), (x + 0.018, 0, z), r + 0.008, segs=20)                   # 筒身上的箍
    rot.use(M["part_red"])
    for sx in (-1, 1):
        rot.box((sx * 0.33, 0, 0.305), (0.08, 0.34, 0.24))


def part_vise(rot, fix, phase=0.0):
    """虎鉗：沒有齒，不接動力。側面的樣子：左右兩片夾口、底下的鉗身、往右伸出去的螺桿和握把。
    高度在 0.11～0.21 的部分都在 ±0.41 以內（得分時脹大一點也碰不到隔壁的齒）。"""
    iron = M["part_iron"]
    fix.use(iron).box((-0.11, -0.365, 0.07), (0.6, 0.09, 0.08))                             # 底腳
    fix.box((-0.11, -0.2, 0.125), (0.5, 0.25, 0.19))                                        # 鉗身
    fix.use(M["dark_iron"]).box((-0.1, 0.02, 0.07), (0.2, 0.2, 0.08))                       # 兩片夾口中間的滑軌（蓋住插座）
    fix.use(iron)
    fix.prism([[(-0.38, -0.09), (-0.19, -0.09), (-0.19, 0.4), (-0.3, 0.4), (-0.38, 0.29)]], 0.03, 0.28)   # 固定的夾口
    fix.prism([[(-0.01, -0.09), (0.18, -0.09), (0.18, 0.29), (0.1, 0.4), (-0.01, 0.4)]], 0.03, 0.28)     # 活動的夾口
    fix.use(M["steel"])
    fix.box((-0.17, 0.26, 0.165), (0.04, 0.28, 0.27))                                       # 兩片夾口鋼片
    fix.box((-0.03, 0.26, 0.165), (0.04, 0.28, 0.27))
    z = 0.15
    fix.cyl((0.14, -0.2, z), (0.36, -0.2, z), 0.05, segs=10)                                # 螺桿
    fix.use(M["dark_iron"])
    for x in (0.19, 0.25):
        fix.cyl((x - 0.012, -0.2, z), (x + 0.012, -0.2, z), 0.06, segs=10)                  # 螺紋
    fix.use(M["steel"])
    fix.cyl((0.345, -0.36, z), (0.345, -0.04, z), 0.032, segs=8)                            # 握把
    fix.sphere((0.345, -0.36, z), 0.05).sphere((0.345, -0.04, z), 0.05)
    fix.bolt((-0.285, 0.0, 0.28), 0.045, 0.035)


# 零件 id（和 godot/scripts/parts.gd 的 model 一樣）→ 造型函式
PART_BUILD = {
    "gear": part_gear,
    "shaft": part_shaft,
    "bell": part_bell,
    "spring": part_spring,
    "scrap": part_scrap,
    "chain_gear": part_chain_gear,
    "worn_gear": part_worn_gear,
    "anchor": part_anchor,
    "flywheel": part_flywheel,
    "tuning_fork": part_tuning_fork,
    "chime": part_chime,
    "rivet": part_rivet,
    "slider": part_slider,
    "roller": part_roller,
    "vise": part_vise,
}

# 動畫怎麼做（export_game.py 用）：
#   run      接上動力時 Rotor 繞哪個軸轉："z" 齒輪類、"x" 傳動軸、None 不轉
#   trigger  得分那一下 Body 怎麼動："kick" 頓一下、"swing" 左右擺、"pulse" 脹一下、"shake" 抖動
PART_ANIM = {
    "gear": dict(run="z", trigger="kick"),
    "shaft": dict(run="x", trigger="kick"),
    "bell": dict(run="z", trigger="swing"),
    "spring": dict(run="z", trigger="pulse"),
    "scrap": dict(run=None, trigger="shake"),
    "chain_gear": dict(run="z", trigger="kick"),
    "worn_gear": dict(run="z", trigger="shake"),
    "anchor": dict(run="z", trigger="kick"),
    "flywheel": dict(run="z", trigger="pulse"),
    "tuning_fork": dict(run="z", trigger="shake"),
    "chime": dict(run="z", trigger="swing"),
    "rivet": dict(run="z", trigger="kick"),
    "slider": dict(run="z", trigger="shake"),
    "roller": dict(run="z", trigger="kick"),
    "vise": dict(run=None, trigger="kick"),
}


# ---------------------------------------------------------------- 變體標記
def badge_brass(fix):
    """黃銅（每次觸發 +1）：金色圓片。"""
    fix.use(M["badge_gold"]).cyl((0, 0, 0.02), (0, 0, 0.06), 0.082, segs=20)
    fix.prism([circ(0, 0, 0.082, 20), circ(0, 0, 0.058, 16)], 0.06, 0.075)
    fix.cyl((0, 0, 0.06), (0, 0, 0.08), 0.03, segs=12)


def badge_polished(fix):
    """拋光（觸發兩次）：亮白色的直立菱形。"""
    fix.at(base=Matrix.Diagonal((0.74, 1.0, 1.0, 1.0)))
    fix.use(M["badge_white"]).cyl((0, 0, 0.02), (0, 0, 0.05), 0.083, segs=4)
    fix.cyl((0, 0, 0.05), (0, 0, 0.095), 0.083, 0.028, segs=4)
    fix.at()


def badge_magnet(fix):
    """磁化（不會滑動）：紅色馬蹄形磁鐵，開口朝下，兩個腳尖是白的。"""
    out, inn, cy, leg, tip = 0.063, 0.022, 0.014, -0.028, -0.054
    u = [(out, leg)] + circ(0, cy, out, 12, 0.0, pi) + [(-out, leg), (-inn, leg)] + circ(0, cy, inn, 8, pi, 0.0) \
        + [(inn, leg)]
    fix.use(M["badge_red"]).prism([u], 0.02, 0.08)
    fix.use(M["badge_white"])
    for sx in (-1, 1):
        fix.prism([rect(sx * inn, tip, sx * out, leg)], 0.02, 0.08)


def badge_tuned(fix):
    """調音（算一個鈴）：青綠色的小鈴。"""
    fix.at(base=Matrix.Translation((0, 0, 0.065)) @ Matrix.Diagonal((1.0, 1.0, 0.6, 1.0)))
    prof = [(0.0, 0.078), (0.02, 0.078), (0.034, 0.06), (0.044, 0.01), (0.054, -0.03), (0.064, -0.046),
            (0.064, -0.054), (0.0, -0.05)]
    fix.use(M["badge_teal"]).lathe(prof, 16)
    fix.at()


# 變體 id（和 godot/scripts/parts.gd 的變體一樣）→ 標記的造型函式
BADGE_BUILD = {
    "brass": badge_brass,
    "polished": badge_polished,
    "magnet": badge_magnet,
    "tuned": badge_tuned,
}
