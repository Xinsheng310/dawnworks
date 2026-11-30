# -*- coding: utf-8 -*-
"""
Clock Shift 機房場景：一次執行重建整個場景、匯出 room.glb、算預覽圖。

執行：
  D:\\Blender\\blender.exe -b --factory-startup --python art/room/build_room.py
  （加 `-- --no-render` 只匯出不算圖）

座標：本檔所有幾何都用「Godot 座標」寫（+X 右、+Y 上、+Z 朝玩家），
建立 Blender 物件時才換成 Blender 座標：Godot (x, y, z) -> Blender (x, -z, y)。
glTF 以 +Y Up 匯出後剛好回到 Godot 座標。
規格見 docs/asset_contract.md。
"""
import bpy
import json
import math
import os
import sys
from math import sin, cos, pi, tau, radians, atan2, hypot
from mathutils import Vector, Matrix

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
OUT_GLB = os.path.join(ROOT, "godot", "assets", "room", "room.glb")
PREVIEW_DIR = os.path.join(ROOT, "build", "room_preview")
FPS = 24

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
DO_RENDER = "--no-render" not in ARGS

# ---------------------------------------------------------------- 場景常數
DESK_Y = -3.9
CAM_POS = (0.0, 2.5, 15.0)
CAM_LOOK = (0.0, -0.8, 0.0)
CAM_VFOV = 40.0

# 右牆：從 (6, z=0) 這個牆角往右前方斜出去
SIDE_DEG = 35.0
SIDE_YAW = radians(-SIDE_DEG)
DIRX, DIRZ = cos(radians(SIDE_DEG)), sin(radians(SIDE_DEG))   # 沿牆方向
NRMX, NRMZ = -sin(radians(SIDE_DEG)), cos(radians(SIDE_DEG))  # 牆面法線（朝室內）

# 鐘面（右牆座標：t 沿牆、y 高度、zl 離牆距離）
CLOCK_T = 2.8
CLOCK_Y = 1.0
CLOCK_R = 2.6
CLOCK_ZL = -0.5          # 鐘面在牆外 0.5
WIN_R = 2.75
WIN_SILL = -1.9
LAMP_DROP = 0.3          # 燈具本體比吊掛點再低多少（太低會擋到最上排格子）


def side_to_world(t, y, zl):
    return (6.0 + t * DIRX + zl * NRMX, y, t * DIRZ + zl * NRMZ)


# ---------------------------------------------------------------- 材質（預覽用平塗）
MAT_DEF = {
    "M_Brass":     ((0.47, 0.34, 0.12), 0.0),
    "M_Iron":      ((0.17, 0.14, 0.12), 0.0),
    "M_Steel":     ((0.42, 0.42, 0.43), 0.0),
    "M_Rust":      ((0.42, 0.19, 0.08), 0.0),
    "M_Wood":      ((0.22, 0.13, 0.07), 0.0),
    "M_Concrete":  ((0.34, 0.33, 0.31), 0.0),
    "M_Paper":     ((0.74, 0.64, 0.44), 0.0),
    "M_Glass":     ((0.26, 0.33, 0.43), 0.0),
    "M_Dark":      ((0.012, 0.012, 0.016), 0.0),
    "M_Emit_Fire": ((1.0, 0.33, 0.05), 1.0),
    "M_Emit_Lamp": ((1.0, 0.88, 0.66), 1.0),
}
MATS = {}


def make_materials():
    for name, (col, emit) in MAT_DEF.items():
        m = bpy.data.materials.new(name)
        try:
            m.use_nodes = True
        except Exception:
            pass
        m.use_backface_culling = True     # 匯出成單面，繞線錯了在引擎裡看得出來
        bsdf = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        bsdf.inputs["Base Color"].default_value = (*col, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.75
        bsdf.inputs["Metallic"].default_value = 0.0
        if emit > 0:
            bsdf.inputs["Emission Color"].default_value = (*col, 1.0)
            bsdf.inputs["Emission Strength"].default_value = emit
        m.diffuse_color = (*col, 1.0)
        MATS[name] = m


def set_emission(name, col, strength):
    bsdf = next(n for n in MATS[name].node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Emission Color"].default_value = (*col, 1.0)
    bsdf.inputs["Emission Strength"].default_value = strength


# ---------------------------------------------------------------- 小工具
def T(x, y, z):
    return Matrix.Translation((x, y, z))


def RX(a):
    return Matrix.Rotation(a, 4, 'X')


def RY(a):
    return Matrix.Rotation(a, 4, 'Y')


def RZ(a):
    return Matrix.Rotation(a, 4, 'Z')


class MB:
    """網格累積器（Godot 座標，節點本地）。封閉形體會自動把面朝外。"""

    def __init__(self):
        self.v = []
        self.f = []          # (頂點索引, 材質名, uv 函式或 None)
        self.M = [Matrix.Identity(4)]
        self.uvmode = None

    def push(self, m):
        self.M.append(self.M[-1] @ m)

    def pop(self):
        self.M.pop()

    def add(self, pts, faces, mat, closed=True, drop=()):
        M = self.M[-1]
        P = [M @ Vector(p) for p in pts]
        flip = False
        if closed:
            vol = 0.0
            for f in faces:
                a = P[f[0]]
                for i in range(1, len(f) - 1):
                    vol += a.dot(P[f[i]].cross(P[f[i + 1]]))
            flip = vol < 0
        base = len(self.v)
        self.v.extend(P)
        for k, f in enumerate(faces):
            if k in drop:
                continue
            if flip:
                f = tuple(reversed(f))
            m = mat[k] if isinstance(mat, (list, tuple)) else mat
            self.f.append((tuple(base + i for i in f), m, self.uvmode))

    # ---- 開放的面（要給法線方向）
    def poly(self, pts, mat, nhint):
        M = self.M[-1]
        P = [M @ Vector(p) for p in pts]
        n = Vector((0, 0, 0))
        for i in range(len(P)):
            a, b = P[i], P[(i + 1) % len(P)]
            n += Vector(((a.y - b.y) * (a.z + b.z), (a.z - b.z) * (a.x + b.x), (a.x - b.x) * (a.y + b.y)))
        h = M.to_3x3() @ Vector(nhint)
        idx = list(range(len(P)))
        if n.dot(h) < 0:
            idx.reverse()
        base = len(self.v)
        self.v.extend(P)
        self.f.append((tuple(base + i for i in idx), mat, self.uvmode))

    def quad(self, p0, p1, p2, p3, mat, nhint):
        self.poly([p0, p1, p2, p3], mat, nhint)

    def flatbar(self, p, q, w, z, mat):
        """XY 平面上的一條扁線（單面，朝 +Z）。"""
        px, py = p
        qx, qy = q
        L = hypot(qx - px, qy - py)
        nx, ny = -(qy - py) / L * w / 2, (qx - px) / L * w / 2
        self.quad((px - nx, py - ny, z), (qx - nx, qy - ny, z), (qx + nx, qy + ny, z), (px + nx, py + ny, z),
                  mat, (0, 0, 1))

    # ---- 封閉形體
    def box(self, c, s, mat, drop=()):
        cx, cy, cz = c
        hx, hy, hz = s[0] / 2, s[1] / 2, s[2] / 2
        pts = [(cx + dx * hx, cy + dy * hy, cz + dz * hz) for dz in (-1, 1) for dy in (-1, 1) for dx in (-1, 1)]
        names = ['-z', '+z', '-y', '+y', '-x', '+x']
        faces = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)]
        self.add(pts, faces, mat, True, {names.index(d) for d in drop})

    def bar(self, p, q, w, z0, z1, mat, ext=0.0):
        """XY 平面上的一根方條（有厚度）。"""
        px, py = p
        qx, qy = q
        L = hypot(qx - px, qy - py)
        self.push(T((px + qx) / 2, (py + qy) / 2, 0) @ RZ(atan2(qy - py, qx - px)))
        self.box((0, 0, (z0 + z1) / 2), (L + 2 * ext, w, z1 - z0), mat)
        self.pop()

    def cyl(self, p0, p1, r0, mat, r1=None, n=8, caps=(True, True), phase=0.0):
        a = Vector(p0)
        b = Vector(p1)
        ax = (b - a).normalized()
        ref = Vector((0, 1, 0)) if abs(ax.y) < 0.9 else Vector((1, 0, 0))
        u = ref.cross(ax).normalized()
        w = ax.cross(u)
        if r1 is None:
            r1 = r0
        pts = []
        ring = []
        for (c, r) in ((a, r0), (b, r1)):
            if r <= 1e-6:
                ring.append([len(pts)])
                pts.append(tuple(c))
            else:
                idx = []
                for i in range(n):
                    ang = phase + tau * i / n
                    idx.append(len(pts))
                    pts.append(tuple(c + (cos(ang) * u + sin(ang) * w) * r))
                ring.append(idx)
        A, B = ring
        faces = []
        drop = set()
        for i in range(n):
            j = (i + 1) % n
            if len(A) == 1:
                faces.append((A[0], B[j], B[i]))
            elif len(B) == 1:
                faces.append((A[i], A[j], B[0]))
            else:
                faces.append((A[i], A[j], B[j], B[i]))
        if len(A) > 1:
            faces.append(tuple(reversed(A)))
            if not caps[0]:
                drop.add(len(faces) - 1)
        if len(B) > 1:
            faces.append(tuple(B))
            if not caps[1]:
                drop.add(len(faces) - 1)
        self.add(pts, faces, mat, True, drop)

    def pyramid(self, p, nrm, r, h, mat):
        """鉚釘：四角錐。"""
        nv = Vector(nrm).normalized()
        self.cyl(p, tuple(Vector(p) + nv * h), r, mat, r1=0.0, n=4, caps=(False, False), phase=pi / 4)

    def lathe(self, prof, mat, n=12, phase=0.0, cap0=True, cap1=True):
        """繞本地 Y 軸旋轉成形。prof = [(半徑, 高度), ...]。"""
        rings = []
        pts = []
        for (r, y) in prof:
            if r <= 1e-6:
                rings.append([len(pts)])
                pts.append((0.0, y, 0.0))
            else:
                idx = []
                for i in range(n):
                    a = phase + tau * i / n
                    idx.append(len(pts))
                    pts.append((r * sin(a), y, r * cos(a)))
                rings.append(idx)

        def m(k):
            return mat[k] if isinstance(mat, (list, tuple)) else mat
        faces = []
        mats = []
        drop = set()
        for k in range(len(rings) - 1):
            A, B = rings[k], rings[k + 1]
            if len(A) == 1 and len(B) == 1:
                continue
            for i in range(n):
                j = (i + 1) % n
                if len(A) == 1:
                    f = (A[0], B[j], B[i])
                elif len(B) == 1:
                    f = (A[i], A[j], B[0])
                else:
                    f = (A[i], A[j], B[j], B[i])
                faces.append(f)
                mats.append(m(k))
        A, B = rings[0], rings[-1]
        if len(A) > 1:
            faces.append(tuple(reversed(A)))
            mats.append(m(0))
            if not cap0:
                drop.add(len(faces) - 1)
        if len(B) > 1:
            faces.append(tuple(B))
            mats.append(m(len(rings) - 2))
            if not cap1:
                drop.add(len(faces) - 1)
        self.add(pts, faces, mats, True, drop)

    def polar_prism(self, prof, z0, z1, mat, r_hole=0.0):
        """XY 平面上的極座標輪廓 [(r, 角度), ...] 沿 Z 擠出；r_hole > 0 中間挖空。"""
        n = len(prof)
        pts = []
        for z in (z0, z1):
            for (r, a) in prof:
                pts.append((r * cos(a), r * sin(a), z))
        O0 = list(range(n))
        O1 = list(range(n, 2 * n))
        faces = []
        if r_hole > 0:
            for z in (z0, z1):
                for (r, a) in prof:
                    pts.append((r_hole * cos(a), r_hole * sin(a), z))
            I0 = list(range(2 * n, 3 * n))
            I1 = list(range(3 * n, 4 * n))
        else:
            pts.append((0, 0, z0))
            pts.append((0, 0, z1))
            c0, c1 = 2 * n, 2 * n + 1
        for i in range(n):
            j = (i + 1) % n
            faces.append((O0[i], O0[j], O1[j], O1[i]))
            if r_hole > 0:
                faces.append((O1[i], O1[j], I1[j], I1[i]))
                faces.append((O0[j], O0[i], I0[i], I0[j]))
                faces.append((I0[j], I0[i], I1[i], I1[j]))
            else:
                faces.append((O1[i], O1[j], c1))
                faces.append((O0[j], O0[i], c0))
        self.add(pts, faces, mat, True)

    def prism(self, pts2d, z0, z1, mat):
        n = len(pts2d)
        pts = [(x, y, z0) for (x, y) in pts2d] + [(x, y, z1) for (x, y) in pts2d]
        faces = [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)]
        faces.append(tuple(reversed(range(n))))
        faces.append(tuple(range(n, 2 * n)))
        self.add(pts, faces, mat, True)

    def ring(self, r_in, r_out, z0, z1, mat, n=16, phase=0.0):
        self.polar_prism([(r_out, phase + tau * i / n) for i in range(n)], z0, z1, mat, r_hole=r_in)

    def gear(self, teeth, r_root, r_tip, z0, z1, mat, r_hole=0.0, phase=0.0):
        """齒輪：其中一齒正對角度 phase。"""
        pa = tau / teeth
        prof = []
        for i in range(teeth):
            th = phase + i * pa
            prof += [(r_root, th - 0.30 * pa), (r_tip, th - 0.15 * pa), (r_tip, th + 0.15 * pa), (r_root, th + 0.30 * pa)]
        self.polar_prism(prof, z0, z1, mat, r_hole)


