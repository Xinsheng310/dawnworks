# -*- coding: utf-8 -*-
"""定裝畫面用的共用工具：建模小工具和材質。

所有幾何都用「Godot 座標」寫（+X 右、+Y 上、+Z 朝玩家），物件掛在一個轉了 90 度的根節點下，
所以不用自己換算成 Blender 座標。

材質的磨損和髒污都是算出來的，不用貼圖：
  - 凹處（被旁邊的東西擋住的地方）變髒：用 Ambient Occlusion 節點。
  - 凸的邊緣磨亮或掉漆：用 Bevel 節點算出的圓角法線和原本的法線比較。
之後要把零件烤成貼圖時，烤的就是這兩樣加上底色。
"""
import bpy
import bmesh
import math
from math import sin, cos, pi, tau, radians
from mathutils import Vector, Matrix

ROOT = None
GLOW_VALUES = []       # 零件「通電發光」強度的節點，算不同光層時一起調
OUTLINE = 0.03         # 零件黑色外框的粗細（大約是 640×360 畫面上的一個像素）


def init_scene():
    global ROOT
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    ROOT = bpy.data.objects.new("Root", None)
    ROOT.rotation_euler = (pi / 2, 0, 0)      # Godot (x, y, z) -> Blender (x, -z, y)
    bpy.context.scene.collection.objects.link(ROOT)
    return ROOT


def g2b(p):
    return Vector((p[0], -p[2], p[1]))


def circ(cx, cy, r, n=24, a0=0.0, a1=tau):
    full = abs(a1 - a0 - tau) < 1e-6
    count = n if full else n + 1
    return [(cx + r * cos(a0 + (a1 - a0) * i / n), cy + r * sin(a0 + (a1 - a0) * i / n)) for i in range(count)]


def fillet(pts, radius, n=5):
    """把折線的轉角改成圓弧。"""
    pts = [Vector(p) for p in pts]
    out = [pts[0]]
    for i in range(1, len(pts) - 1):
        a, p, b = pts[i - 1], pts[i], pts[i + 1]
        ua, ub = (a - p), (b - p)
        d = min(radius, ua.length * 0.5, ub.length * 0.5)
        s, e = p + ua.normalized() * d, p + ub.normalized() * d
        for k in range(n + 1):
            t = k / n
            out.append(s * (1 - t) ** 2 + p * 2 * t * (1 - t) + e * t ** 2)
    out.append(pts[-1])
    return out


