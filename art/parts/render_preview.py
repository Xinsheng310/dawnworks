"""把匯出的 glb 重新匯入 Blender 算預覽圖（看到的就是遊戲會拿到的檔案）。

用法（在專案根目錄，先跑過 build_parts.py）：
    D:/Blender/blender.exe -b --factory-startup --python art/parts/render_preview.py

輸出到 build/parts_preview/：
    sheet.png            15 個零件 5x3，正面、暗背景、單一頂燈，每格 256 像素
    sheet_small.png      同一個畫面直接用「每個零件約 34 像素寬」的解析度算、不做反鋸齒（接近遊戲 480x270 的樣子）
    sheet_small_x6.png   上面那張用最近點放大 6 倍，方便人眼檢查
    sheet_angle.png      斜上方透視，檢查厚度與側面
    sheet_trigger.png    trigger 動畫播到 0.075 秒時的樣子（用 glb 裡匯出的動畫擺的）
    gear_mesh.png        兩顆 gear 相鄰（間距 1.0、右邊那顆轉半齒 15 度），四個轉動相位
    gear_mesh_zoom_*.png 咬合處特寫（相位 0 度、7.5 度）
    gear_mesh_mix.png    gear、chain_gear、worn_gear、anchor 排成一列互相咬合
排列順序（由左到右、由上到下）就是 parts_def.PARTS 的順序。
"""
import math
import os
import sys

import bpy
import numpy as np
from mathutils import Vector

sys.dont_write_bytecode = True   # 不要在 art/parts 留下 __pycache__
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
ROOT = os.path.dirname(os.path.dirname(HERE))
import parts_def

GLB_DIR = os.path.join(ROOT, "godot", "assets", "parts")
OUT = os.path.join(ROOT, "build", "parts_preview")
CELL = 1.3          # 總覽圖每格的間距（零件本身最多 0.9，齒輪的齒會到 1.11）
PX_PER_UNIT_SMALL = 34 / 0.9


def new_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    try:
        sc.render.engine = "BLENDER_EEVEE"
    except TypeError:
        sc.render.engine = "BLENDER_EEVEE_NEXT"
    world = bpy.data.worlds.new("W")
    world.use_nodes = True
    bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs[0].default_value = (0.012, 0.011, 0.010, 1)
    bg.inputs[1].default_value = 1.0
    sc.world = world
    sc.view_settings.view_transform = "Standard"
    return sc


def flat_mat(name, color, rough=0.9):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Roughness"].default_value = rough
    return m


def add_plane(sc, name, x0, x1, z0, z1, y, mat):
    me = bpy.data.meshes.new(name)
    me.from_pydata([(x0, y, z0), (x1, y, z0), (x1, y, z1), (x0, y, z1)], [], [(0, 1, 2, 3)])
    me.materials.append(mat)
    ob = bpy.data.objects.new(name, me)
    sc.collection.objects.link(ob)
    return ob


def add_pin(sc, x, z, mat):
    n = 8
    verts, faces = [], []
    for k in range(n):
        a = 2 * math.pi * k / n
        verts.append((x + 0.05 * math.cos(a), 0.0, z + 0.05 * math.sin(a)))
        verts.append((x + 0.05 * math.cos(a), -0.30, z + 0.05 * math.sin(a)))
    for k in range(n):
        k2 = (k + 1) % n
        faces.append((2 * k, 2 * k + 1, 2 * k2 + 1, 2 * k2))
    faces.append(tuple(2 * k + 1 for k in range(n)))
    me = bpy.data.meshes.new("Pin")
    me.from_pydata(verts, [], faces)
    me.materials.append(mat)
    ob = bpy.data.objects.new("Pin", me)
    sc.collection.objects.link(ob)


