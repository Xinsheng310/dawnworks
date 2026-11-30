"""零件建模共用函式（Blender 5.1，無視窗執行）。

座標約定（看 docs/asset_contract.md）：
  Blender 裡零件立在 XZ 平面，正面朝 -Y，背面貼著 y=0，厚度往 -Y 長。
  這裡的函式一律用「正面座標」描述：x 往右、z 往上、d 是離牆面的深度（d 越大越靠近玩家）。
  P(x, z, d) 會換成 Blender 的 (x, -d, z)；匯出 glTF（+Y Up）後就是 Godot 的 (x, z, d)。
"""
import math
import os

import bpy
import bmesh
from mathutils import Matrix, Vector

FPS = 60

# 材質名稱與預覽顏色（程式載入後會依名稱換成貼圖材質，這裡只有平塗色）
MATERIALS = {
    "M_Brass": ((0.62, 0.43, 0.13), 0.35, 0.55),
    "M_Iron": ((0.15, 0.12, 0.105), 0.2, 0.8),
    "M_Steel": ((0.42, 0.43, 0.45), 0.35, 0.5),
    "M_Rust": ((0.50, 0.22, 0.08), 0.0, 0.9),
    "M_Wood": ((0.22, 0.13, 0.07), 0.0, 0.85),
    "M_Dark": ((0.02, 0.02, 0.02), 0.0, 1.0),
}


def P(x, z, d=0.0):
    return Vector((x, -d, z))


def off(x=0.0, z=0.0, d=0.0):
    """動畫用的位移（正面座標）。"""
    return (x, -d, z)


def rz(theta):
    """繞 Godot 的 +Z（朝向玩家）轉 theta 弧度：從正面看是逆時針。"""
    return (0.0, -theta, 0.0)


def rx(theta):
    return (theta, 0.0, 0.0)


# ---------- 2D 輪廓小工具（正面座標 x, z） ----------
def circle(r, n, cx=0.0, cz=0.0, phase_deg=0.0):
    ph = math.radians(phase_deg)
    return [(cx + r * math.cos(ph + 2 * math.pi * i / n), cz + r * math.sin(ph + 2 * math.pi * i / n)) for i in range(n)]


def rect(x0, x1, z0, z1):
    return [(x0, z0), (x1, z0), (x1, z1), (x0, z1)]


def arc(r, a0_deg, a1_deg, n, cx=0.0, cz=0.0):
    return [
        (cx + r * math.cos(math.radians(a0_deg + (a1_deg - a0_deg) * i / n)),
         cz + r * math.sin(math.radians(a0_deg + (a1_deg - a0_deg) * i / n)))
        for i in range(n + 1)
    ]


def rot_pts(pts, deg, cx=0.0, cz=0.0):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return [(cx + (x - cx) * c - (z - cz) * s, cz + (x - cx) * s + (z - cz) * c) for x, z in pts]


def mirror_x(pts):
    return [(-x, z) for x, z in reversed(pts)]


def _signed_area(pts):
    a = 0.0
    n = len(pts)
    for i in range(n):
        x1, z1 = pts[i]
        x2, z2 = pts[(i + 1) % n]
        a += x1 * z2 - x2 * z1
    return a * 0.5


# ---------- 封閉外殼：檢查面的方向一致、法線朝外 ----------
class Shell:
    def __init__(self):
        self.faces = []  # (點列表, 標籤)

    def add(self, pts, tag="side"):
        self.faces.append(([Vector(p) for p in pts], tag))

    def _check_closed(self):
        edges = {}
        def key(v):
            return (round(v.x, 5), round(v.y, 5), round(v.z, 5))
        for pts, _ in self.faces:
            n = len(pts)
            for i in range(n):
                a, b = key(pts[i]), key(pts[(i + 1) % n])
                if a == b:
                    continue
                edges[(a, b)] = edges.get((a, b), 0) + 1
        for (a, b), c in edges.items():
            if c != 1 or edges.get((b, a), 0) != 1:
                raise RuntimeError("外殼沒有封閉或面的方向不一致：%s -> %s" % (a, b))

    def _volume(self):
        v = 0.0
        for pts, _ in self.faces:
            for i in range(1, len(pts) - 1):
                v += pts[0].dot(pts[i].cross(pts[i + 1]))
        return v / 6.0

    def finish(self):
        self._check_closed()
        if self._volume() < 0:
            self.faces = [(list(reversed(pts)), tag) for pts, tag in self.faces]
        return self.faces