# ---------------------------------------------------------------- 建物件
OBJS = {}
REST = {}       # 有動畫的物件的靜止姿勢（位置、旋轉）


def make_obj(name, mb, origin=(0, 0, 0), yaw=0.0, parent=None):
    me = bpy.data.meshes.new(name)
    me.from_pydata([(v.x, -v.z, v.y) for v in mb.v], [], [f[0] for f in mb.f])
    names = []
    for f in mb.f:
        if f[1] not in names:
            names.append(f[1])
    for n in names:
        me.materials.append(MATS[n])
    uvl = me.uv_layers.new(name="UVMap")
    for poly, f in zip(me.polygons, mb.f):
        poly.material_index = names.index(f[1])
        poly.use_smooth = False
        P = [mb.v[i] for i in f[0]]
        nrm = Vector((0, 0, 0))
        for i in range(len(P)):
            a, b = P[i], P[(i + 1) % len(P)]
            nrm += Vector(((a.y - b.y) * (a.z + b.z), (a.z - b.z) * (a.x + b.x), (a.x - b.x) * (a.y + b.y)))
        ax, ay, az = abs(nrm.x), abs(nrm.y), abs(nrm.z)
        for li, p in zip(poly.loop_indices, P):
            if f[2] is not None:
                uv = f[2](p)
            elif ax >= ay and ax >= az:      # 方塊投影，1 單位 = 1 張貼圖寬
                uv = (p.z, p.y)
            elif ay >= az:
                uv = (p.x, p.z)
            else:
                uv = (p.x, p.y)
            uvl.data[li].uv = uv
    if me.validate(verbose=False):
        print("WARN: validate 修改了網格", name)
    me.update()
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    ob.rotation_mode = 'XYZ'
    ob.location = (origin[0], -origin[2], origin[1])
    ob.rotation_euler = (0.0, 0.0, yaw)
    if parent is not None:
        ob.parent = parent
    OBJS[name] = ob
    return ob


def animate(ob, anim_name, fn, length_s):
    """fn(t) 回傳 dict：rx/ry/rz（繞 Godot 本地軸的弧度）或 loc（Godot 座標的位移）。
    每個影格都下關鍵影格，再推進同名的 NLA 軌（同名軌匯出時合併成一個動畫）。"""
    nframes = int(round(length_s * FPS))
    base_rot = ob.rotation_euler.copy()
    base_loc = ob.location.copy()
    REST.setdefault(ob.name, (base_loc.copy(), base_rot.copy()))
    keys = fn(0.0).keys()
    for f in range(nframes + 1):
        r = fn(f / FPS)
        if 'loc' in keys:
            o = r['loc']
            ob.location = (base_loc.x + o[0], base_loc.y - o[2], base_loc.z + o[1])
            ob.keyframe_insert('location', frame=f)
        if any(k in keys for k in ('rx', 'ry', 'rz')):
            ob.rotation_euler = (base_rot.x + r.get('rx', 0.0), base_rot.y - r.get('rz', 0.0),
                                 base_rot.z + r.get('ry', 0.0))
            ob.keyframe_insert('rotation_euler', frame=f)
    ad = ob.animation_data
    act = ad.action
    act.name = anim_name + "__" + ob.name
    slot = getattr(ad, "action_slot", None)
    ad.action = None
    tr = ad.nla_tracks.new()
    tr.name = anim_name
    st = tr.strips.new(anim_name, 0, act)
    if hasattr(st, "action_slot") and st.action_slot is None and slot is not None:
        st.action_slot = slot
    tr.mute = True                      # 靜止姿勢不受動畫影響；匯出器會逐軌解除靜音來烘焙
    ob.location = base_loc
    ob.rotation_euler = base_rot


def install_anim(ob, name, offset, length_s=0.75):
    def fn(t):
        u = min(1.0, t / length_s)
        k = (1.0 - u) ** 3
        return {'loc': (offset[0] * k, offset[1] * k, offset[2] * k)}
    animate(ob, name, fn, length_s)


def smooth(u):
    u = max(0.0, min(1.0, u))
    return u * u * (3 - 2 * u)