def import_part(sc, part_id, x, z, rotor_deg=None, pose_anim=None):
    """匯入一個 glb，放到 (x, z)。rotor_deg 是 Rotor 從正面看逆時針轉的角度。
    pose_anim 給動畫名稱時不清掉動畫，改成只播那一個（之後用 frame_set 擺到想看的時間）。"""
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=os.path.join(GLB_DIR, part_id + ".glb"))
    new = [o for o in bpy.data.objects if o not in before]
    for o in new:
        ad = o.animation_data
        if not ad:
            continue
        if pose_anim is None:
            o.animation_data_clear()
            continue
        found = None
        for tr in ad.nla_tracks:
            if tr.name == pose_anim and len(tr.strips):
                found = tr.strips[0]
            tr.mute = True
        if found is None:
            raise RuntimeError("%s 的 %s 沒有匯入動畫 %s" % (part_id, o.name, pose_anim))
        ad.action = found.action
        if hasattr(found, "action_slot") and found.action_slot is not None:
            ad.action_slot = found.action_slot
    holder = bpy.data.objects.new("Cell_" + part_id, None)
    sc.collection.objects.link(holder)
    holder.location = (x, 0, z)
    for o in new:
        if o.parent is None:
            o.parent = holder
        if rotor_deg is not None and o.name.split(".")[0] == "Rotor":
            o.rotation_mode = "XYZ"
            o.rotation_euler = (0, -math.radians(rotor_deg), 0)
        if o.type == "MESH":
            for m in o.data.materials:
                if m:
                    m.use_backface_culling = True   # 面如果反了，在這裡就會破洞
    return new


def add_camera(sc, cx, cz, width):
    cam = bpy.data.cameras.new("Cam")
    cam.type = "ORTHO"
    cam.ortho_scale = width
    ob = bpy.data.objects.new("Cam", cam)
    sc.collection.objects.link(ob)
    ob.location = (cx, -10, cz)
    ob.rotation_euler = (math.radians(90), 0, 0)
    sc.camera = ob


def add_top_light(sc, cx, top_z, power):
    li = bpy.data.lights.new("TopLamp", "POINT")
    li.energy = power
    li.shadow_soft_size = 0.05
    li.color = (1.0, 0.86, 0.66)
    ob = bpy.data.objects.new("TopLamp", li)
    sc.collection.objects.link(ob)
    ob.location = (cx, -7.0, top_z)


def render(sc, path, w, h, aa=True):
    sc.render.resolution_x = w
    sc.render.resolution_y = h
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = "PNG"
    sc.render.filepath = path
    if hasattr(sc, "eevee"):
        try:
            sc.eevee.taa_render_samples = 32 if aa else 8
        except Exception:
            pass
    sc.render.filter_size = 1.5 if aa else 0.01
    bpy.ops.render.render(write_still=True)
    print("RENDERED", path, w, h)


def upscale_nearest(src, dst, k):
    img = bpy.data.images.load(src)
    w, h = img.size
    px = np.array(img.pixels[:], dtype=np.float32).reshape(h, w, 4)
    big = np.repeat(np.repeat(px, k, axis=0), k, axis=1)
    out = bpy.data.images.new("up", w * k, h * k, alpha=True)
    out.pixels = big.ravel().tolist()
    out.filepath_raw = dst
    out.file_format = "PNG"
    out.save()
    print("UPSCALED", dst, w * k, h * k)


def panel_mats():
    return (flat_mat("PreviewPanel", (0.060, 0.050, 0.042)),
            flat_mat("PreviewCell", (0.085, 0.070, 0.058)),
            flat_mat("PreviewPin", (0.42, 0.43, 0.45), 0.5))


def sheet():
    sc = new_scene()
    panel, cell, pin = panel_mats()
    cols, rows = 5, 3
    w, h = cols * CELL, rows * CELL
    add_plane(sc, "Panel", -w, w, -h, h, 0.02, panel)
    for i, (part_id, _) in enumerate(parts_def.PARTS):
        c, r = i % cols, i // cols
        x = (c - (cols - 1) / 2) * CELL
        z = ((rows - 1) / 2 - r) * CELL
        add_plane(sc, "CellFloor", x - 0.45, x + 0.45, z - 0.45, z + 0.45, 0.0, cell)
        add_pin(sc, x, z, pin)
        import_part(sc, part_id, x, z)
    add_camera(sc, 0, 0, w)
    add_top_light(sc, 0, h / 2 + 4.0, 6500)
    big = os.path.join(OUT, "sheet.png")
    render(sc, big, cols * 256, rows * 256, aa=True)
    small = os.path.join(OUT, "sheet_small.png")
    sw = int(round(w * PX_PER_UNIT_SMALL))
    sh = int(round(h * PX_PER_UNIT_SMALL))
    render(sc, small, sw, sh, aa=False)
    upscale_nearest(small, os.path.join(OUT, "sheet_small_x6.png"), 6)
    # 斜上方透視再看一次，確認厚度、側面和有沒有破面（遊戲鏡頭也是略為俯視）
    cam = sc.camera
    cam.data.type = "PERSP"
    cam.data.lens = 50
    cam.location = (3.2, -9.0, 5.0)
    look = Vector((0.0, 0.0, -0.1)) - cam.location
    cam.rotation_euler = look.to_track_quat("-Z", "Y").to_euler()
    render(sc, os.path.join(OUT, "sheet_angle.png"), 1280, 768, aa=True)