# ---------------------------------------------------------------- 建模
class MB:
    """把很多基本形狀組成一個網格，每個形狀可以指定不同材質。"""

    def __init__(self):
        self.bm = bmesh.new()
        self.mats = []
        self.k = 0
        self.m = Matrix.Identity(4)

    def use(self, mat):
        if mat not in self.mats:
            self.mats.append(mat)
        self.k = self.mats.index(mat)
        return self

    def at(self, loc=(0, 0, 0), rot_y=0.0, rot_z=0.0, rot_x=0.0, base=None):
        """之後加的形狀都先經過這個位置和旋轉。"""
        self.m = (base or Matrix.Identity(4)) @ Matrix.Translation(loc) @ Matrix.Rotation(rot_y, 4, 'Y') \
            @ Matrix.Rotation(rot_z, 4, 'Z') @ Matrix.Rotation(rot_x, 4, 'X')
        return self

    def _begin(self):
        # 不能用「目前有幾個點」來分辨新舊：bmesh 會重複使用刪掉的位置，順序不一定是建立的順序。
        return set(self.bm.verts), set(self.bm.faces)

    def _end(self, mark):
        old_verts, old_faces = mark
        verts = [v for v in self.bm.verts if v not in old_verts]
        if verts:
            bmesh.ops.transform(self.bm, matrix=self.m, verts=verts)
        for f in self.bm.faces:
            if f not in old_faces:
                f.material_index = self.k

    def box(self, c, size, rz=0.0, rx=0.0, ry=0.0):
        mark = self._begin()
        m = Matrix.Translation(c) @ Matrix.Rotation(ry, 4, 'Y') @ Matrix.Rotation(rz, 4, 'Z') @ Matrix.Rotation(rx, 4, 'X') \
            @ Matrix.Diagonal((size[0], size[1], size[2], 1.0))
        bmesh.ops.create_cube(self.bm, size=1.0, matrix=m)
        self._end(mark)
        return self

    def cyl(self, p0, p1, r0, r1=None, segs=24, caps=True):
        mark = self._begin()
        p0, p1 = Vector(p0), Vector(p1)
        v = p1 - p0
        rot = Vector((0, 0, 1)).rotation_difference(v.normalized()).to_matrix().to_4x4()
        m = Matrix.Translation((p0 + p1) * 0.5) @ rot
        bmesh.ops.create_cone(self.bm, cap_ends=caps, cap_tris=False, segments=segs,
                              radius1=r0, radius2=r0 if r1 is None else r1, depth=v.length, matrix=m)
        self._end(mark)
        return self

    def sphere(self, c, r, scale=(1, 1, 1), segs=12, rings=7):
        mark = self._begin()
        m = Matrix.Translation(c) @ Matrix.Diagonal((scale[0], scale[1], scale[2], 1.0))
        bmesh.ops.create_uvsphere(self.bm, u_segments=segs, v_segments=rings, radius=r, matrix=m)
        self._end(mark)
        return self

    def lathe(self, prof, segs=32, c=(0, 0, 0)):
        """prof 是 (半徑, 高度) 的清單，繞 Y 軸轉一圈。"""
        mark = self._begin()
        bm = self.bm
        rings = []
        for r, y in prof:
            if r < 1e-6:
                rings.append([bm.verts.new((c[0], c[1] + y, c[2]))])
            else:
                rings.append([bm.verts.new((c[0] + r * cos(tau * i / segs), c[1] + y, c[2] + r * sin(tau * i / segs)))
                              for i in range(segs)])
        for a, b in zip(rings, rings[1:]):
            for i in range(segs):
                j = (i + 1) % segs
                if len(a) == 1 and len(b) == 1:
                    continue
                if len(a) == 1:
                    bm.faces.new((a[0], b[i], b[j]))
                elif len(b) == 1:
                    bm.faces.new((a[i], a[j], b[0]))
                else:
                    bm.faces.new((a[i], a[j], b[j], b[i]))
        self._end(mark)
        return self

    def prism(self, loops, z0, z1):
        """XY 平面上的形狀（第一圈是外框，其他是洞），從 z0 拉到 z1。"""
        mark = self._begin()
        tmp = bmesh.new()
        for loop in loops:
            vs = [tmp.verts.new((x, y, z0)) for x, y in loop]
            for i in range(len(vs)):
                tmp.edges.new((vs[i], vs[(i + 1) % len(vs)]))
        bmesh.ops.triangle_fill(tmp, use_beauty=True, use_dissolve=False, edges=tmp.edges[:])
        ret = bmesh.ops.extrude_face_region(tmp, geom=tmp.faces[:], use_keep_orig=True)
        top = [g for g in ret['geom'] if isinstance(g, bmesh.types.BMVert)]
        bmesh.ops.translate(tmp, vec=(0, 0, z1 - z0), verts=top)
        me = bpy.data.meshes.new("tmp")
        tmp.to_mesh(me)
        tmp.free()
        self.bm.from_mesh(me)
        bpy.data.meshes.remove(me)
        self._end(mark)
        return self

    def tube(self, pts, r, segs=10, closed=False, caps=True):
        """沿著折線的圓管。"""
        mark = self._begin()
        bm = self.bm
        pts = [Vector(p) for p in pts]
        n = len(pts)
        tans = []
        for i in range(n):
            if closed:
                t = pts[(i + 1) % n] - pts[i - 1]
            elif i == 0:
                t = pts[1] - pts[0]
            elif i == n - 1:
                t = pts[-1] - pts[-2]
            else:
                t = (pts[i + 1] - pts[i]).normalized() + (pts[i] - pts[i - 1]).normalized()
            tans.append(t.normalized())
        up = Vector((0, 0, 1)) if abs(tans[0].z) < 0.9 else Vector((1, 0, 0))
        nrm = (up - tans[0] * up.dot(tans[0])).normalized()
        rings = []
        for i in range(n):
            t = tans[i]
            nrm = (nrm - t * nrm.dot(t)).normalized()
            b = t.cross(nrm)
            rings.append([bm.verts.new(pts[i] + (nrm * cos(tau * k / segs) + b * sin(tau * k / segs)) * r)
                          for k in range(segs)])
        for i in range(n if closed else n - 1):
            a, b = rings[i], rings[(i + 1) % n]
            for k in range(segs):
                bm.faces.new((a[k], a[(k + 1) % segs], b[(k + 1) % segs], b[k]))
        if caps and not closed:
            bm.faces.new(rings[0])
            bm.faces.new(rings[-1])
        self._end(mark)
        return self

    def bolt(self, c, r=0.06, h=0.05, axis=(0, 0, 1), washer=True):
        c, ax = Vector(c), Vector(axis).normalized()
        if washer:
            self.cyl(c, c + ax * h * 0.3, r * 1.4, segs=12)
        self.cyl(c, c + ax * h, r, segs=6)
        return self

    def rivet(self, c, r=0.05, axis=(0, 0, 1)):
        ax = Vector(axis).normalized()
        sc = [1.0 - 0.45 * abs(ax[i]) for i in range(3)]
        self.sphere(c, r, scale=sc, segs=10, rings=6)
        return self

    def obj(self, name, parent=None, loc=(0, 0, 0), rot=(0, 0, 0), scale=1.0, smooth=40.0, hull=None):
        bm = self.bm
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        lim = radians(smooth)
        for f in bm.faces:
            f.smooth = True
        for e in bm.edges:
            if len(e.link_faces) != 2 or e.calc_face_angle(0.0) > lim:
                e.smooth = False
        me = bpy.data.meshes.new(name)
        bm.to_mesh(me)
        bm.free()
        for mat in self.mats:
            me.materials.append(mat)
        ob = bpy.data.objects.new(name, me)
        bpy.context.scene.collection.objects.link(ob)
        ob.parent = parent or ROOT
        ob.location = loc
        ob.rotation_euler = rot
        ob.scale = (scale, scale, scale)
        if hull is not None:
            me2 = me.copy()
            me2.materials.clear()
            me2.materials.append(hull)
            for poly in me2.polygons:
                poly.material_index = 0
            ho = bpy.data.objects.new(name + "_outline", me2)
            bpy.context.scene.collection.objects.link(ho)
            ho.parent = ob
            md = ho.modifiers.new("grow", 'DISPLACE')
            md.strength = OUTLINE / scale
            md.mid_level = 0.0
            md.direction = 'NORMAL'
            ho.visible_shadow = False
            ho.visible_diffuse = False
            ho.visible_glossy = False
            ho.visible_transmission = False
            ho["outline"] = True
        return ob