# ================================================================ 牆
def build_wall():
    mb = MB()
    xs = [-11, -8, -5, -2, 1, 4, 6]
    ys = [-12, -8, -4, 0, 4, 8, 12]
    for i in range(len(xs) - 1):
        for j in range(len(ys) - 1):
            mb.quad((xs[i], ys[j], 0), (xs[i + 1], ys[j], 0), (xs[i + 1], ys[j + 1], 0), (xs[i], ys[j + 1], 0),
                    "M_Concrete", (0, 0, 1))
    zs = [0, 4, 8, 12, 16]
    for i in range(len(zs) - 1):          # 左牆
        for j in range(len(ys) - 1):
            mb.quad((-11, ys[j], zs[i]), (-11, ys[j], zs[i + 1]), (-11, ys[j + 1], zs[i + 1]), (-11, ys[j + 1], zs[i]),
                    "M_Concrete", (1, 0, 0))
    mb.quad((-11, -12, -4), (18, -12, -4), (18, -12, 16), (-11, -12, 16), "M_Dark", (0, 1, 0))   # 地板
    mb.quad((-11, 12, -4), (18, 12, -4), (18, 12, 16), (-11, 12, 16), "M_Dark", (0, -1, 0))      # 天花板
    make_obj("Wall", mb)


# ================================================================ 面板
def build_panel():
    mb = MB()
    I, B, S = "M_Iron", "M_Brass", "M_Steel"
    mb.box((0, 0, 0.05), (6.0, 6.0, 0.10), I, drop=('-z',))                 # 背板，格子底面在 z=0.10
    # 格線：寬 0.10、比格底高 0.06，格子內緣 0.90
    for k in range(6):
        y = -2.5 + k
        mb.box((0, y, 0.13), (5.10, 0.10, 0.06), B, drop=('-z',))
    for k in range(6):
        x = -2.5 + k
        for r in range(5):
            y = -2.0 + r
            mb.box((x, y, 0.13), (0.10, 0.90, 0.06), B, drop=('-z',))
    # 外框：上、下、右三邊凸起；左邊留給鍋爐出力齒輪上下滑動，所以是平的滑軌
    mb.box((0, 2.79, 0.20), (6.0, 0.42, 0.20), B, drop=('-z',))
    mb.box((0, -2.79, 0.20), (6.0, 0.42, 0.20), B, drop=('-z',))
    mb.box((2.79, 0, 0.20), (0.42, 5.16, 0.20), B, drop=('-z',))
    # 左側滑軌板（超出外框到 x=-3.7，高度和格底一樣）
    mb.box((-3.35, 0, 0.05), (0.70, 5.50, 0.10), I, drop=('-z',))
    mb.box((-3.35, 2.86, 0.15), (0.70, 0.22, 0.30), I, drop=('-z',))        # 滑軌上下擋塊
    mb.box((-3.35, -2.86, 0.15), (0.70, 0.22, 0.30), I, drop=('-z',))
    for sx in (-1, 1):                                                     # 四角螺栓
        for sy in (-1, 1):
            mb.cyl((sx * 2.79, sy * 2.79, 0.30), (sx * 2.79, sy * 2.79, 0.39), 0.13, S, n=6)
    for r in range(5):                                                     # 25 根軸釘
        for c in range(5):
            x, y = c - 2, 2 - r
            mb.cyl((x, y, 0.10), (x, y, 0.40), 0.05, S, n=6, caps=(False, True))
    make_obj("Panel", mb)


# ================================================================ 鍋爐
BOILER_O = (-6.05, DESK_Y, 0.5)


def build_boiler():
    mb = MB()
    I, R, B = "M_Iron", "M_Rust", "M_Brass"
    n = 16
    prof = [(2.2, 0), (2.2, 0.3), (2.05, 0.3), (2.05, 2.5), (2.14, 2.5), (2.14, 2.75), (2.05, 2.75),
            (2.05, 4.35), (2.14, 4.35), (2.14, 4.6), (1.95, 4.75), (1.5, 5.2), (0.8, 5.52),
            (0.28, 5.62), (0.28, 5.8), (0, 5.8)]
    mats = [I, I, I, I, R, I, I, I, R, I, I, I, I, I, I]
    mb.lathe(prof, mats, n=n, phase=pi / n, cap0=False)
    # 鉚釘
    for (y, rb) in ((0.15, 2.2), (2.625, 2.14), (4.475, 2.14)):
        for k in range(-5, 6):
            a = k * radians(15)
            mb.pyramid((rb * 0.975 * sin(a), y, rb * 0.975 * cos(a)), (sin(a), 0, cos(a)), 0.09, 0.11, I)
    # 爐門：框、鐵柵、後面的暗底
    for sx in (-1, 1):
        mb.box((sx * 0.95, 1.25, 1.95), (0.3, 1.9, 0.7), R)
    mb.box((0, 2.05, 1.95), (1.6, 0.3, 0.7), R)
    mb.box((0, 0.45, 1.95), (1.6, 0.3, 0.7), R)
    mb.quad((-0.8, 0.6, 2.04), (0.8, 0.6, 2.04), (0.8, 1.9, 2.04), (-0.8, 1.9, 2.04), "M_Dark", (0, 0, 1))
    for x in (-0.48, -0.16, 0.16, 0.48):
        mb.box((x, 1.25, 2.24), (0.14, 1.3, 0.12), I)
    for sx in (-1, 1):
        for y in (0.45, 2.05):
            mb.pyramid((sx * 0.95, y, 2.3), (0, 0, 1), 0.1, 0.1, I)
    for y in (0.8, 1.7):
        mb.box((1.18, y, 2.1), (0.22, 0.26, 0.3), I)                       # 鉸鏈
    mb.box((-1.18, 1.25, 2.1), (0.22, 0.2, 0.3), I)                        # 門栓
    # 壓力錶
    gx, gy = -0.5, 3.55
    mb.box((gx, gy, 2.03), (0.3, 0.3, 0.3), I)
    mb.cyl((gx, gy, 2.1), (gx, gy, 2.3), 0.46, B, n=12)
    mb.cyl((gx, gy, 2.3), (gx, gy, 2.33), 0.38, "M_Paper", n=12, caps=(False, True))
    mb.bar((gx - 0.06, gy - 0.05), (gx + 0.24, gy + 0.2), 0.06, 2.33, 2.36, "M_Dark")
    mb.box((gx, gy - 0.6, 2.06), (0.12, 0.34, 0.12), B)
    # 檢修蓋板
    mb.box((0.6, 3.5, 1.93), (0.9, 0.6, 0.2), R)
    for sx in (-1, 1):
        for sy in (-1, 1):
            mb.pyramid((0.6 + sx * 0.35, 3.5 + sy * 0.2, 2.03), (0, 0, 1), 0.07, 0.08, I)
    # 煙管：從頂蓋往上，轉彎進牆
    cx, cz = -1.15, 0.35
    mb.cyl((cx, 4.9, cz), (cx, 7.2, cz), 0.4, R, n=8, caps=(False, True))
    mb.cyl((cx, 5.5, cz), (cx, 5.66, cz), 0.52, I, n=8)
    mb.cyl((cx, 6.8, cz), (cx, 6.8, -0.5), 0.4, R, n=8, caps=(False, False))
    mb.cyl((cx, 6.8, -0.5), (cx, 6.8, -0.4), 0.5, I, n=8)
    # 右側的傳動柱（出力齒輪沿著它上下換排）
    mb.box((2.115, 3.9, -0.225), (0.43, 5.5, 0.55), I)
    mb.box((2.115, 1.1, -0.2), (0.56, 0.14, 0.62), I)
    mb.box((2.115, 6.7, -0.2), (0.56, 0.14, 0.62), I)
    boiler = make_obj("Boiler", mb, BOILER_O)

    # 火：爐門鐵柵後面的炭床和火舌
    fb = MB()
    fb.box((0, -0.52, 0.0), (1.6, 0.26, 0.08), "M_Emit_Fire", drop=('-z',))
    for (x, h, dx) in ((-0.62, 0.55, 0.05), (-0.31, 0.85, -0.06), (0.0, 0.68, 0.07), (0.32, 0.95, -0.04), (0.63, 0.6, 0.03)):
        fb.poly([(x - 0.17, -0.4, 0.03), (x + 0.17, -0.4, 0.03), (x + dx, -0.4 + h, 0.03)], "M_Emit_Fire", (0, 0, 1))
    make_obj("BoilerFire", fb, (0, 1.25, 2.08), parent=boiler)


def build_boiler_out():
    st = MB()
    st.box((-0.94, 0, 0.2), (0.56, 0.6, 0.6), "M_Iron")                    # 夾在傳動柱上的滑座
    st.box((-0.36, 0, 0.30), (0.72, 0.16, 0.08), "M_Iron")                 # 托住齒輪軸的橋臂
    st.cyl((0, 0, 0.25), (0, 0, 0.36), 0.1, "M_Iron", n=6)
    out = make_obj("BoilerOut", st, (-3.0, 0.0, 0.10))
    r = MB()
    r.gear(12, 0.44, 0.56, 0.0, 0.15, "M_Brass")                           # 規格同零件齒輪，一齒正對 +X
    r.cyl((0, 0, 0.15), (0, 0, 0.25), 0.15, "M_Steel", n=6, caps=(False, True))
    rotor = make_obj("Rotor", r, (0, 0, 0), parent=out)
    animate(rotor, "boiler_run", lambda t: {'rz': tau * t / 2.0}, 2.0)


