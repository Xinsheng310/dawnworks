"""15 種零件的造型與動畫。座標一律是正面座標：x 往右、z 往上、d 是離牆面的深度。

共同限制：
  - 放得進 0.9 x 0.9 的格子（齒輪的齒、傳動軸的接頭依規格會伸出去）。
  - 厚度不超過 0.35。格子中心有軸釘（半徑 0.05，深度 0 到 0.30），零件要嘛留孔、要嘛蓋住它。
  - 會連續轉的部分放在 Rotor 底下。
"""
import math

from mathutils import Matrix

from common import (MeshBuilder, P, Shell, arc, bump, circle, decay_osc, mirror_x, off, rect, rot_pts, rx, rz, smooth)
import gear_profile as gp

TAU = 2 * math.pi
PIN_HOLE = 0.07


def gear_xz(polar=None):
    polar = polar or gp.gear_outline_polar()
    return [(r * math.cos(a), r * math.sin(a)) for r, a in polar]


def worn_polar():
    """磨合齒輪：齒磨尖磨圓、兩顆斷齒、一顆缺角。整個輪廓都在標準齒形以內，所以照樣咬合。"""
    pts = []
    for i in range(gp.TEETH):
        a = math.radians(i * gp.PITCH_DEG)
        hr = math.asin(0.078 / gp.R_ROOT)
        if i in (4, 5):  # 斷掉只剩殘根
            top = 0.462 if i == 4 else 0.475
            h = math.asin(0.06 / top)
            pts += [(gp.R_ROOT, a - hr), (top, a - h), (top - 0.012, a + h * 0.6), (gp.R_ROOT, a + hr)]
        elif i == 9:  # 缺一角
            h1 = math.asin(0.034 / 0.515)
            pts += [(gp.R_ROOT, a - hr), (0.515, a - h1), (0.53, a - h1 * 0.2), (0.47, a + h1 * 1.2), (gp.R_ROOT, a + hr)]
        else:  # 磨圓的齒
            h1 = math.asin(0.034 / 0.515)
            pts += [(gp.R_ROOT, a - hr), (0.515, a - h1), (0.543, a), (0.515, a + h1), (gp.R_ROOT, a + hr)]
    return pts


# ---------- 動畫 ----------
def spin_run(t):
    return {"rot": rz(TAU * t / 2.0)}


def gear_trigger(amp_deg=7.0, pulse=0.07):
    def fn(t):
        s = 1.0 + pulse * bump(t, 0.2)
        return {"rot": rz(decay_osc(t, 0.5, math.radians(amp_deg), 2.0)), "scale": (s, s, s)}
    return fn


def axle_run(t):
    return {"rot": rx(TAU * t / 2.0)}


def axle_trigger(t):
    s = 1.0 + 0.22 * bump(t, 0.22)
    return {"rot": rx(decay_osc(t, 0.5, math.radians(28), 2.0)), "scale": (1.0, s, s)}


# ---------- 齒輪類 ----------
def build_gear(p):
    rotor = p.empty("Rotor")
    mb = MeshBuilder()
    web = circle(0.33, 12, phase_deg=15)
    hub = circle(0.16, 8, phase_deg=22.5)
    hole = circle(PIN_HOLE, 8, phase_deg=22.5)
    mb.ring_prism(gear_xz(), web, 0.0, 0.15, "M_Brass")
    mb.ring_prism(web, hub, 0.0, 0.11, "M_Brass", skip=("back", "outer", "inner"))
    mb.ring_prism(hub, hole, 0.0, 0.21, "M_Brass", skip=("back",))
    p.mesh("Rotor_Mesh", mb, parent=rotor)
    p.anims(rotor, spin_run, gear_trigger())