def _sorted_loop(pts, cx, cz):
    """把輪廓轉成逆時針，並從角度最小的點開始；回傳 (點, 遞增的角度)。"""
    if _signed_area(pts) < 0:
        pts = list(reversed(pts))
    ang = [math.atan2(z - cz, x - cx) % (2 * math.pi) for x, z in pts]
    k = min(range(len(pts)), key=lambda i: ang[i])
    pts = pts[k:] + pts[:k]
    ang = ang[k:] + ang[:k]
    for i in range(1, len(ang)):
        if ang[i] < ang[i - 1] - 1e-9:
            raise RuntimeError("輪廓不是以中心為準的星形，無法做環狀面")
    return pts, ang


class MeshBuilder:
    """收集一個物件的所有面。每個基本形狀都先組成封閉外殼檢查過方向，再依 skip 丟掉看不到的面。"""

    def __init__(self):
        self.faces = []  # (點列表, 材質名稱)

    def _commit(self, shell, mat, skip=(), xform=None):
        for pts, tag in shell.finish():
            if tag in skip:
                continue
            if xform is not None:
                pts = [xform @ p for p in pts]
            self.faces.append((pts, mat))

    # 2D 輪廓往深度方向拉出（d0 靠牆、d1 靠玩家）
    def prism(self, pts, d0, d1, mat, skip=(), xform=None):
        if _signed_area(pts) < 0:
            pts = list(reversed(pts))
        sh = Shell()
        f = [P(x, z, d1) for x, z in pts]
        b = [P(x, z, d0) for x, z in pts]
        n = len(pts)
        sh.add(f, "front")
        sh.add(list(reversed(b)), "back")
        for i in range(n):
            j = (i + 1) % n
            sh.add([f[i], b[i], b[j], f[j]], "side")
        self._commit(sh, mat, skip, xform)

    def box(self, x0, x1, z0, z1, d0, d1, mat, skip=(), xform=None):
        self.prism(rect(x0, x1, z0, z1), d0, d1, mat, skip, xform)

    # 有洞的輪廓（外圈、內圈都要是繞著中心的星形）
    def ring_prism(self, outer, inner, d0, d1, mat, skip=(), center=(0.0, 0.0), xform=None):
        cx, cz = center
        o, ao = _sorted_loop(list(outer), cx, cz)
        inn, ai = _sorted_loop(list(inner), cx, cz)
        n, m = len(o), len(inn)
        tris = []
        i = j = 0
        while i < n or j < m:
            nxt_o = ao[i + 1] if i + 1 < n else ao[0] + 2 * math.pi
            nxt_i = ai[j + 1] if j + 1 < m else ai[0] + 2 * math.pi
            if j >= m or (i < n and nxt_o <= nxt_i):
                tris.append((("o", i), ("o", (i + 1) % n), ("i", j % m)))
                i += 1
            else:
                tris.append((("o", i % n), ("i", (j + 1) % m), ("i", j)))
                j += 1
        sh = Shell()
        def pt(ref, d):
            which, k = ref
            x, z = o[k] if which == "o" else inn[k]
            return P(x, z, d)
        for t in tris:
            sh.add([pt(r, d1) for r in t], "front")
            sh.add([pt(r, d0) for r in reversed(t)], "back")
        for k in range(n):
            k2 = (k + 1) % n
            sh.add([pt(("o", k), d1), pt(("o", k), d0), pt(("o", k2), d0), pt(("o", k2), d1)], "outer")
        for k in range(m):
            k2 = (k + 1) % m
            sh.add([pt(("i", k2), d1), pt(("i", k2), d0), pt(("i", k), d0), pt(("i", k), d1)], "inner")
        self._commit(sh, mat, skip, xform)

    # 旋轉體：profile 是 [(半徑, 沿軸距離)]，從 origin 沿 axis 方向長
    # section 可以換掉斷面的形狀：n 個 (u, v) 單位座標（逆時針），預設是正 n 邊形
    def lathe(self, profile, n, origin, axis, mat, phase_deg=0.0, skip=(), xform=None, section=None):
        a = Vector(axis).normalized()
        if abs(a.z) > 0.9:
            u = Vector((1, 0, 0))
        elif abs(a.y) > 0.9:
            u = Vector((1, 0, 0))
        else:
            u = Vector((0, 0, 1))
        u = (u - a * u.dot(a)).normalized()
        v = a.cross(u)
        o = Vector(origin)
        prof = list(profile)
        cap_start = prof[0][0] > 1e-9
        cap_end = prof[-1][0] > 1e-9
        ph = math.radians(phase_deg)

        if section is None:
            section = [(math.cos(ph + 2 * math.pi * k / n), math.sin(ph + 2 * math.pi * k / n)) for k in range(n)]
        n = len(section)

        def ring(r, t):
            return [o + a * t + (u * su + v * sv) * r for su, sv in section]

        sh = Shell()
        if cap_start:
            sh.add(list(reversed(ring(*prof[0]))), "start")
        for s in range(len(prof) - 1):
            (r0, t0), (r1, t1) = prof[s], prof[s + 1]
            A, B = ring(r0, t0), ring(r1, t1)
            for k in range(n):
                k2 = (k + 1) % n
                if r0 <= 1e-9:
                    sh.add([o + a * t0, B[k2], B[k]], "side")
                elif r1 <= 1e-9:
                    sh.add([A[k], A[k2], o + a * t1], "side")
                else:
                    sh.add([A[k], A[k2], B[k2], B[k]], "side")
        if cap_end:
            sh.add(ring(*prof[-1]), "end")
        self._commit(sh, mat, skip, xform)

    def tube(self, p0, p1, r, n, mat, phase_deg=0.0, skip=(), xform=None):
        p0, p1 = Vector(p0), Vector(p1)
        self.lathe([(r, 0.0), (r, (p1 - p0).length)], n, p0, p1 - p0, mat, phase_deg, skip, xform)

    # 直立的螺旋彈簧（線的斷面是菱形）
    def helix(self, cx, depth_c, z0, z1, rx_, rd, turns, seg_per_turn, wire, mat):
        steps = int(round(turns * seg_per_turn))
        rings = []
        for s in range(steps + 1):
            t = 2 * math.pi * s / seg_per_turn
            c = P(cx + rx_ * math.cos(t), z0 + (z1 - z0) * s / steps, depth_c + rd * math.sin(t))
            rad = P(math.cos(t), 0.0, math.sin(t)).normalized()
            up = Vector((0, 0, 1))
            rings.append([c + rad * wire, c + up * wire, c - rad * wire, c - up * wire])
        sh = Shell()
        sh.add(rings[0], "start")
        for s in range(steps):
            A, B = rings[s], rings[s + 1]
            for k in range(4):
                k2 = (k + 1) % 4
                sh.add([A[k2], A[k], B[k], B[k2]], "side")
        sh.add(list(reversed(rings[-1])), "end")
        self._commit(sh, mat)

    def tri_count(self):
        return sum(len(p) - 2 for p, _ in self.faces)