# ================================================================ 桌子與桌上物
def build_desk():
    mb = MB()
    W = "M_Wood"
    for i in range(5):                                                    # 5 片桌板，z 0.5～10
        z0 = 0.5 + i * 1.91
        mb.box((0, -0.175, z0 + 0.93), (20.0, 0.35, 1.86), W)
    mb.box((0, -0.8, 9.85), (19.6, 0.9, 0.15), W)
    for sx in (-1, 1):
        for z in (1.0, 9.4):
            mb.box((sx * 9.4, -4.2, z), (0.6, 7.7, 0.6), W)
    make_obj("Desk", mb, (0, DESK_Y, 0))


def build_desk_props():
    mb = MB()
    # 油壺（右）
    mb.push(T(6.4, 0, 2.6))
    mb.lathe([(0.36, 0), (0.38, 0.5), (0.3, 0.72), (0.12, 0.92), (0.07, 1.0), (0, 1.0)], "M_Brass", n=8)
    mb.cyl((-0.05, 0.93, 0), (-0.62, 1.4, 0), 0.055, "M_Brass", r1=0.04, n=5)
    mb.cyl((-0.6, 1.4, 0), (-0.84, 1.34, 0), 0.04, "M_Brass", n=5)
    mb.box((0.5, 0.74, 0), (0.3, 0.07, 0.12), "M_Brass")
    mb.box((0.62, 0.5, 0), (0.07, 0.5, 0.12), "M_Brass")
    mb.box((0.5, 0.26, 0), (0.3, 0.07, 0.12), "M_Brass")
    mb.pop()
    # 扳手（右，平放）
    mb.push(T(5.0, 0.045, 3.15) @ RY(radians(20)))
    S = "M_Steel"
    mb.box((0, 0, 0), (1.2, 0.09, 0.18), S)
    mb.box((0.66, 0, 0), (0.14, 0.09, 0.46), S)
    for sz in (-1, 1):
        mb.box((0.86, 0, sz * 0.17), (0.3, 0.09, 0.12), S)
    mb.box((-0.66, 0, 0), (0.12, 0.09, 0.36), S)
    for sz in (-1, 1):
        mb.box((-0.82, 0, sz * 0.13), (0.22, 0.09, 0.1), S)
    mb.pop()
    # 筆記本和鉛筆（左）
    mb.push(T(-5.3, 0, 3.3) @ RY(radians(-12)))
    mb.box((0, 0.03, 0), (1.25, 0.06, 0.95), "M_Dark")
    mb.box((0.02, 0.09, 0), (1.15, 0.06, 0.87), "M_Paper")
    mb.cyl((-0.32, 0.155, 0.22), (0.36, 0.155, -0.12), 0.04, "M_Wood", n=4)
    mb.pop()
    make_obj("DeskProps", mb, (0, DESK_Y, 0))


# ================================================================ 吊燈
def build_lamp():
    mb = MB()
    I = "M_Iron"
    mb.cyl((0, 0, 0), (0, 7.4, 0), 0.04, "M_Dark", n=4, caps=(False, False))        # 吊線到天花板
    # 規格的 (0, 4.6, 1.6) 在規定鏡頭的畫面外，所以原點留在那裡當吊掛點，燈具本體往下掛 LAMP_DROP
    mb.cyl((0, -0.42 - LAMP_DROP, 0), (0, 0, 0), 0.07, I, n=6)
    mb.push(T(0, -LAMP_DROP, 0))
    # 鐵罩（外殼加內面）
    mb.lathe([(0, -0.38), (0.12, -0.4), (0.26, -0.52), (0.48, -0.76), (1.0, -1.04), (1.05, -1.16),
              (0.95, -1.16), (0.3, -0.9), (0, -0.9)], I, n=10)
    # 護網
    for i in range(6):
        a = tau * i / 6
        s, c = sin(a), cos(a)
        p0 = (0.5 * s, -1.14, 0.5 * c)
        p1 = (0.44 * s, -1.45, 0.44 * c)
        p2 = (0.2 * s, -1.62, 0.2 * c)
        mb.cyl(p0, p1, 0.03, I, n=4, caps=(False, False))
        mb.cyl(p1, p2, 0.03, I, n=4, caps=(False, False))
    mb.lathe([(0.41, -1.48), (0.47, -1.48), (0.47, -1.42), (0.41, -1.42), (0.41, -1.48)], I, n=8, cap0=False, cap1=False)
    mb.lathe([(0.16, -1.66), (0.23, -1.66), (0.23, -1.6), (0.16, -1.6), (0.16, -1.66)], I, n=8, cap0=False, cap1=False)
    mb.pop()
    lamp = make_obj("Lamp", mb, (0, 4.6, 1.6))
    b = MB()
    b.lathe([(0.18, 0.36), (0.3, 0.2), (0.36, 0.0), (0.3, -0.2), (0.14, -0.32), (0, -0.34)], "M_Emit_Lamp", n=8)
    make_obj("LampBulb", b, (0, -1.25 - LAMP_DROP, 0), parent=lamp)


# ================================================================ 右牆與鐘面
def build_sidewall():
    mb = MB()
    C = "M_Concrete"
    TC, YC, RW, YS = CLOCK_T, CLOCK_Y, WIN_R, WIN_SILL
    tl, tr = TC - RW, TC + RW
    N = 12
    arch = [(TC + RW * cos(pi - pi * i / N), YC + RW * sin(pi - pi * i / N)) for i in range(N + 1)]
    Z = (0, 0, 1)
    mb.quad((0, -12, 0), (9, -12, 0), (9, YS, 0), (0, YS, 0), C, Z)                   # 窗台以下
    mb.quad((0, YS, 0), (tl, YS, 0), (tl, 12, 0), (0, 12, 0), C, Z)                   # 窗左
    mb.quad((tr, YS, 0), (9, YS, 0), (9, 12, 0), (tr, 12, 0), C, Z)                   # 窗右
    for i in range(N):                                                               # 拱頂以上
        (a0, b0), (a1, b1) = arch[i], arch[i + 1]
        mb.quad((a0, b0, 0), (a1, b1, 0), (a1, 12, 0), (a0, 12, 0), C, Z)
        mb.quad((a0, b0, 0), (a1, b1, 0), (a1, b1, -0.4), (a0, b0, -0.4), C,
                (TC - (a0 + a1) / 2, YC - (b0 + b1) / 2, 0))                         # 窗洞內側
        f0 = (TC + (RW + 0.22) * cos(pi - pi * i / N), YC + (RW + 0.22) * sin(pi - pi * i / N))
        f1 = (TC + (RW + 0.22) * cos(pi - pi * (i + 1) / N), YC + (RW + 0.22) * sin(pi - pi * (i + 1) / N))
        mb.quad((a0, b0, 0.03), (a1, b1, 0.03), (f1[0], f1[1], 0.03), (f0[0], f0[1], 0.03), "M_Iron", Z)   # 鐵窗框
    mb.quad((tl, YS, 0), (tl, YC, 0), (tl, YC, -0.4), (tl, YS, -0.4), C, (1, 0, 0))
    mb.quad((tr, YS, 0), (tr, YC, 0), (tr, YC, -0.4), (tr, YS, -0.4), C, (-1, 0, 0))
    mb.quad((tr, YS, 0.03), (tr + 0.22, YS, 0.03), (tr + 0.22, YC, 0.03), (tr, YC, 0.03), "M_Iron", Z)
    mb.box((TC, YS - 0.1, -0.075), (2 * RW, 0.2, 0.65), C)                            # 窗台
    mb.quad((-4, -8, -3.0), (12, -8, -3.0), (12, 10, -3.0), (-4, 10, -3.0), "M_Dark", Z)   # 窗外夜色
    make_obj("SideWall", mb, (6.0, 0.0, 0.0), yaw=SIDE_YAW)


ROMAN = {1: "I", 2: "II", 3: "III", 4: "IV", 5: "V", 6: "VI", 7: "VII", 8: "VIII", 9: "IX", 10: "X", 11: "XI", 12: "XII"}