def build_chain_gear(p):
    rotor = p.empty("Rotor")
    mb = MeshBuilder()
    hub = circle(0.17, 8, phase_deg=22.5)
    hole = circle(PIN_HOLE, 8, phase_deg=22.5)
    mb.ring_prism(gear_xz(), hub, 0.0, 0.15, "M_Brass")
    mb.ring_prism(hub, hole, 0.0, 0.22, "M_Brass", skip=("back",))
    # 鏈條：一平一立交錯的 12 節，疊在齒輪正面、齒根圓附近（不佔齒槽，所以不影響咬合）
    for k in range(12):
        ang = 15.0 + 30.0 * k
        if k % 2 == 0:
            link = rect(0.40 - 0.06, 0.40 + 0.06, -0.105, 0.105)
            mb.prism(rot_pts(link, ang), 0.15, 0.20, "M_Steel", skip=("back",))
        else:
            link = rect(0.40 - 0.03, 0.40 + 0.03, -0.11, 0.11)
            mb.prism(rot_pts(link, ang), 0.15, 0.27, "M_Steel", skip=("back",))
    p.mesh("Rotor_Mesh", mb, parent=rotor)
    p.anims(rotor, spin_run, gear_trigger())


def build_worn_gear(p):
    rotor = p.empty("Rotor")
    mb = MeshBuilder()
    outline = gear_xz(worn_polar())
    web = circle(0.35, 12, phase_deg=15)
    hub = circle(0.18, 6, phase_deg=0)
    hole = circle(PIN_HOLE, 6, phase_deg=0)
    mb.ring_prism(outline, web, 0.0, 0.13, "M_Iron")
    mb.ring_prism(web, hub, 0.0, 0.07, "M_Iron", skip=("back", "outer", "inner"))
    mb.ring_prism(hub, hole, 0.0, 0.17, "M_Iron", skip=("back",))
    p.mesh("Rotor_Mesh", mb, parent=rotor)
    p.anims(rotor, spin_run, gear_trigger(9.0, 0.05))


def build_anchor(p):
    rotor = p.empty("Rotor")
    mb = MeshBuilder()
    hole = circle(PIN_HOLE, 8, phase_deg=22.5)
    # 黃銅齒輪盤
    mb.ring_prism(gear_xz(), hole, 0.0, 0.12, "M_Brass")
    # 鑄鐵船錨浮雕（凸出盤面 0.09）
    d0, d1 = 0.12, 0.21
    iron = "M_Iron"
    sk = ("back",)
    mb.ring_prism(circle(0.135, 8, phase_deg=22.5), hole, d0, d1 + 0.02, iron, skip=sk)          # 中心軸環
    mb.box(-0.065, 0.065, 0.10, 0.25, d0, d1, iron, skip=sk)                                      # 錨桿上段
    mb.box(-0.065, 0.065, -0.33, -0.10, d0, d1, iron, skip=sk)                                    # 錨桿下段
    mb.ring_prism(circle(0.10, 8, cz=0.315, phase_deg=22.5), circle(0.042, 8, cz=0.315, phase_deg=22.5),
                  d0, d1, iron, skip=sk, center=(0.0, 0.315))                                     # 錨環
    mb.box(-0.22, 0.22, 0.15, 0.235, d0, d1, iron, skip=sk)                                      # 橫桿
    crescent = arc(0.39, 201, 339, 8) + list(reversed(arc(0.26, 201, 339, 8)))
    mb.prism(crescent, d0, d1, iron, skip=sk)                                                     # 錨臂
    fluke = [(-0.35, 0.07), (-0.43, -0.085), (-0.205, -0.085)]
    mb.prism(fluke, d0, d1, iron, skip=sk)                                                        # 錨爪
    mb.prism(mirror_x(fluke), d0, d1, iron, skip=sk)
    p.mesh("Rotor_Mesh", mb, parent=rotor)
    p.anims(rotor, spin_run, gear_trigger(5.0, 0.09))