# ---------- 材質、物件、動畫 ----------
def get_material(name):
    mat = bpy.data.materials.get(name)
    if mat:
        return mat
    color, metallic, rough = MATERIALS[name]
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = (*color, 1.0)
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = rough
    mat.diffuse_color = (*color, 1.0)
    mat.use_backface_culling = True
    return mat


class Part:
    """一個零件 = 一個乾淨的 .blend 場景。"""

    def __init__(self, part_id):
        self.id = part_id
        bpy.ops.wm.read_factory_settings(use_empty=True)
        self.scene = bpy.context.scene
        self.scene.render.fps = FPS
        self.scene.frame_start = 0
        self.scene.frame_end = 120
        self.objects = []
        self.pivots = {}
        self.tris = 0
        self.animated = []

    def _link(self, obj, pivot, parent):
        self.scene.collection.objects.link(obj)
        pivot = Vector(pivot)
        self.pivots[obj.name] = pivot
        if parent is not None:
            obj.parent = parent
            obj.location = pivot - self.pivots[parent.name]
        else:
            obj.location = pivot
        obj.rotation_mode = "XYZ"
        self.objects.append(obj)
        return obj

    def empty(self, name, pivot=(0, 0, 0), parent=None):
        obj = bpy.data.objects.new(name, None)
        obj.empty_display_size = 0.2
        return self._link(obj, pivot, parent)

    def mesh(self, name, mb, pivot=(0, 0, 0), parent=None):
        pivot = Vector(pivot)
        me = bpy.data.meshes.new("%s_%s" % (self.id, name))
        bm = bmesh.new()
        uv = bm.loops.layers.uv.new("UVMap")
        mats = []
        for pts, mat in mb.faces:
            if mat not in mats:
                mats.append(mat)
            verts = [bm.verts.new(p - pivot) for p in pts]
            f = bm.faces.new(verts)
            f.material_index = mats.index(mat)
            f.smooth = False
            # 方塊投影：1 單位 = 1 張貼圖寬（用零件座標，不是物件座標）
            nrm = (pts[1] - pts[0]).cross(pts[2] - pts[0])
            ax = max(range(3), key=lambda i: abs(nrm[i]))
            for loop, p in zip(f.loops, pts):
                if ax == 1:
                    loop[uv].uv = (p.x, p.z)
                elif ax == 0:
                    loop[uv].uv = (-p.y, p.z)
                else:
                    loop[uv].uv = (p.x, -p.y)
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
        bm.normal_update()
        bm.to_mesh(me)
        bm.free()
        for m in mats:
            me.materials.append(get_material(m))
        self.tris += mb.tri_count()
        obj = bpy.data.objects.new(name, me)
        return self._link(obj, pivot, parent)

    def bake(self, obj, anim, seconds, fn=None):
        """每一格都下關鍵影格，再推到名叫 anim 的 NLA 軌道（匯出時動畫就叫這個名字）。"""
        ad = obj.animation_data or obj.animation_data_create()
        act = bpy.data.actions.new("%s_%s_%s" % (self.id, obj.name, anim))
        ad.action = act
        rest = obj.location.copy()
        frames = int(round(seconds * FPS))
        for f in range(frames + 1):
            d = (fn(f / FPS) if fn else None) or {}
            if f in (0, frames):
                # 頭尾都要是靜止姿勢：run 才接得起來，trigger 才會回到原位，兩個動畫也才能互相切換
                moved = (Vector(d.get("loc", (0, 0, 0))).length + sum(abs(math.sin(v)) + abs(1 - math.cos(v)) for v in d.get("rot", (0, 0, 0)))
                         + (Vector(d.get("scale", (1, 1, 1))) - Vector((1, 1, 1))).length)
                if moved > 1e-6:
                    raise RuntimeError("%s 的 %s 動畫在第 %d 格不是靜止姿勢" % (obj.name, anim, f))
            obj.location = rest + Vector(d.get("loc", (0, 0, 0)))
            obj.rotation_euler = d.get("rot", (0, 0, 0))
            obj.scale = d.get("scale", (1, 1, 1))
            for path in ("location", "rotation_euler", "scale"):
                obj.keyframe_insert(path, frame=f)
        track = ad.nla_tracks.new()
        track.name = anim
        strip = track.strips.new(anim, 0, act)
        strip.name = anim
        if hasattr(strip, "action_slot") and strip.action_slot is None and len(act.slots):
            strip.action_slot = act.slots[0]
        ad.action = None
        obj.location = rest
        obj.rotation_euler = (0, 0, 0)
        obj.scale = (1, 1, 1)
        if obj.name not in self.animated:
            self.animated.append(obj.name)

    def anims(self, obj, run=None, trigger=None, trigger_len=0.5):
        """run 一律 2.0 秒；兩個動畫都給同一批物件下軌道，切換動畫時才不會留下殘姿。"""
        self.bake(obj, "run", 2.0, run)
        self.bake(obj, "trigger", trigger_len, trigger)

    def bounds(self):
        lo = Vector((1e9, 1e9, 1e9))
        hi = Vector((-1e9, -1e9, -1e9))
        self.scene.frame_set(0)   # NLA 會依目前影格擺姿勢，量尺寸要在第 0 格（靜止姿勢）
        bpy.context.view_layer.update()
        for obj in self.objects:
            if obj.type != "MESH":
                continue
            for v in obj.data.vertices:
                w = obj.matrix_world @ v.co
                for i in range(3):
                    lo[i] = min(lo[i], w[i])
                    hi[i] = max(hi[i], w[i])
        # 回傳正面座標：x、z（高）、d（深度）
        return {"x": (lo.x, hi.x), "y_up": (lo.z, hi.z), "depth": (-hi.y, -lo.y)}

    def export(self, glb_path, blend_path=None):
        self.scene.frame_set(0)
        os.makedirs(os.path.dirname(glb_path), exist_ok=True)
        if blend_path:
            os.makedirs(os.path.dirname(blend_path), exist_ok=True)
            bpy.ops.wm.save_as_mainfile(filepath=blend_path, check_existing=False)
        want = dict(
            filepath=glb_path,
            export_format="GLB",
            export_yup=True,
            use_selection=False,
            export_apply=False,
            export_texcoords=True,
            export_normals=True,
            export_materials="EXPORT",
            export_cameras=False,
            export_lights=False,
            export_extras=False,
            export_animations=True,
            export_animation_mode="NLA_TRACKS",
            export_force_sampling=True,
            export_frame_range=False,
            export_anim_slide_to_zero=True,
            export_optimize_animation_size=False,
            export_optimize_animation_keep_anim_object=True,
            export_bake_animation=False,
        )
        props = bpy.ops.export_scene.gltf.get_rna_type().properties.keys()
        kw = {k: v for k, v in want.items() if k in props}
        missing = sorted(set(want) - set(kw))
        if missing:
            print("  (這版 glTF 匯出器沒有這些選項，已略過：%s)" % ", ".join(missing))
        bpy.ops.export_scene.gltf(**kw)


# ---------- 動畫曲線小工具 ----------
def decay_osc(t, dur, amp, cycles, power=2.0):
    """從 0 開始、在 dur 結束時回到 0 的衰減擺動。"""
    if t <= 0.0 or t >= dur:
        return 0.0
    return amp * (1.0 - t / dur) ** power * math.sin(2 * math.pi * cycles * t / dur)


def bump(t, dur):
    """0 → 1 → 0 的一下凸起，dur 之後維持 0。"""
    if t <= 0.0 or t >= dur:
        return 0.0
    return math.sin(math.pi * t / dur)


def smooth(t, t0, t1):
    if t <= t0:
        return 0.0
    if t >= t1:
        return 1.0
    u = (t - t0) / (t1 - t0)
    return u * u * (3 - 2 * u)