def build_clock():
    R = CLOCK_R
    origin = side_to_world(CLOCK_T, CLOCK_Y, CLOCK_ZL)
    D = "M_Dark"
    mb = MB()
    # 玻璃：UV 把整個鐘面攤成 0～1，之後要換成鐘面貼圖也對得上
    mb.uvmode = lambda p: (p.x / (2 * R) + 0.5, p.y / (2 * R) + 0.5)
    n = 24
    for i in range(n):
        a0, a1 = tau * i / n, tau * (i + 1) / n
        mb.poly([(0, 0, 0), (R * cos(a0), R * sin(a0), 0), (R * cos(a1), R * sin(a1), 0)], "M_Glass", (0, 0, 1))
    mb.uvmode = None
    mb.ring(R - 0.18, R, 0.0, 0.10, D, n=24)
    mb.ring(1.50, 1.62, 0.0, 0.08, D, n=24)
    for k in range(12):
        a = tau * k / 12
        mb.flatbar((0.24 * cos(a), 0.24 * sin(a)), (1.52 * cos(a), 1.52 * sin(a)), 0.09, 0.04, D)
    mb.cyl((0, 0, 0), (0, 0, 0.18), 0.26, D, n=10, caps=(False, True))
    face = make_obj("ClockFace", mb, origin, yaw=SIDE_YAW)

    # 羅馬數字：先照「從外面看」排好，再左右鏡像（x 取負號）變成從機房裡看到的樣子
    nm = MB()
    h, sw, rc = 0.54, 0.085, 2.02
    adv = {"I": 0.17, "V": 0.40, "X": 0.40}

    def put(u, v):
        return (-u, v)
    for k in range(1, 13):
        a = radians(30 * k)                     # 從外面看：由 12 點順時針
        cx, cy = rc * sin(a), rc * cos(a)
        upx, upy = sin(a), cos(a)
        rtx, rty = cos(a), -sin(a)

        def P(gx, gy):
            return put(cx + gx * rtx + gy * upx, cy + gx * rty + gy * upy)
        s = ROMAN[k]
        Wd = sum(adv[ch] for ch in s)
        x = -Wd / 2
        for ch in s:
            xc = x + adv[ch] / 2
            if ch == "I":
                nm.flatbar(P(xc, -h / 2), P(xc, h / 2), sw, 0.05, D)
            elif ch == "V":
                nm.flatbar(P(xc - 0.15, h / 2), P(xc, -h / 2), sw, 0.05, D)
                nm.flatbar(P(xc + 0.15, h / 2), P(xc, -h / 2), sw, 0.05, D)
            else:
                nm.flatbar(P(xc - 0.15, h / 2), P(xc + 0.15, -h / 2), sw, 0.05, D)
                nm.flatbar(P(xc - 0.15, -h / 2), P(xc + 0.15, h / 2), sw, 0.05, D)
            x += adv[ch]
        for gy in (-h / 2, h / 2):              # 上下襯線
            nm.flatbar(P(-Wd / 2 + 0.01, gy), P(Wd / 2 - 0.01, gy), 0.055, 0.052, D)
    make_obj("ClockNumerals", nm, (0, 0, 0), parent=face)

    # 指針：原點在鐘面中心，初始指向 12 點；本地 +Z 是鐘面法線（朝室內）
    hh = MB()
    hh.prism([(-0.1, -0.4), (0.1, -0.4), (0.07, 0.95), (-0.07, 0.95)], 0.20, 0.25, D)
    hh.prism([(0, 0.8), (0.2, 1.05), (0, 1.5), (-0.2, 1.05)], 0.20, 0.25, D)
    hh.cyl((0, 0, 0.18), (0, 0, 0.27), 0.17, D, n=8, caps=(False, True))
    make_obj("HandHour", hh, origin, yaw=SIDE_YAW)
    hm = MB()
    hm.prism([(-0.07, -0.55), (0.07, -0.55), (0.045, 2.1), (-0.045, 2.1)], 0.29, 0.34, D)
    hm.prism([(-0.1, 2.0), (0.1, 2.0), (0, 2.38)], 0.29, 0.34, D)
    hm.cyl((0, 0, 0.27), (0, 0, 0.36), 0.12, D, n=8, caps=(False, True))
    make_obj("HandMinute", hm, origin, yaw=SIDE_YAW)


# ================================================================ 木箱
def build_crate():
    mb = MB()
    W, I = "M_Wood", "M_Iron"
    # 三格內緣：x ∈ [-3.24,-1.16]、[-1.04,1.04]、[1.16,3.24]，z ∈ [-0.95,0.95]，格底 y = 0.08
    mb.box((0, 0.04, 0), (6.8, 0.08, 2.22), W)
    for z in (-1.03, 1.03):
        mb.box((0, 0.355, z), (6.8, 0.55, 0.16), W)
    for x in (-3.32, 3.32):
        mb.box((x, 0.355, 0), (0.16, 0.55, 1.9), W)
    for x in (-1.1, 1.1):
        mb.box((x, 0.32, 0), (0.12, 0.48, 1.9), W)
    for sx in (-1, 1):
        for sz in (-1, 1):
            mb.box((sx * 3.17, 0.33, sz * 1.125), (0.5, 0.6, 0.03), I)       # 四角鐵片
            mb.box((sx * 3.415, 0.33, sz * 0.9), (0.03, 0.6, 0.48), I)
            for dy in (0.16, 0.5):
                mb.pyramid((sx * 3.17, dy, sz * 1.14), (0, 0, sz), 0.07, 0.07, I)
    for x in (-1.1, 1.1):                                                    # 隔板在前後板上的釘頭
        for sz in (-1, 1):
            for dy in (0.2, 0.46):
                mb.pyramid((x, dy, sz * 1.11), (0, 0, sz), 0.06, 0.06, I)
    make_obj("Crate", mb, (0, DESK_Y, 6.0))


# ================================================================ 鐘塔 8 段
def mesh_angle(n1, th1, n2, phi):
    """齒輪 1（n1 齒、角度 th1）在方向 phi 上和齒輪 2（n2 齒）咬合時，齒輪 2 的角度。"""
    return phi + pi - (pi - n1 * (phi - th1)) / n2


def bolts(mb, pts, z, mat="M_Steel"):
    for (x, y) in pts:
        mb.cyl((x, y, z), (x, y, z + 0.06), 0.07, mat, n=6, caps=(False, True))


def build_seg1():
    """主軸：面板上方橫過去的傳動軸。"""
    st = MB()
    for x in (-3.12, 0.0, 3.32):
        st.box((x, 0, -0.47), (0.5, 0.5, 0.06), "M_Iron")
        st.box((x, 0, -0.26), (0.16, 0.2, 0.4), "M_Iron")
        st.box((x, 0, 0), (0.2, 0.36, 0.36), "M_Iron")
    seg = make_obj("Seg1", st, (0, 3.38, 0.5))
    r = MB()
    r.cyl((-3.3, 0, 0), (3.5, 0, 0), 0.09, "M_Steel", n=6)
    for x in (-2.3, 2.3):
        r.box((x, 0, 0), (0.3, 0.4, 0.4), "M_Brass")                       # 方形聯軸器
    r.box((-1.4, 0.14, 0), (0.24, 0.5, 0.24), "M_Iron")                    # 偏心配重
    r.box((1.45, -0.14, 0), (0.24, 0.5, 0.24), "M_Iron")
    r.cyl((2.72, 0, 0), (3.0, 0, 0), 0.3, "M_Iron", n=8)                   # 皮帶輪
    rot = make_obj("Seg1Rotor", r, (0, 0, 0), parent=seg)
    animate(rot, "seg1_run", lambda t: {'rx': tau * t / 2.0}, 2.0)
    install_anim(seg, "seg1_install", (0, 0, 2.5))


def build_seg2():
    """擒縱輪：16 齒擒縱輪加上方的擒縱叉，一格一格跳。"""
    st = MB()
    st.box((0, 0.18, 0.05), (1.6, 2.1, 0.10), "M_Iron")
    bolts(st, [(-0.68, -0.75), (0.68, -0.75), (-0.68, 1.11), (0.68, 1.11)], 0.10)
    st.cyl((0, 0, 0.10), (0, 0, 0.44), 0.06, "M_Steel", n=6)
    st.cyl((0, 0.98, 0.10), (0, 0.98, 0.54), 0.06, "M_Steel", n=6)
    seg = make_obj("Seg2", st, (4.65, 2.2, 0))
    w = MB()
    teeth = 16
    pa = tau / teeth
    prof = []
    for i in range(teeth):
        th = i * pa
        prof += [(0.5, th - 0.35 * pa), (0.7, th + 0.10 * pa), (0.5, th + 0.20 * pa)]
    w.polar_prism(prof, 0.26, 0.36, "M_Brass", r_hole=0.36)
    for k in range(4):
        a = k * pi / 2
        w.bar((0.08 * cos(a), 0.08 * sin(a)), (0.38 * cos(a), 0.38 * sin(a)), 0.09, 0.27, 0.35, "M_Brass")
    w.cyl((0, 0, 0.24), (0, 0, 0.40), 0.12, "M_Brass", n=8)
    wheel = make_obj("Seg2Wheel", w, (0, 0, 0), parent=seg)
    a = MB()
    S = "M_Steel"
    for sx in (-1, 1):
        a.bar((0, 0), (sx * 0.62, -0.42), 0.11, 0.40, 0.48, S)
        a.bar((sx * 0.63, -0.40), (sx * 0.50, -0.53), 0.12, 0.40, 0.48, S)
    a.bar((0, 0), (0, 0.24), 0.09, 0.40, 0.48, S)
    a.cyl((0, 0, 0.38), (0, 0, 0.52), 0.11, S, n=6)
    anchor = make_obj("Seg2Anchor", a, (0, 0.98, 0), parent=seg)

    step = radians(22.5)

    def wheel_fn(t):
        k = min(4, int(t / 0.5 + 1e-6))
        u = (t - k * 0.5) / 0.5
        if u < 0.25:
            prog = smooth(u / 0.25)
        elif u < 0.45:
            prog = 1.0 - 0.10 * sin(pi * (u - 0.25) / 0.20)      # 被擋住時的小回彈
        else:
            prog = 1.0
        if k >= 4:
            prog = 0.0
        return {'rz': -(k + prog) * step}

    def anchor_fn(t):
        k = min(4, int(t / 0.5 + 1e-6))
        u = (t - k * 0.5) / 0.5
        new = 1.0 if k % 2 == 0 else -1.0
        s = smooth(u / 0.25)
        return {'rz': radians(6) * (-new * (1 - s) + new * s)}
    animate(wheel, "seg2_run", wheel_fn, 2.0)       # 一圈循環轉 4 齒（90°），輪子四重對稱所以接得起來
    animate(anchor, "seg2_run", anchor_fn, 2.0)
    install_anim(seg, "seg2_install", (0, 0, 2.5))