# ---------- 長鏈 ----------
def build_flywheel(p):
    rotor = p.empty("Rotor")
    mb = MeshBuilder()
    rim_o = circle(0.43, 16, phase_deg=11.25)
    rim_i = circle(0.32, 16, phase_deg=11.25)
    hub = circle(0.13, 8, phase_deg=22.5)
    hole = circle(PIN_HOLE, 8, phase_deg=22.5)
    mb.ring_prism(rim_o, rim_i, 0.0, 0.30, "M_Steel")                                   # 厚輪圈
    mb.ring_prism(rim_i, hub, 0.0, 0.10, "M_Iron", skip=("back", "outer", "inner"))     # 凹下去的盤面
    mb.ring_prism(hub, hole, 0.0, 0.30, "M_Steel", skip=("back",))                      # 輪轂
    for k in range(4):                                                                  # 輻條
        spoke = rect(0.12, 0.33, -0.04, 0.04)
        mb.prism(rot_pts(spoke, 45 + 90 * k), 0.10, 0.18, "M_Steel", skip=("back",))
    weight = arc(0.31, 222, 318, 5) + list(reversed(arc(0.14, 222, 318, 3)))            # 配重（靜止時在下方）
    mb.prism(weight, 0.10, 0.28, "M_Steel", skip=("back",))
    p.mesh("Rotor_Mesh", mb, parent=rotor)
    p.anims(rotor, spin_run, gear_trigger(9.0, 0.045))


# ---------- 基本 ----------
def build_shaft(p):
    axis_d = 0.18
    rotor = p.empty("Rotor", pivot=P(0, 0, axis_d))
    mb = MeshBuilder()
    mb.tube(P(-0.37, 0, axis_d), P(0.37, 0, axis_d), 0.06, 6, "M_Steel", skip=("start", "end"))
    for sx in (-1, 1):  # 六角接頭，伸到格子邊緣 x=±0.5
        mb.tube(P(sx * 0.36, 0, axis_d), P(sx * 0.50, 0, axis_d), 0.14, 6, "M_Steel")
        mb.tube(P(sx * 0.29, 0, axis_d), P(sx * 0.36, 0, axis_d), 0.095, 6, "M_Iron", skip=("end",))
    p.mesh("Rotor_Mesh", mb, pivot=P(0, 0, axis_d), parent=rotor)
    # 軸承座：鎖在軸釘上，不會轉
    sb = MeshBuilder()
    block = [(-0.15, -0.19), (0.15, -0.19), (0.15, -0.10), (0.11, -0.10), (0.11, 0.09), (0.06, 0.15), (-0.06, 0.15), (-0.11, 0.09), (-0.11, -0.10), (-0.15, -0.10)]
    sb.prism(block, 0.0, 0.31, "M_Iron", skip=("back",))
    p.mesh("Bearing", sb)
    p.anims(rotor, axle_run, axle_trigger)


def build_scrap(p):
    mb = MeshBuilder()
    plate = [(-0.40, -0.37), (0.37, -0.41), (0.42, 0.06), (0.30, 0.17), (0.31, 0.30), (0.17, 0.27), (0.08, 0.40), (-0.37, 0.39), (-0.42, 0.02)]
    mb.prism(plate, 0.0, 0.07, "M_Rust")
    patch = [(-0.33, -0.30), (0.02, -0.33), (0.07, -0.12), (-0.29, -0.06)]
    mb.prism(patch, 0.07, 0.11, "M_Iron", skip=("back",))
    for bx, bz, ph in ((-0.31, 0.30, 10), (0.31, -0.31, 25), (-0.33, -0.18, 0), (0.33, 0.02, 40)):
        mb.prism(circle(0.06, 6, bx, bz, ph), 0.07, 0.15, "M_Steel", skip=("back",))
    mb.prism(circle(0.135, 6, 0, 0, 8), 0.07, 0.32, "M_Iron", skip=("back",))   # 鎖在軸釘上的大螺帽
    body = p.mesh("Body", mb)

    def run(t):
        return {"rot": rz(math.radians(1.5) * math.sin(TAU * 6 * t / 2.0))}

    def trig(t):
        s = 1.0 + 0.06 * bump(t, 0.18)
        return {"rot": rz(decay_osc(t, 0.5, math.radians(6), 3.0)), "scale": (s, s, s)}

    p.anims(body, run, trig)