# ---------------------------------------------------------------- 材質
class Graph:
    def __init__(self, mat):
        mat.use_nodes = True
        self.t = mat.node_tree
        self.t.nodes.clear()

    def node(self, typ, **kw):
        n = self.t.nodes.new(typ)
        for k, v in kw.items():
            setattr(n, k, v)
        return n

    def put(self, sock, v):
        if isinstance(v, bpy.types.NodeSocket):
            self.t.links.new(v, sock)
        elif isinstance(v, (tuple, list)) and len(v) == 3 and sock.type == 'RGBA':
            sock.default_value = (v[0], v[1], v[2], 1.0)
        else:
            sock.default_value = v

    def coords(self, scale):
        tc = self.node('ShaderNodeTexCoord')
        mp = self.node('ShaderNodeMapping')
        self.t.links.new(tc.outputs['Object'], mp.inputs['Vector'])
        mp.inputs['Scale'].default_value = scale
        return mp.outputs[0]

    def noise(self, vec, scale, detail=4.0, rough=0.55):
        n = self.node('ShaderNodeTexNoise')
        self.put(n.inputs['Vector'], vec)
        n.inputs['Scale'].default_value = scale
        n.inputs['Detail'].default_value = detail
        n.inputs['Roughness'].default_value = rough
        return n.outputs[0]

    def mr(self, v, a, b, lo=0.0, hi=1.0):
        n = self.node('ShaderNodeMapRange')
        n.clamp = True
        for i, x in enumerate((v, a, b, lo, hi)):
            self.put(n.inputs[i], x)
        return n.outputs[0]

    def math(self, op, a, b=0.0):
        n = self.node('ShaderNodeMath', operation=op)
        self.put(n.inputs[0], a)
        self.put(n.inputs[1], b)
        return n.outputs[0]

    def mix(self, f, a, b):
        n = self.node('ShaderNodeMix', data_type='RGBA')
        ins = {i.identifier: i for i in n.inputs}
        self.put(ins['Factor_Float'], f)
        self.put(ins['A_Color'], a)
        self.put(ins['B_Color'], b)
        return next(o for o in n.outputs if o.identifier == 'Result_Color')

    def mul(self, f, a, b):
        n = self.node('ShaderNodeMix', data_type='RGBA', blend_type='MULTIPLY')
        ins = {i.identifier: i for i in n.inputs}
        self.put(ins['Factor_Float'], f)
        self.put(ins['A_Color'], a)
        self.put(ins['B_Color'], b)
        return next(o for o in n.outputs if o.identifier == 'Result_Color')

    def mixf(self, f, a, b):
        n = self.node('ShaderNodeMix', data_type='FLOAT')
        ins = {i.identifier: i for i in n.inputs}
        self.put(ins['Factor_Float'], f)
        self.put(ins['A_Float'], a)
        self.put(ins['B_Float'], b)
        return next(o for o in n.outputs if o.identifier == 'Result_Float')