def build_seg3():
    """擺錘：掛在右牆鐘面前面，很長，擺錘頭在鐘面左下方晃。"""
    pivot = side_to_world(1.9, 9.0, 2.1)
    st = MB()
    st.box((0, 0.2, -1.0), (0.3, 0.3, 2.3), "M_Iron")
    st.box((0, 0.0, 0), (0.4, 0.3, 0.3), "M_Iron")
    seg = make_obj("Seg3", st, pivot, yaw=SIDE_YAW)
    s = MB()
    s.box((0, -5.35, 0), (0.12, 10.7, 0.08), "M_Steel")
    s.cyl((0, -10, -0.09), (0, -10, 0.09), 0.6, "M_Brass", n=12)
    s.cyl((0, -10, -0.14), (0, -10, 0.14), 0.24, "M_Brass", n=8)
    s.box((0, -10.72, 0), (0.24, 0.14, 0.16), "M_Brass")
    swing = make_obj("Seg3Swing", s, (0, 0, 0), parent=seg)
    animate(swing, "seg3_run", lambda t: {'rz': radians(4.0) * sin(tau * t / 3.0)}, 3.0)
    install_anim(seg, "seg3_install", (0, 4.0, 0))


def build_seg4():
    """齒輪組：三片咬合的齒輪，面板右邊。"""
    st = MB()
    st.box((0.1, -0.2, 0.05), (1.9, 2.3, 0.10), "M_Iron")
    bolts(st, [(-0.72, -1.22), (0.92, 0.82), (-0.72, 0.82), (0.25, -1.22)], 0.10)
    A = (-0.3, -0.3)
    phiB, phiC = radians(55), radians(-40)
    NA, NB, NC = 20, 10, 14
    rA, rB, rC = NA / 24, NB / 24, NC / 24                 # 節圓半徑，模數和零件齒輪相同
    Bc = (A[0] + (rA + rB) * cos(phiB), A[1] + (rA + rB) * sin(phiB))
    Cc = (A[0] + (rA + rC) * cos(phiC), A[1] + (rA + rC) * sin(phiC))
    for c in (A, Bc, Cc):
        st.cyl((c[0], c[1], 0.10), (c[0], c[1], 0.42), 0.07, "M_Steel", n=6)
    seg = make_obj("Seg4", st, (4.5, -0.65, 0))
    z0, z1 = 0.20, 0.32
    ga = MB()
    ga.gear(NA, rA - 0.06, rA + 0.06, z0, z1, "M_Brass", r_hole=0.55)
    for k in range(5):
        a = tau * k / 5 + radians(18)
        ga.bar((0.12 * cos(a), 0.12 * sin(a)), (0.58 * cos(a), 0.58 * sin(a)), 0.13, z0 + 0.01, z1 - 0.01, "M_Brass")
    ga.cyl((0, 0, z0 - 0.02), (0, 0, z1 + 0.04), 0.18, "M_Brass", n=10)
    gA = make_obj("Seg4GearA", ga, (A[0], A[1], 0), parent=seg)
    gb = MB()
    gb.gear(NB, rB - 0.06, rB + 0.06, z0, z1, "M_Steel", phase=mesh_angle(NA, 0.0, NB, phiB))
    gb.cyl((0, 0, z1), (0, 0, z1 + 0.05), 0.14, "M_Iron", n=5, caps=(False, True))
    gB = make_obj("Seg4GearB", gb, (Bc[0], Bc[1], 0), parent=seg)
    gc = MB()
    gc.gear(NC, rC - 0.06, rC + 0.06, z0, z1, "M_Brass", phase=mesh_angle(NA, 0.0, NC, phiC))
    gc.cyl((0, 0, z1), (0, 0, z1 + 0.05), 0.16, "M_Iron", n=7, caps=(False, True))
    gC = make_obj("Seg4GearC", gc, (Cc[0], Cc[1], 0), parent=seg)
    wA = radians(144) / 2.0                                # A 每 2 秒轉 8 齒（144°），三片都剛好回到看起來一樣的位置
    animate(gA, "seg4_run", lambda t: {'rz': -wA * t}, 2.0)
    animate(gB, "seg4_run", lambda t: {'rz': wA * t * NA / NB}, 2.0)
    animate(gC, "seg4_run", lambda t: {'rz': wA * t * NA / NC}, 2.0)
    install_anim(seg, "seg4_install", (0, 0, 2.5))


def build_seg5():
    """指針傳動桿：從正面牆上的軸承座一路接到鐘面中心前面的齒輪箱。"""
    p0 = Vector((4.1, CLOCK_Y, 0.7))
    c = Vector(side_to_world(CLOCK_T, CLOCK_Y, CLOCK_ZL))
    p1 = Vector(side_to_world(CLOCK_T, CLOCK_Y, 0.8))
    d = p1 - p0
    L = d.length
    yaw = atan2(-d.z, d.x)
    st = MB()
    st.box((0, 0, 0), (0.26, 0.42, 0.42), "M_Iron")
    st.box((0, 0, -0.38), (0.2, 0.2, 0.64), "M_Iron")
    st.box((0, 0, -0.67), (0.5, 0.5, 0.06), "M_Iron")
    st.push(T(d.x, d.y, d.z) @ RY(SIDE_YAW))
    st.box((0, 0, 0), (0.5, 0.5, 0.5), "M_Iron")                           # 齒輪箱
    st.cyl((0, 0, -0.25), (0, 0, (CLOCK_ZL + 0.18) - 0.8), 0.14, "M_Iron", n=6, caps=(False, False))   # 接到鐘面軸心的套管
    st.pop()
    seg = make_obj("Seg5", st, tuple(p0))
    r = MB()
    r.cyl((0.13, 0, 0), (L - 0.25, 0, 0), 0.085, "M_Steel", n=6)
    for x in (0.55, L * 0.5, L - 0.7):
        r.box((x, 0, 0), (0.26, 0.3, 0.3), "M_Brass")
        r.box((x, 0.2, 0), (0.12, 0.14, 0.12), "M_Steel")                  # 聯軸器上的螺栓，看得出在轉
    rod = make_obj("Seg5Rod", r, (0, 0, 0), yaw=yaw, parent=seg)
    b = MB()
    b.gear(10, 0.2, 0.3, 0.27, 0.37, "M_Brass")
    b.cyl((0, 0, 0.25), (0, 0, 0.43), 0.1, "M_Steel", n=6)
    bev = make_obj("Seg5Bevel", b, tuple(d), yaw=SIDE_YAW, parent=seg)
    animate(rod, "seg5_run", lambda t: {'rx': tau * t / 2.0}, 2.0)
    animate(bev, "seg5_run", lambda t: {'rz': tau * t / 2.0}, 2.0)
    install_anim(seg, "seg5_install", (0, 0, 2.5))


BELL_X, BELL_Z = -5.0, 1.3


def build_seg6():
    """鐘槌：鍋爐上方，大鐘左邊，抬起再敲下。"""
    st = MB()
    st.box((0, 0, -0.6), (0.18, 0.18, 1.5), "M_Iron")
    st.box((0, 0, -1.27), (0.5, 0.5, 0.06), "M_Iron")
    seg = make_obj("Seg6", st, (-6.28, 3.3, BELL_Z))
    a = MB()
    a.bar((0, 0), (0.35, -1.0), 0.1, -0.05, 0.05, "M_Iron")
    a.bar((0, 0), (-0.1, 0.3), 0.1, -0.05, 0.05, "M_Iron")
    a.box((0.35, -1.0, 0), (0.36, 0.28, 0.28), "M_Steel")                  # 槌頭
    a.cyl((0, 0, -0.12), (0, 0, 0.12), 0.1, "M_Steel", n=6)
    arm = make_obj("Seg6Arm", a, (0, 0, 0.1), parent=seg)

    def fn(t):
        if t < 1.2:
            ang = -26 * smooth(t / 1.2)
        elif t < 1.35:
            ang = -26
        elif t < 1.47:
            u = (t - 1.35) / 0.12
            ang = -26 * (1 - u * u)
        elif t < 1.65:
            ang = -5 * sin(pi * (t - 1.47) / 0.18)
        else:
            ang = 0
        return {'rz': radians(ang)}
    animate(arm, "seg6_run", fn, 2.0)
    install_anim(seg, "seg6_install", (0, 1.5, 0))