# ---------- 共鳴 ----------
def build_bell(p):
    cd = 0.193  # 鈴身中心的深度
    # 掛架：鎖在軸釘上，往上伸出一支掛臂
    fb = MeshBuilder()
    fb.box(-0.05, 0.05, 0.0, 0.36, 0.0, 0.05, "M_Iron")
    fb.box(-0.09, 0.09, 0.35, 0.43, 0.0, 0.27, "M_Iron")
    p.mesh("Bracket", fb)

    pivot = P(0, 0.35, cd)
    swing = p.empty("Swing", pivot=pivot)
    squash = Matrix.Translation((0, -cd, 0)) @ Matrix.Diagonal((1, 0.508, 1, 1)) @ Matrix.Translation((0, cd, 0))
    mb = MeshBuilder()
    # 鈴身：繞垂直軸的旋轉體，前後壓扁才塞得進 0.35 的厚度。
    # 斷面是「削角的長方形」而不是正八邊形：正面是一大片平面，鈴擺到 20 度軸釘都還包在裡面，不會從側面戳出來。
    c = 0.2
    flat = [(1, -(1 - c)), (1, 1 - c), (1 - c, 1), (-(1 - c), 1), (-1, 1 - c), (-1, -(1 - c)), (-(1 - c), -1), (1 - c, -1)]
    top = 0.29
    prof = [(0.0, 0.0), (0.09, 0.0), (0.17, 0.07), (0.215, 0.20), (0.235, 0.40), (0.26, 0.52), (0.305, 0.60), (0.305, 0.635), (0.0, 0.635)]
    prof = [(r, -t) for r, t in prof]
    mb.lathe(prof, 8, P(0, top, cd), (0, 0, 1), "M_Brass", xform=squash, section=flat)
    mb.box(-0.035, 0.035, top, 0.35, cd - 0.03, cd + 0.03, "M_Brass")   # 掛環
    p.mesh("Swing_Mesh", mb, pivot=pivot, parent=swing)

    cb = MeshBuilder()
    cz = top - 0.635 - 0.03
    cb.lathe([(0.0, -0.06), (0.065, -0.02), (0.065, 0.02), (0.0, 0.06)], 6, P(0, cz, cd), (0, 0, 1), "M_Iron", xform=squash)
    clap_pivot = P(0, top - 0.2, cd)
    clapper = p.mesh("Clapper", cb, pivot=clap_pivot, parent=swing)

    def run(t):
        return {"rot": rz(math.radians(4) * math.sin(TAU * t / 2.0))}

    def trig(t):
        return {"rot": rz(decay_osc(t, 0.6, math.radians(20), 2.0, 1.5))}

    def clap_run(t):
        return {"rot": rz(math.radians(-5) * math.sin(TAU * t / 2.0))}

    def clap_trig(t):
        return {"rot": rz(decay_osc(t, 0.6, math.radians(-30), 2.0, 1.5))}

    p.anims(swing, run, trig, 0.6)
    p.anims(clapper, clap_run, clap_trig, 0.6)