def surface(name, base, rough=0.6, metal=0.0,
            rust=0.3, rust_a=(0.07, 0.025, 0.012), rust_b=(0.26, 0.09, 0.03),
            grime=0.7, grime_col=(0.012, 0.010, 0.008),
            wear=0.6, wear_col=(0.8, 0.8, 0.8), wear_rough=0.3, wear_metal=1.0,
            scale=1.0, stretch=(1, 1, 1), var=0.3, bump=0.2,
            ao_dist=0.3, ao_local=False, edge_r=0.025, streak=0.0, glow=False, spots=0.0, grain=0.3):
    """有鏽斑、凹處髒污、邊緣磨損的表面。
    rust：鏽斑佔多少（0～1）。grime：凹處有多髒。wear：凸邊磨損多明顯，磨出來的顏色是 wear_col。
    streak：往下流的水痕（牆用）。spots：細小的斑點（鑄鐵、舊漆用）。glow：零件通電時會發橘光。"""
    mat = bpy.data.materials.new(name)
    g = Graph(mat)
    sc = (scale * stretch[0], scale * stretch[1], scale * stretch[2])
    P = g.coords(sc)
    n_big = g.noise(P, 1.3, 5.0, 0.6)
    n_mid = g.noise(P, 6.0, 4.0, 0.6)
    n_fine = g.noise(P, 28.0, 2.0, 0.5)

    # 底色有深有淺
    dark = tuple(c * (1.0 - var) for c in base)
    lite = tuple(min(1.0, c * (1.0 + var * 0.6)) for c in base)
    col = g.mix(g.mr(n_mid, 0.3, 0.7), dark, lite)
    if grain > 0.0:      # 細小的深色顆粒，畫面縮小成像素之後才有粗糙的質感
        col = g.mul(g.math('MULTIPLY', g.mr(n_fine, 0.56, 0.38), grain), col, (0.3, 0.28, 0.25))

    # 鏽斑
    blend = g.math('ADD', g.math('MULTIPLY', n_big, 0.65), g.math('MULTIPLY', n_mid, 0.35))
    t = 0.74 - 0.42 * rust
    rust_mask = g.mr(blend, t, t + 0.09) if rust > 0.0 else None
    if rust_mask is not None:
        rust_col = g.mix(g.mr(n_fine, 0.35, 0.65), rust_a, rust_b)
        col = g.mix(rust_mask, col, rust_col)
    if spots > 0.0:
        col = g.mix(g.math('MULTIPLY', g.mr(n_fine, 0.62, 0.7), spots), col, rust_a)
    if streak > 0.0:
        S = g.coords((scale * 5.0, scale * 0.22, scale * 5.0))
        s_mask = g.math('MULTIPLY', g.mr(g.noise(S, 1.0, 3.0, 0.5), 0.5, 0.78), streak)
        col = g.mix(s_mask, col, grime_col)

    # 凹處髒污
    ao = g.node('ShaderNodeAmbientOcclusion', samples=8, only_local=ao_local)
    ao.inputs['Distance'].default_value = ao_dist
    occ = ao.outputs['AO']
    cav = g.math('MULTIPLY', g.mr(occ, 0.35, 0.9, 1.0, 0.0), g.mr(n_mid, 0.2, 0.65, 0.55, 1.0))
    cav = g.math('MULTIPLY', cav, grime)
    col = g.mix(cav, col, grime_col)

    # 凸邊磨損
    bv = g.node('ShaderNodeBevel', samples=6)
    bv.inputs['Radius'].default_value = edge_r
    geo = g.node('ShaderNodeNewGeometry')
    dot = g.node('ShaderNodeVectorMath', operation='DOT_PRODUCT')
    g.t.links.new(bv.outputs['Normal'], dot.inputs[0])
    g.t.links.new(geo.outputs['Normal'], dot.inputs[1])
    edge = g.mr(dot.outputs['Value'], 0.985, 0.86, 0.0, 1.0)
    edge = g.math('MULTIPLY', edge, g.mr(occ, 0.55, 0.9))
    chip = g.mr(g.math('ADD', g.math('MULTIPLY', n_fine, 0.6), g.math('MULTIPLY', n_mid, 0.4)), 0.36, 0.56)
    edge = g.math('MULTIPLY', g.math('MULTIPLY', edge, chip), wear)
    col = g.mix(edge, col, wear_col)

    # 粗糙度、金屬感
    r = g.mr(n_mid, 0.3, 0.7, max(0.05, rough - 0.08), min(1.0, rough + 0.1))
    m = metal
    if rust_mask is not None:
        r = g.mixf(rust_mask, r, 0.93)
        m = g.mixf(rust_mask, metal, 0.0)
    r = g.mixf(cav, r, 0.95)
    m = g.mixf(cav, m, 0.0)
    r = g.mixf(edge, r, wear_rough)
    m = g.mixf(edge, m, wear_metal)

    # 表面的細微起伏
    height = g.math('ADD', g.math('MULTIPLY', n_fine, 0.5), g.math('MULTIPLY', n_mid, 0.5))
    if rust_mask is not None:
        height = g.math('ADD', height, g.math('MULTIPLY', rust_mask, 0.4))
    bp = g.node('ShaderNodeBump')
    bp.inputs['Strength'].default_value = bump
    bp.inputs['Distance'].default_value = 0.03
    g.t.links.new(height, bp.inputs['Height'])
    g.t.links.new(bv.outputs['Normal'], bp.inputs['Normal'])

    p = g.node('ShaderNodeBsdfPrincipled')
    g.put(p.inputs['Base Color'], col)
    g.put(p.inputs['Roughness'], r)
    g.put(p.inputs['Metallic'], m)
    g.t.links.new(bp.outputs['Normal'], p.inputs['Normal'])
    if glow:
        info = g.node('ShaderNodeObjectInfo')
        val = g.node('ShaderNodeValue')
        val.outputs[0].default_value = 0.0
        GLOW_VALUES.append(val)
        on = g.math('SUBTRACT', 1.0, info.outputs['Alpha'])
        hot = g.mix(g.math('ADD', g.mr(occ, 0.3, 0.95, 1.0, 0.0), g.mr(n_mid, 0.35, 0.75, 0.0, 0.4)),
                    (1.0, 0.2, 0.012), (0.08, 0.005, 0.0))
        hot = g.mix(edge, hot, (1.0, 0.5, 0.1))
        g.put(p.inputs['Emission Color'], hot)
        g.put(p.inputs['Emission Strength'], g.math('MULTIPLY', on, val.outputs[0]))
    out = g.node('ShaderNodeOutputMaterial')
    g.t.links.new(p.outputs[0], out.inputs['Surface'])
    return mat