def build_seg7():
    """大鐘：鍋爐上方的暗處，輕微晃動。"""
    st = MB()
    st.box((0, 0.12, -0.55), (0.2, 0.18, 1.6), "M_Iron")
    st.box((0, 0.12, -1.27), (0.6, 0.5, 0.06), "M_Iron")
    seg = make_obj("Seg7", st, (BELL_X, 3.5, BELL_Z))
    b = MB()
    Br = "M_Brass"
    b.box((0, -0.1, 0), (0.5, 0.16, 0.2), "M_Iron")                        # 鐘軛
    b.lathe([(0.13, -0.05), (0.13, -0.2), (0.3, -0.2), (0.4, -0.32), (0.45, -0.7), (0.56, -1.0),
             (0.76, -1.25), (0.8, -1.3), (0.62, -1.3), (0.5, -1.1), (0, -1.1)],
            [Br, Br, Br, Br, Br, Br, Br, Br, "M_Dark", "M_Dark"], n=10)
    bell = make_obj("Seg7Bell", b, (0, 0, 0), parent=seg)
    c = MB()
    c.cyl((0, 0, 0), (0, -1.08, 0), 0.04, "M_Iron", n=4, caps=(False, False))
    c.lathe([(0, -1.02), (0.11, -1.1), (0.11, -1.2), (0, -1.28)], "M_Iron", n=6)
    clap = make_obj("Seg7Clapper", c, (0, -0.2, 0), parent=bell)
    animate(bell, "seg7_run", lambda t: {'rz': radians(2.5) * sin(tau * t / 2.0)}, 2.0)
    animate(clap, "seg7_run", lambda t: {'rz': radians(7.0) * sin(tau * t / 2.0 - 1.1)}, 2.0)
    install_anim(seg, "seg7_install", (0, 1.5, 0))


def build_seg8():
    """蒸汽汽笛：立在桌面後緣（面板右下方），閥門拉桿開合。"""
    st = MB()
    Br, I = "M_Brass", "M_Iron"
    K = 1.1                                                                 # 整體放大一點，低解析度下才看得到
    st.push(Matrix.Scale(K, 4))
    st.cyl((0, 0, 0), (0, 0.08, 0), 0.25, I, n=8)
    st.cyl((0, 0.08, 0), (0, 0.46, 0), 0.13, I, n=6, caps=(False, False))
    st.box((0, 0.6, 0), (0.38, 0.3, 0.38), I)                              # 閥體
    st.cyl((0, 0.75, 0), (0, 0.88, 0), 0.08, Br, n=6, caps=(False, False))
    st.lathe([(0.1, 0.86), (0.26, 0.9), (0.26, 1.0), (0, 1.0)], Br, n=8)   # 下杯
    st.cyl((0, 1.0, 0), (0, 1.1, 0), 0.06, Br, n=6, caps=(False, False))
    st.lathe([(0.25, 1.1), (0.25, 1.42), (0.16, 1.52), (0.05, 1.54), (0.05, 1.6), (0, 1.6)], Br, n=8)   # 笛身
    st.pop()
    seg = make_obj("Seg8", st, (4.1, DESK_Y, 0.8))
    lv = MB()
    a0 = radians(15)
    lv.push(Matrix.Scale(K, 4) @ RZ(a0))
    lv.box((0.4, 0, 0), (0.86, 0.08, 0.08), "M_Steel")
    lv.box((0.85, 0, 0), (0.2, 0.2, 0.2), Br)                              # 拉桿末端配重
    lv.pop()
    lv.cyl((0, 0, -0.06), (0, 0, 0.08), 0.09, "M_Steel", n=6)
    lever = make_obj("Seg8Lever", lv, (0.12 * K, 0.62 * K, 0.22 * K), parent=seg)

    def fn(t):
        if t < 0.15:
            ang = -32 * smooth(t / 0.15)
        elif t < 0.9:
            ang = -32
        elif t < 1.15:
            ang = -32 * (1 - smooth((t - 0.9) / 0.25))
        else:
            ang = 0
        return {'rz': radians(ang)}
    animate(lever, "seg8_run", fn, 2.0)
    install_anim(seg, "seg8_install", (0, 1.5, 0))


# ================================================================ 統計與匯出
def b2g(v):
    return (v.x, v.z, -v.y)


def collect_info():
    info = {}
    total = 0
    for name, ob in OBJS.items():
        tris = sum(len(p.vertices) - 2 for p in ob.data.polygons)
        total += tris
        mw = ob.matrix_world
        pts = [b2g(mw @ v.co) for v in ob.data.vertices]
        mn = [round(min(p[i] for p in pts), 3) for i in range(3)]
        mx = [round(max(p[i] for p in pts), 3) for i in range(3)]
        info[name] = {
            "parent": ob.parent.name if ob.parent else None,
            "origin": [round(x, 3) for x in b2g(mw.translation)],
            "aabb_min": mn, "aabb_max": mx, "tris": tris,
            "materials": [m.name for m in ob.data.materials],
        }
    info["_total_tris"] = total
    return info


def export_glb():
    os.makedirs(os.path.dirname(OUT_GLB), exist_ok=True)
    bpy.ops.object.select_all(action='DESELECT')
    bpy.ops.export_scene.gltf(
        filepath=OUT_GLB, export_format='GLB', export_yup=True, export_apply=False,
        export_texcoords=True, export_normals=True, export_materials='EXPORT',
        export_cameras=False, export_lights=False, export_extras=False,
        export_animations=True, export_animation_mode='NLA_TRACKS',
        export_force_sampling=True, export_frame_range=False, export_anim_slide_to_zero=True,
        export_optimize_animation_size=True,
        export_optimize_animation_keep_anim_object=False,
        use_selection=False,
    )


# ================================================================ 預覽
def g2b(p):
    return Vector((p[0], -p[2], p[1]))


def make_camera(name, pos, look, vfov):
    cd = bpy.data.cameras.new(name)
    cd.sensor_fit = 'VERTICAL'
    cd.sensor_height = 24.0
    cd.lens = 12.0 / math.tan(radians(vfov) / 2)
    cd.clip_start, cd.clip_end = 0.05, 200
    cam = bpy.data.objects.new(name, cd)
    bpy.context.scene.collection.objects.link(cam)
    cam.location = g2b(pos)
    fwd = (g2b(look) - g2b(pos)).normalized()
    cam.rotation_euler = fwd.to_track_quat('-Z', 'Y').to_euler()
    return cam