def build_tuning_fork(p):
    d0, d1 = 0.06, 0.20
    sb = MeshBuilder()
    base = [(-0.22, -0.10), (-0.22, -0.17), (-0.13, -0.25), (0.13, -0.25), (0.22, -0.17), (0.22, -0.10)]
    sb.prism(base, d0, d1, "M_Steel")                                        # U 形底
    sb.box(-0.05, 0.05, -0.38, -0.25, d0 + 0.01, d1 - 0.01, "M_Steel")       # 柄
    foot = [(-0.15, -0.43), (0.15, -0.43), (0.15, -0.38), (0.09, -0.34), (-0.09, -0.34), (-0.15, -0.38)]
    sb.prism(foot, 0.0, 0.24, "M_Iron", skip=("back",))                      # 固定座
    p.mesh("Stem", sb)

    # 兩根叉臂各自是一個物件，軸釘剛好落在兩臂之間
    def tine(name, sx):
        tb = MeshBuilder()
        xi, xo = sx * 0.11, sx * 0.22   # 內側、外側
        shape = [(xi, -0.10), (xo, -0.10), (xo, 0.39), ((xi + xo) / 2 + sx * 0.02, 0.43), (xi, 0.43)]
        tb.prism(shape, d0, d1, "M_Steel")
        return p.mesh(name, tb, pivot=P(sx * 0.165, -0.10, (d0 + d1) / 2))

    tl = tine("TineL", -1)
    tr = tine("TineR", 1)

    def mk(sign, run):
        if run:
            return lambda t: {"rot": rz(sign * math.radians(3) * math.sin(TAU * 8 * t / 2.0))}
        return lambda t: {"rot": rz(sign * decay_osc(t, 0.5, math.radians(9), 6.0, 1.5))}

    p.anims(tl, mk(1, True), mk(1, False))
    p.anims(tr, mk(-1, True), mk(-1, False))


def build_chime(p):
    fb = MeshBuilder()
    fb.box(-0.06, 0.06, -0.06, 0.36, 0.0, 0.05, "M_Iron")           # 背板（鎖在軸釘上）
    fb.box(-0.42, 0.42, 0.35, 0.43, 0.0, 0.35, "M_Iron")            # 橫樑
    for sx in (-1, 1):
        fb.box(sx * 0.42 - 0.03, sx * 0.42 + 0.03, 0.27, 0.43, 0.0, 0.35, "M_Iron")
    p.mesh("Frame", fb)

    # 管子盡量靠前、夠粗，中間那根才蓋得住軸釘（軸釘伸到深度 0.30）。
    # 中間那根左右擺超過約 4.7 度軸釘就會從側面露出來，所以它的擺幅比兩邊小。
    cd, radius = 0.274, 0.08
    tubes = []
    for i, (x, length) in enumerate(((-0.25, 0.75), (0.0, 0.57), (0.25, 0.39))):
        tb = MeshBuilder()
        top = 0.33
        tb.tube(P(x, top - length, cd), P(x, top, cd), radius, 8, "M_Brass", phase_deg=22.5)
        tubes.append(p.mesh("Tube%d" % (i + 1), tb, pivot=P(x, 0.35, cd)))

    run_amp = (2.0, 1.2, 1.6)     # 度；越短的管子晃得越快（一圈循環裡 1、2、3 次），第 0 格都在原位
    trig_amp = (8.0, 4.0, 9.0)
    for i, tube in enumerate(tubes):
        def run(t, i=i):
            return {"rot": rz(math.radians(run_amp[i]) * math.sin(TAU * (i + 1) * t / 2.0))}

        def trig(t, i=i):
            delay = 0.08 * i
            return {"rot": rz(decay_osc(t - delay, 0.55 - delay, math.radians(trig_amp[i]), 2.0, 1.5))}

        p.anims(tube, run, trig, 0.55)


# ---------- 鎖死 ----------
def build_rivet(p):
    mb = MeshBuilder()
    mb.prism(circle(0.43, 8, phase_deg=22.5), 0.0, 0.08, "M_Iron")                  # 八角墊片
    dome = [(0.335, 0.08), (0.315, 0.17), (0.245, 0.26), (0.13, 0.32), (0.0, 0.345)]
    mb.lathe(dome, 10, P(0, 0, 0), (0, -1, 0), "M_Steel", skip=("start",))          # 大圓頭
    body = p.mesh("Body", mb)

    def trig(t):
        s = 1.0 + 0.10 * bump(t, 0.16) - 0.03 * bump(t - 0.16, 0.2)
        return {"scale": (s, 1.0, s)}

    p.anims(body, None, trig)   # run 是靜止（鎖死的東西不動），軌道仍然存在