def trigger_sheet(t=0.075):
    """trigger 動畫播到 t 秒時的樣子（從 glb 匯入的動畫，不是重算的），和 sheet.png 對照看每個零件動了什麼。"""
    sc = new_scene()
    sc.render.fps = 60
    panel, cell, pin = panel_mats()
    cols, rows = 5, 3
    w, h = cols * CELL, rows * CELL
    add_plane(sc, "Panel", -w, w, -h, h, 0.02, panel)
    for i, (part_id, _) in enumerate(parts_def.PARTS):
        c, r = i % cols, i // cols
        x = (c - (cols - 1) / 2) * CELL
        z = ((rows - 1) / 2 - r) * CELL
        add_plane(sc, "CellFloor", x - 0.45, x + 0.45, z - 0.45, z + 0.45, 0.0, cell)
        add_pin(sc, x, z, pin)
        import_part(sc, part_id, x, z, pose_anim="trigger")
    add_camera(sc, 0, 0, w)
    add_top_light(sc, 0, h / 2 + 4.0, 6500)
    f = t * 60
    sc.frame_set(int(f), subframe=f - int(f))
    render(sc, os.path.join(OUT, "sheet_trigger.png"), cols * 256, rows * 256, aa=True)


def gear_mesh():
    sc = new_scene()
    panel, cell, pin = panel_mats()
    add_plane(sc, "Panel", -6, 6, -6, 6, 0.02, panel)
    # 四個相位：左邊齒輪轉 th，右邊齒輪轉 15 - th（方向相反）
    phases = (0.0, 7.5, 15.0, 22.5)
    for i, th in enumerate(phases):
        ox = (i % 2) * 2.6 - 1.3 - 0.5
        oz = 0.7 - (i // 2) * 1.4
        for dx, deg in ((0.0, th), (1.0, 15.0 - th)):
            add_plane(sc, "CellFloor", ox + dx - 0.45, ox + dx + 0.45, oz - 0.45, oz + 0.45, 0.0, cell)
            add_pin(sc, ox + dx, oz, pin)
            import_part(sc, "gear", ox + dx, oz, deg)
    add_camera(sc, 0, 0, 5.4)
    add_top_light(sc, 0, 5.0, 5200)
    render(sc, os.path.join(OUT, "gear_mesh.png"), 1350, 700, aa=True)
    # 咬合處特寫：相位 0 度與 7.5 度
    for i, name in ((0, "gear_mesh_zoom_00.png"), (1, "gear_mesh_zoom_075.png")):
        ox = (i % 2) * 2.6 - 1.3 - 0.5
        sc.camera.location = (ox + 0.5, -10, 0.7)
        sc.camera.data.ortho_scale = 0.9
        render(sc, os.path.join(OUT, name), 700, 700, aa=True)

    sc = new_scene()
    panel, cell, pin = panel_mats()
    add_plane(sc, "Panel", -6, 6, -6, 6, 0.02, panel)
    ids = ("gear", "chain_gear", "worn_gear", "anchor", "gear")
    for i, part_id in enumerate(ids):
        x = i - 2.0
        add_plane(sc, "CellFloor", x - 0.45, x + 0.45, -0.45, 0.45, 0.0, cell)
        add_pin(sc, x, 0, pin)
        import_part(sc, part_id, x, 0, 15.0 if i % 2 else 0.0)
    add_camera(sc, 0, 0, 5.4)
    add_top_light(sc, 0, 4.4, 5200)
    render(sc, os.path.join(OUT, "gear_mesh_mix.png"), 1350, 400, aa=True)


os.makedirs(OUT, exist_ok=True)
sheet()
trigger_sheet()
gear_mesh()
print("PREVIEW_DONE")