def plain(name, color, rough=0.7, metal=0.0):
    mat = bpy.data.materials.new(name)
    g = Graph(mat)
    p = g.node('ShaderNodeBsdfPrincipled')
    g.put(p.inputs['Base Color'], color)
    p.inputs['Roughness'].default_value = rough
    p.inputs['Metallic'].default_value = metal
    out = g.node('ShaderNodeOutputMaterial')
    g.t.links.new(p.outputs[0], out.inputs['Surface'])
    return mat


def emissive(name, col_a, col_b, scale=4.0, lo=0.3, hi=0.7):
    """會發光的表面，亮度有深淺變化。回傳 (材質, 強度節點)。"""
    mat = bpy.data.materials.new(name)
    g = Graph(mat)
    P = g.coords((scale, scale, scale))
    f = g.mr(g.noise(P, 1.0, 4.0, 0.6), lo, hi)
    e = g.node('ShaderNodeEmission')
    g.put(e.inputs['Color'], g.mix(f, col_a, col_b))
    e.inputs['Strength'].default_value = 0.0
    out = g.node('ShaderNodeOutputMaterial')
    g.t.links.new(e.outputs[0], out.inputs['Surface'])
    return mat, e.inputs['Strength']


def outline_material():
    """零件的黑色外框：只畫背面（和遊戲裡的做法一樣）。"""
    mat = bpy.data.materials.new("M_Outline")
    g = Graph(mat)
    geo = g.node('ShaderNodeNewGeometry')
    tr = g.node('ShaderNodeBsdfTransparent')
    em = g.node('ShaderNodeEmission')
    em.inputs['Color'].default_value = (0, 0, 0, 1)
    mx = g.node('ShaderNodeMixShader')
    g.t.links.new(geo.outputs['Backfacing'], mx.inputs[0])
    g.t.links.new(tr.outputs[0], mx.inputs[1])
    g.t.links.new(em.outputs[0], mx.inputs[2])
    out = g.node('ShaderNodeOutputMaterial')
    g.t.links.new(mx.outputs[0], out.inputs['Surface'])
    return mat


# ---------------------------------------------------------------- 鏡頭、燈
def make_camera(pos, look, vfov):
    cd = bpy.data.cameras.new("Cam")
    cd.sensor_fit = 'VERTICAL'
    cd.sensor_height = 24.0
    cd.lens = 12.0 / math.tan(radians(vfov) / 2)
    cd.clip_start, cd.clip_end = 0.05, 200
    cam = bpy.data.objects.new("Cam", cd)
    bpy.context.scene.collection.objects.link(cam)
    cam.location = g2b(pos)
    cam.rotation_euler = (g2b(look) - g2b(pos)).normalized().to_track_quat('-Z', 'Y').to_euler()
    bpy.context.scene.camera = cam
    return cam


def make_light(name, kind, pos, look, color, **kw):
    ld = bpy.data.lights.new(name, kind)
    ld.color = color
    ld.energy = 0.0
    for k, v in kw.items():
        setattr(ld, k, v)
    ob = bpy.data.objects.new(name, ld)
    bpy.context.scene.collection.objects.link(ob)
    ob.location = g2b(pos)
    if look is not None:
        ob.rotation_euler = (g2b(look) - g2b(pos)).normalized().to_track_quat('-Z', 'Y').to_euler()
    return ld