def build_vise(p):
    bb = MeshBuilder()
    bb.box(-0.42, 0.34, -0.38, -0.24, 0.0, 0.26, "M_Iron")                       # 滑座
    bb.tube(P(-0.20, -0.15, 0.15), P(0.20, -0.15, 0.15), 0.045, 6, "M_Steel")    # 夾口之間露出來的螺桿
    p.mesh("Base", bb)

    gap = 0.115   # 靜止時夾口內緣離中心的距離（軸釘半徑 0.05），trigger 時夾到 0.055
    # 左邊是固定顎（比較大），右邊是活動顎，後面帶螺桿和 T 形把手
    jl = MeshBuilder()
    jl.prism([(-0.42, -0.24), (-gap, -0.24), (-gap, 0.37), (-0.27, 0.37), (-0.34, 0.22), (-0.42, 0.06)], 0.03, 0.28, "M_Iron")
    jl.prism(rect(-gap - 0.09, -gap + 0.001, 0.06, 0.39), 0.02, 0.31, "M_Brass")   # 黃銅夾口片
    jaw_l = p.mesh("JawL", jl, pivot=P(-0.27, 0.0, 0.15))

    jr = MeshBuilder()
    jr.prism([(gap, -0.24), (0.31, -0.24), (0.31, 0.26), (0.25, 0.37), (gap, 0.37)], 0.03, 0.28, "M_Iron")
    jr.prism(rect(gap - 0.001, gap + 0.09, 0.06, 0.39), 0.02, 0.31, "M_Brass")
    jr.tube(P(0.31, 0.02, 0.15), P(0.39, 0.02, 0.15), 0.05, 6, "M_Steel", skip=("start",))
    jr.box(0.37, 0.43, -0.22, 0.26, 0.11, 0.19, "M_Steel")                       # 把手
    for hz in (-0.24, 0.28):
        jr.prism(circle(0.05, 6, 0.40, hz), 0.10, 0.20, "M_Steel")
    jaw_r = p.mesh("JawR", jr, pivot=P(0.27, 0.0, 0.15))

    def clamp(sign):
        def fn(t):
            c = smooth(t, 0.0, 0.07) * (1.0 - smooth(t, 0.30, 0.50))
            return {"loc": off(x=-sign * 0.06 * c)}
        return fn

    p.anims(jaw_r, None, clamp(1))
    p.anims(jaw_l, None, clamp(-1))


# ---------- 流動 ----------
def build_slider(p):
    rb = MeshBuilder()
    rb.box(-0.43, 0.43, -0.25, 0.25, 0.0, 0.05, "M_Iron")                    # 槽底
    for sz in (-1, 1):
        z0, z1 = (0.165, 0.27) if sz > 0 else (-0.27, -0.165)
        rb.box(-0.43, 0.43, z0, z1, 0.05, 0.21, "M_Steel", skip=("back",))  # 上下滑軌
    for sx in (-1, 1):
        x0, x1 = (0.36, 0.43) if sx > 0 else (-0.43, -0.36)
        rb.box(x0, x1, -0.165, 0.165, 0.05, 0.21, "M_Iron", skip=("back",))  # 兩端擋塊
    p.mesh("Rail", rb)

    sb = MeshBuilder()
    sb.ring_prism(rect(-0.20, 0.20, -0.155, 0.155), rect(-0.145, 0.145, -0.06, 0.06), 0.06, 0.33, "M_Brass")
    block = p.mesh("Block", sb, pivot=P(0, 0, 0.19))

    def run(t):
        return {"loc": off(x=0.085 * math.sin(TAU * t / 2.0))}

    def trig(t):
        return {"loc": off(x=decay_osc(t, 0.5, 0.11, 2.0, 1.2))}

    p.anims(block, run, trig)