def post_image(path_in, path_out, letterbox=0.0, small=None):
    import numpy as np
    img = bpy.data.images.load(path_in, check_existing=False)
    w, h = img.size
    if small:
        img.scale(small[0], small[1])
        sw, sh = small
        a = np.array(img.pixels[:], dtype=np.float32).reshape(sh, sw, 4)
        yi = (np.arange(h) * sh // h)
        xi = (np.arange(w) * sw // w)
        a = a[yi][:, xi]                       # 最近點放大
    else:
        a = np.array(img.pixels[:], dtype=np.float32).reshape(h, w, 4)
    if letterbox > 0:
        bar = int(round(h * letterbox))
        a[:bar, :, :3] = 0
        a[h - bar:, :, :3] = 0
    out = bpy.data.images.new("out", w, h, alpha=False)
    out.pixels = a.reshape(-1).tolist()
    out.filepath_raw = path_out
    out.file_format = 'PNG'
    out.save()
    bpy.data.images.remove(img)
    bpy.data.images.remove(out)


def count_magenta(path):
    import numpy as np
    img = bpy.data.images.load(path, check_existing=False)
    a = np.array(img.pixels[:], dtype=np.float32).reshape(-1, 4)
    n = int(((a[:, 0] > 0.8) & (a[:, 1] < 0.2) & (a[:, 2] > 0.8)).sum())
    bpy.data.images.remove(img)
    return n


def set_run_pose(t):
    """把所有 *_run 動畫擺到時間 t（只給預覽用；t=None 回到靜止姿勢）。"""
    scn = bpy.context.scene
    for ob in OBJS.values():
        ad = ob.animation_data
        if not ad:
            continue
        for tr in ad.nla_tracks:
            tr.mute = (t is None) or (not tr.name.endswith("_run"))
    scn.frame_set(0 if t is None else int(round(t * FPS)))
    if t is None:                       # 關掉動畫後屬性會停在最後算到的值，要自己放回靜止姿勢
        for name, (loc, rot) in REST.items():
            OBJS[name].location = loc
            OBJS[name].rotation_euler = rot
    bpy.context.view_layer.update()


def render_previews():
    scn = bpy.context.scene
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    scn.render.engine = 'CYCLES'
    scn.cycles.device = 'CPU'
    scn.cycles.samples = 64
    try:
        scn.cycles.use_denoising = True
    except Exception:
        pass
    scn.render.resolution_x, scn.render.resolution_y = 1280, 720
    scn.render.resolution_percentage = 100
    scn.render.image_settings.file_format = 'PNG'
    try:
        scn.view_settings.view_transform = 'Standard'
    except Exception:
        pass
    world = bpy.data.worlds.new("PreviewWorld")
    try:
        world.use_nodes = True
    except Exception:
        pass
    bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs[0].default_value = (0.010, 0.013, 0.022, 1.0)
    bg.inputs[1].default_value = 1.0
    scn.world = world
    # 預覽專用的發光強度（匯出檔裡的不變）
    set_emission("M_Emit_Fire", (1.0, 0.25, 0.03), 2.5)
    set_emission("M_Emit_Lamp", (1.0, 0.85, 0.6), 8.0)
    set_emission("M_Glass", (0.30, 0.40, 0.55), 0.22)        # 假裝窗外有月光，只在預覽

    # 單一頂燈：放在燈泡中心，燈泡本身不投影
    ld = bpy.data.lights.new("PreviewLamp", 'POINT')
    ld.energy = 1100
    ld.color = (1.0, 0.80, 0.52)
    ld.shadow_soft_size = 0.25
    lamp = bpy.data.objects.new("PreviewLamp", ld)
    scn.collection.objects.link(lamp)
    lamp.location = g2b((0, 4.6 - 1.25 - LAMP_DROP, 1.6))
    OBJS["LampBulb"].visible_shadow = False

    cam = make_camera("GameCam", CAM_POS, CAM_LOOK, CAM_VFOV)
    scn.camera = cam
    raw = os.path.join(PREVIEW_DIR, "game_view_nobars.png")
    scn.render.filepath = raw
    bpy.ops.render.render(write_still=True)
    post_image(raw, os.path.join(PREVIEW_DIR, "game_view.png"), letterbox=0.08)
    post_image(raw, os.path.join(PREVIEW_DIR, "game_view_small.png"), letterbox=0.08, small=(480, 270))

    # 只有場景本體（8 段全部隱藏），確認沒裝機構時的樣子
    segs = [o for n, o in OBJS.items() if n.startswith("Seg")]
    for o in segs:
        o.hide_render = True
    scn.render.filepath = os.path.join(PREVIEW_DIR, "game_view_no_segs_nobars.png")
    bpy.ops.render.render(write_still=True)
    post_image(scn.render.filepath, os.path.join(PREVIEW_DIR, "game_view_no_segs.png"), letterbox=0.08)
    for o in segs:
        o.hide_render = False

    # 背面檢查：背面朝鏡頭的面會是洋紅色（引擎裡會被剔除變成破洞）
    chk = bpy.data.materials.new("BackfaceCheck")
    try:
        chk.use_nodes = True
    except Exception:
        pass
    nt = chk.node_tree
    for nd in list(nt.nodes):
        nt.nodes.remove(nd)
    outn = nt.nodes.new("ShaderNodeOutputMaterial")
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    mix = nt.nodes.new("ShaderNodeMixShader")
    e1 = nt.nodes.new("ShaderNodeEmission")
    e2 = nt.nodes.new("ShaderNodeEmission")
    e2.inputs[0].default_value = (1, 0, 1, 1)
    lw = nt.nodes.new("ShaderNodeLayerWeight")           # 正面：依面向鏡頭的程度給灰階
    lw.inputs[0].default_value = 0.5
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.inputs[3].default_value = 0.75
    mr.inputs[4].default_value = 0.15
    nt.links.new(lw.outputs["Facing"], mr.inputs[0])
    nt.links.new(mr.outputs[0], e1.inputs[0])
    nt.links.new(geo.outputs["Backfacing"], mix.inputs[0])
    nt.links.new(e1.outputs[0], mix.inputs[1])
    nt.links.new(e2.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], outn.inputs[0])
    bpy.context.view_layer.material_override = chk
    scn.cycles.samples = 4
    try:
        scn.cycles.use_denoising = False          # 降噪會把顏色抹開，數洋紅像素會不準
    except Exception:
        pass
    check_cams = {
        "backface_check.png": cam,
        "backface_check_crate.png": make_camera("ChkCrate", (0.0, 0.3, 11.6), (0.0, -3.75, 6.0), CAM_VFOV),
        "backface_check_high.png": make_camera("ChkHigh", (2.0, 9.0, 13.0), (3.0, 2.0, 0.0), 55.0),
        "backface_check_low_left.png": make_camera("ChkLow", (-7.0, -1.5, 9.0), (2.0, 0.5, 0.5), 60.0),
    }
    for fn, c in check_cams.items():
        scn.camera = c
        scn.render.filepath = os.path.join(PREVIEW_DIR, fn)
        bpy.ops.render.render(write_still=True)
        print("BACKFACE_PIXELS", fn, count_magenta(scn.render.filepath))
    bpy.context.view_layer.material_override = None
    scn.cycles.samples = 64
    try:
        scn.cycles.use_denoising = True
    except Exception:
        pass
    scn.camera = cam

    # 木箱近照：多加一盞補光（只有這張）
    fd = bpy.data.lights.new("CrateFill", 'POINT')
    fd.energy = 500
    fd.color = (1.0, 0.85, 0.65)
    fd.shadow_soft_size = 0.3
    fill = bpy.data.objects.new("CrateFill", fd)
    scn.collection.objects.link(fill)
    fill.location = g2b((-1.5, 0.5, 8.5))
    cam2 = make_camera("CrateCam", (0.0, 0.3, 11.6), (0.0, -3.75, 6.0), CAM_VFOV)
    scn.camera = cam2
    scn.render.filepath = os.path.join(PREVIEW_DIR, "crate.png")
    bpy.ops.render.render(write_still=True)

    # 細部檢查圖（有補光，不是遊戲畫面）：機構的靜止姿勢和動畫中途的姿勢
    scn.render.resolution_x, scn.render.resolution_y = 960, 540
    scn.cycles.samples = 32
    details = [
        ("detail_right_t0.00.png", (5.7, 0.2, 11.0), (5.7, -0.1, 0.5), 40.0, 0.0),
        ("detail_right_t0.75.png", (5.7, 0.2, 11.0), (5.7, -0.1, 0.5), 40.0, 0.75),
        ("detail_bell_t0.00.png", (-5.6, 2.9, 6.5), (-5.6, 2.8, 1.0), 40.0, 0.0),
        ("detail_bell_t1.25.png", (-5.6, 2.9, 6.5), (-5.6, 2.8, 1.0), 40.0, 1.25),
        ("detail_panel_left.png", (-2.2, 0.6, 6.0), (-2.4, 0.3, 0.0), 40.0, 0.0),
        ("detail_top_shaft_t0.25.png", (0.0, 3.0, 7.5), (0.0, 3.2, 0.5), 50.0, 0.25),
        ("detail_clock_front.png", side_to_world(CLOCK_T, CLOCK_Y, 9.0), side_to_world(CLOCK_T, CLOCK_Y, 0.0), 40.0, 0.0),
    ]
    for (fn, pos, look, fov, t) in details:
        c = make_camera("D_" + fn, pos, look, fov)
        scn.camera = c
        fill.location = g2b((pos[0] - 1.0, pos[1] + 1.0, pos[2]))
        fd.energy = 700
        set_run_pose(t if t > 0 else None)
        scn.render.filepath = os.path.join(PREVIEW_DIR, fn)
        bpy.ops.render.render(write_still=True)
    set_run_pose(None)
    scn.render.resolution_x, scn.render.resolution_y = 1280, 720
    scn.cycles.samples = 64
    scn.camera = cam


# ================================================================ 主流程
def main():
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    scn = bpy.context.scene
    scn.render.fps = FPS
    scn.frame_start = 0
    scn.frame_end = 72
    scn.frame_set(0)
    make_materials()
    build_wall()
    build_panel()
    build_boiler()
    build_boiler_out()
    build_desk()
    build_desk_props()
    build_lamp()
    build_sidewall()
    build_clock()
    build_crate()
    build_seg1()
    build_seg2()
    build_seg3()
    build_seg4()
    build_seg5()
    build_seg6()
    build_seg7()
    build_seg8()
    bpy.context.view_layer.update()

    info = collect_info()
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    with open(os.path.join(PREVIEW_DIR, "room_nodes.json"), "w", encoding="utf-8") as fh:
        json.dump(info, fh, ensure_ascii=False, indent=1)
    print("==== 節點統計 ====")
    for k, v in info.items():
        if k.startswith("_"):
            continue
        print(f"{k:14s} parent={str(v['parent']):10s} origin={v['origin']} min={v['aabb_min']} max={v['aabb_max']} tris={v['tris']}")
    print("TOTAL_TRIS", info["_total_tris"])

    export_glb()
    print("EXPORTED", OUT_GLB, os.path.getsize(OUT_GLB), "bytes")
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(PREVIEW_DIR, "room.blend"), check_existing=False)
    if DO_RENDER:
        render_previews()
        print("PREVIEWS_DONE", PREVIEW_DIR)


main()