def build_spring(p):
    z0, z1 = -0.37, 0.29
    height = z1 - z0
    bb = MeshBuilder()
    bb.box(-0.24, 0.24, -0.43, z0, 0.0, 0.33, "M_Iron")
    p.mesh("Base", bb)

    cb = MeshBuilder()
    cb.helix(0.0, 0.17, z0 + 0.05, z1 - 0.05, 0.18, 0.10, 3.5, 10, 0.05, "M_Steel")
    coil = p.mesh("Coil", cb, pivot=P(0, z0, 0.17))

    tb = MeshBuilder()
    tb.box(-0.24, 0.24, z1, z1 + 0.06, 0.01, 0.33, "M_Iron")
    cap = p.mesh("Cap", tb, pivot=P(0, z1, 0.17))

    def s_run(t):
        return 1.0 - 0.05 * (0.5 - 0.5 * math.cos(TAU * t / 2.0))

    def s_trig(t):
        return 1.0 - decay_osc(t, 0.5, 0.42, 1.5, 1.5)

    p.anims(coil, lambda t: {"scale": (1, 1, s_run(t))}, lambda t: {"scale": (1, 1, s_trig(t))})
    p.anims(cap, lambda t: {"loc": off(z=height * (s_run(t) - 1))}, lambda t: {"loc": off(z=height * (s_trig(t) - 1))})


def build_roller(p):
    axis_d = 0.185
    rotor = p.empty("Rotor", pivot=P(0, 0, axis_d))
    mb = MeshBuilder()
    mb.tube(P(-0.25, 0, axis_d), P(0.25, 0, axis_d), 0.15, 8, "M_Steel", phase_deg=22.5)        # 滾筒
    mb.tube(P(-0.31, 0, axis_d), P(0.31, 0, axis_d), 0.05, 6, "M_Steel", skip=("start", "end"))   # 心軸
    for k in range(2):  # 筒面上兩條深色凸稜，轉起來才看得出來（靜止時一條正對玩家）
        ang = math.radians(90 + 180 * k)
        c, s = math.cos(ang), math.sin(ang)
        pts = []
        for rr, tt in ((0.13, -0.035), (0.16, -0.035), (0.16, 0.035), (0.13, 0.035)):   # 半徑方向、切線方向
            pts.append((rr * c - tt * s, rr * s + tt * c))                             # (z, 深度)
        sh = Shell()
        a = [P(-0.25, z, axis_d + d) for z, d in pts]
        b = [P(0.25, z, axis_d + d) for z, d in pts]
        sh.add(a, "start")
        sh.add(list(reversed(b)), "end")
        for i in range(4):
            j = (i + 1) % 4
            sh.add([a[j], a[i], b[i], b[j]], "side")
        mb._commit(sh, "M_Iron")
    p.mesh("Rotor_Mesh", mb, pivot=P(0, 0, axis_d), parent=rotor)

    bb = MeshBuilder()
    post = [(0.31, -0.30), (0.42, -0.30), (0.42, 0.09), (0.39, 0.17), (0.34, 0.17), (0.31, 0.09)]
    bb.prism(post, 0.0, 0.31, "M_Iron")                                       # 兩端支架
    bb.prism(mirror_x(post), 0.0, 0.31, "M_Iron")
    bb.box(-0.31, 0.31, -0.33, -0.25, 0.0, 0.12, "M_Iron", skip=("back",))    # 底座橫條
    p.mesh("Bracket", bb)
    p.anims(rotor, axle_run, axle_trigger)


PARTS = [
    ("gear", build_gear),
    ("shaft", build_shaft),
    ("scrap", build_scrap),
    ("chain_gear", build_chain_gear),
    ("flywheel", build_flywheel),
    ("worn_gear", build_worn_gear),
    ("bell", build_bell),
    ("tuning_fork", build_tuning_fork),
    ("chime", build_chime),
    ("anchor", build_anchor),
    ("rivet", build_rivet),
    ("vise", build_vise),
    ("slider", build_slider),
    ("spring", build_spring),
    ("roller", build_roller),
]
GEAR_LIKE = ("gear", "chain_gear", "worn_gear", "anchor")
