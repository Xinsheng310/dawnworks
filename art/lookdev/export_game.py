# -*- coding: utf-8 -*-
"""
把定裝畫面的場景和零件匯出成遊戲用的素材。

執行（不開視窗）：
  D:\\Blender\\blender.exe -b --factory-startup --python art/lookdev/export_game.py -- [room] [haze] [parts] [extras]
  不給參數就全部做。加 --quick 樣本數降低（看流程用）。

輸出：
  godot/assets/room/room.glb                 機房（牆、面板、鍋爐、管線、吊燈、桌子、時鐘指針），不含零件
  godot/assets/room/bake/<組>_<光層>.png      機房的光影貼圖。組：shell、panel、machines、desk；光層：base 頂燈、fire 爐火、moon 月光
  godot/assets/room/haze_<鏡頭>.png           霧氣（吊燈光束、月光光柱），每個鏡頭位置一張，640×360，疊在背景上
  godot/assets/room/hazefire_<鏡頭>.png       爐火照亮的霧
  godot/assets/parts/<id>.glb                零件（顏色貼圖包在裡面）。節點：Body 不轉的部分；Phase → Kick → Rotor 會轉的部分
                                             動畫：run（Rotor 轉一圈 2 秒）、trigger（得分那一下）
  godot/assets/parts/badge_<變體>.glb         變體標記
  godot/assets/parts/crate.glb               選零件用的木箱（一排三格）

機房的做法：光影全部在 Blender 算好、烤進貼圖，遊戲裡不打光（三個光層各一張，遊戲依強度疊起來）。
零件的做法：只烤顏色（含凹處髒污和磨亮的邊），遊戲裡即時打光，所以可以拿起來、轉動、發亮。
"""
import bpy
import math
import os
import sys
from math import radians, tau, pi, sin, cos
from mathutils import Vector, Matrix

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_lookdev as BL                      # noqa: E402
import ld_lib as L                              # noqa: E402
import ld_parts as P                            # noqa: E402
from ld_lib import MB, circ                     # noqa: E402

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
QUICK = "--quick" in ARGS
STEPS = [a for a in ARGS if not a.startswith("--")] or ["room", "haze", "parts", "extras"]
ASSETS = os.path.join(BL.ROOT_DIR, "godot", "assets")
ROOM_DIR = os.path.join(ASSETS, "room")
BAKE_DIR = os.path.join(ROOM_DIR, "bake")
PARTS_DIR = os.path.join(ASSETS, "parts")
for d in (BAKE_DIR, PARTS_DIR):
    os.makedirs(d, exist_ok=True)

# 遊戲裡的三個鏡頭位置（world.gd 的 POSES 要和這裡一樣）
POSES = {
    "game": (BL.CAM_POS, BL.CAM_LOOK),
    "pick": ((0.0, 0.9, 12.4), (0.0, -4.0, 6.3)),
    "title": ((2.6, 0.6, 7.6), (6.6, 0.9, 1.6)),
}
# 機房的物件分成四組，每組共用一張貼圖：(名稱, 物件, 頂燈那一層的邊長, 其他光層的邊長)
GROUPS = [
    ("shell", ["Wall", "SideWall", "ClockGlass", "ClockFace"], 2048, 512),
    ("panel", ["Panel", "PanelBrackets"], 1024, 512),
    ("machines", ["Boiler", "BoilerDoor", "Gauge", "BoilerPatch", "BoilerSeam", "SteamPipe", "Valve", "WallPipes", "Lamp"], 1024, 512),
    ("desk", ["Desk", "OilCan", "Wrench", "WallProps"], 1024, 512),
]
ROOM_LAYERS = ["base", "fire", "moon"]
FPS = 30


def select_only(obs):
    bpy.context.view_layer.update()
    for ob in bpy.context.scene.objects:
        ob.select_set(False)
    for ob in obs:
        ob.select_set(True)
    bpy.context.view_layer.objects.active = obs[0]


def unwrap(obs, margin=0.003):
    """幾個物件一起攤開，共用一張貼圖的空間。"""
    select_only(obs)
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.uv.smart_project(angle_limit=radians(66.0), island_margin=margin, area_weight=0.0, scale_to_bounds=False)
    bpy.ops.object.mode_set(mode='OBJECT')


def bake_target(mat, image):
    """烤圖要在每個材質裡放一個被選取的貼圖節點，烤出來的結果會寫進那張圖。"""
    nt = mat.node_tree
    node = nt.nodes.get("BakeTarget")
    if node is None:
        node = nt.nodes.new('ShaderNodeTexImage')
        node.name = "BakeTarget"
    node.image = image
    for n in nt.nodes:
        n.select = False
    node.select = True
    nt.nodes.active = node


def bake(obs, image, kind, clear=True):
    sc = bpy.context.scene
    first = clear
    for ob in obs:
        for slot in ob.material_slots:
            bake_target(slot.material, image)
        select_only([ob])
        bpy.ops.object.bake(type=kind, margin=4, use_clear=first, target='IMAGE_TEXTURES')
        first = False


def save_image(image, path):
    image.filepath_raw = path
    image.file_format = 'PNG'
    image.save()


def flat_material(name, image=None):
    """匯出用的簡單材質。有圖就接上顏色貼圖。"""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = next(n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    bsdf.inputs['Metallic'].default_value = 0.4
    bsdf.inputs['Roughness'].default_value = 0.5
    if image is not None:
        tex = mat.node_tree.nodes.new('ShaderNodeTexImage')
        tex.image = image
        mat.node_tree.links.new(tex.outputs['Color'], bsdf.inputs['Base Color'])
    return mat


def use_one_material(ob, mat):
    ob.data.materials.clear()
    ob.data.materials.append(mat)
    for poly in ob.data.polygons:
        poly.material_index = 0


def export_glb(path):
    want = dict(filepath=path, export_format="GLB", export_yup=True, use_selection=False, export_apply=False,
                export_texcoords=True, export_normals=True, export_materials="EXPORT", export_cameras=False,
                export_lights=False, export_extras=False, export_animations=True, export_animation_mode="NLA_TRACKS",
                export_force_sampling=True, export_frame_range=False, export_anim_slide_to_zero=True,
                export_optimize_animation_size=False, export_optimize_animation_keep_anim_object=True,
                export_bake_animation=False)
    props = bpy.ops.export_scene.gltf.get_rna_type().properties.keys()
    bpy.ops.export_scene.gltf(**{k: v for k, v in want.items() if k in props})
    print("exported", os.path.relpath(path, BL.ROOT_DIR), "%.0f KB" % (os.path.getsize(path) / 1024.0))


def clear_lights_and_cameras():
    for ob in list(bpy.data.objects):
        if ob.type in ('LIGHT', 'CAMERA'):
            bpy.data.objects.remove(ob, do_unlink=True)


def fresh_scene():
    # 清空場景，連沒人用的網格也清掉，不然新網格的名字會被加上 .001。
    L.init_scene()
    clear_lights_and_cameras()
    for act in list(bpy.data.actions):
        bpy.data.actions.remove(act)
    for me in list(bpy.data.meshes):
        if me.users == 0:
            bpy.data.meshes.remove(me)


# ---------------------------------------------------------------- 機房
def build_room_scene():
    L.init_scene()
    BL.PARTS.clear()
    BL.HAZE_OB.clear()
    BL.SPLIT_HANDS = True
    BL.build_walls()
    BL.build_panel()
    BL.build_boiler()
    BL.build_pipes()
    BL.build_lamp()
    BL.build_desk()
    BL.build_haze()
    BL.build_lights()
    return L.make_camera(*POSES["game"], BL.CAM_VFOV)


def export_room():
    sc = bpy.context.scene
    build_room_scene()
    sc.cycles.samples = 24 if QUICK else 192
    sc.cycles.use_denoising = True
    sc.render.bake.view_from = 'ACTIVE_CAMERA'       # 反光照遊戲鏡頭的位置算
    groups = []
    for name, names, size, size_low in GROUPS:
        obs = [bpy.data.objects[n] for n in names]
        unwrap(obs)
        groups.append((name, obs, size, size_low))
    for layer in ROOM_LAYERS:
        BL.set_layer(layer)
        for name, obs, size, size_low in groups:
            res = size if layer == "base" else size_low
            if QUICK:
                res = min(res, 512)
            img = bpy.data.images.new("bake_%s_%s" % (name, layer), res, res, alpha=False)
            bake(obs, img, 'COMBINED')
            save_image(img, os.path.join(BAKE_DIR, "%s_%s.png" % (name, layer)))
            print("baked", name, layer, res)
    if "haze" in STEPS:
        export_haze()
    # 換成匯出用的材質：每組一個，名稱是 Bake_<組>，遊戲依名稱接上光影貼圖。
    for name, obs, size, size_low in groups:
        mat = flat_material("Bake_" + name)
        for ob in obs:
            use_one_material(ob, mat)
    # 時鐘的指針：另外的物件，遊戲會轉動它們。原點在鐘面中心，指針朝上。
    base = Matrix(((BL.DIRX, 0, BL.NRMX, 6.0), (0, 1, 0, 0), (BL.DIRZ, 0, BL.NRMZ, 0.0), (0, 0, 0, 1)))
    pivot = bpy.data.objects.new("ClockPivot", None)
    sc.collection.objects.link(pivot)
    pivot.parent = L.ROOT
    pivot.matrix_local = base @ Matrix.Translation((BL.CLOCK_T, BL.CLOCK_Y, -0.76))
    dark = flat_material("Bake_hands")
    for hand, length, width in (("HandHour", 1.5, 0.16), ("HandMinute", 2.2, 0.11)):
        mb = MB().use(dark)
        mb.box((0, length * 0.42, 0.0), (width, length, 0.04))
        mb.obj(hand, parent=pivot)
    mb = MB().use(dark)
    mb.cyl((0, 0, -0.04), (0, 0, 0.06), 0.2)
    mb.obj("HandHub", parent=pivot)
    for ob in BL.HAZE_OB:
        bpy.data.objects.remove(ob, do_unlink=True)
    clear_lights_and_cameras()
    export_glb(os.path.join(ROOM_DIR, "room.glb"))


def export_haze():
    """每個鏡頭位置各算一張霧氣圖（640×360）。場景要先建好（export_room 會呼叫）。"""
    import numpy as np
    sc = bpy.context.scene
    old = (sc.render.resolution_x, sc.render.resolution_y, sc.cycles.samples)
    sc.render.resolution_x, sc.render.resolution_y = 640, 360
    sc.cycles.samples = 48 if QUICK else 256
    cam = sc.camera
    for pose, (pos, look) in POSES.items():
        cam.location = L.g2b(pos)
        cam.rotation_euler = (L.g2b(look) - L.g2b(pos)).normalized().to_track_quat('-Z', 'Y').to_euler()
        bpy.context.view_layer.update()
        for layer, out in (("haze", "haze"), ("hazefire", "hazefire")):
            BL.set_layer(layer)
            tmp = os.path.join(BL.OUT, "haze_tmp.png")
            sc.render.filepath = tmp
            bpy.ops.render.render(write_still=True)
            a = BL.load(tmp)
            if layer == "haze":
                a = np.clip(a - 0.06, 0.0, 1.0) * BL.HAZE_MIX
            if pose == "game":
                a = a * (1.0 - BL.HAZE_STAGE_CUT * BL.stage_mask(a.shape, 10.0))     # 面板上的霧要淡，零件才清楚
            BL.save(a, os.path.join(ROOM_DIR, "%s_%s.png" % (out, pose)))
            print("haze", pose, layer)
    sc.render.resolution_x, sc.render.resolution_y, sc.cycles.samples = old
    cam.location = L.g2b(POSES["game"][0])
    cam.rotation_euler = (L.g2b(POSES["game"][1]) - L.g2b(POSES["game"][0])).normalized().to_track_quat('-Z', 'Y').to_euler()


# ---------------------------------------------------------------- 零件
def color_only(mat):
    """把材質改成「只輸出顏色」（接到發光），這樣烤出來的就是顏色本身：底色加凹處髒污、磨亮的邊。"""
    nt = mat.node_tree
    if nt.nodes.get("BakeEmit") is not None:
        return
    bsdf = next((n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED'), None)
    out = next(n for n in nt.nodes if n.type == 'OUTPUT_MATERIAL')
    em = nt.nodes.new('ShaderNodeEmission')
    em.name = "BakeEmit"
    if bsdf is not None:
        src = bsdf.inputs['Base Color']
        if src.is_linked:
            nt.links.new(src.links[0].from_socket, em.inputs['Color'])
        else:
            em.inputs['Color'].default_value = src.default_value
    nt.links.new(em.outputs[0], out.inputs['Surface'])


def keyframes(ob, anim, seconds, fn):
    """每一格都下關鍵影格，放到名叫 anim 的 NLA 軌道（匯出後動畫就叫這個名字）。頭尾都是靜止姿勢。"""
    ad = ob.animation_data or ob.animation_data_create()
    act = bpy.data.actions.new("%s_%s" % (ob.name, anim))
    ad.action = act
    frames = int(round(seconds * FPS))
    rest = ob.location.copy()
    for f in range(frames + 1):
        d = fn(f / FPS) if (fn is not None and 0 < f < frames) else {}
        ob.location = rest + Vector(d.get("loc", (0, 0, 0)))
        ob.rotation_euler = d.get("rot", (0, 0, 0))
        ob.scale = d.get("scale", (1, 1, 1))
        for path in ("location", "rotation_euler", "scale"):
            ob.keyframe_insert(path, frame=f)
    track = ad.nla_tracks.new()
    track.name = anim
    strip = track.strips.new(anim, 0, act)
    strip.name = anim
    if hasattr(strip, "action_slot") and strip.action_slot is None and len(act.slots):
        strip.action_slot = act.slots[0]
    ad.action = None
    ob.location = rest
    ob.rotation_euler = (0, 0, 0)
    ob.scale = (1, 1, 1)


def decay(t, dur, cycles, power=2.0):
    """由大到小來回擺的曲線，頭尾是 0。"""
    k = min(max(t / dur, 0.0), 1.0)
    return math.sin(k * tau * cycles) * (1.0 - k) ** power


def bump(t, dur):
    """鼓起來再回去的曲線，頭尾是 0。"""
    k = min(max(t / dur, 0.0), 1.0)
    return math.sin(k * pi) ** 2


TRIGGER_LEN = 0.5


def trigger_motion(style):
    if style == "swing":
        return lambda t: {"rot": (0, 0, radians(17.0) * decay(t, TRIGGER_LEN, 2.0))}
    if style == "pulse":
        return lambda t: {"scale": (1.0 + 0.08 * bump(t, TRIGGER_LEN),) * 2 + (1.0,)}
    if style == "shake":
        return lambda t: {"loc": (0.035 * decay(t, TRIGGER_LEN, 4.0), 0.02 * decay(t, TRIGGER_LEN, 3.0), 0)}
    return lambda t: {"scale": (1.0 + 0.08 * bump(t, TRIGGER_LEN),) * 2 + (1.0,)}       # kick


def node(name, parent):
    ob = bpy.data.objects.new(name, None)
    bpy.context.scene.collection.objects.link(ob)
    ob.parent = parent
    return ob


def bake_color(obs, name, size):
    """幾個物件攤開到同一張貼圖，烤出顏色，換成一個帶貼圖的材質。"""
    sc = bpy.context.scene
    unwrap(obs, margin=0.01)
    for ob in obs:
        for slot in ob.material_slots:
            color_only(slot.material)
    img = bpy.data.images.new("tex_" + name, size, size, alpha=False)
    sc.cycles.samples = 16 if QUICK else 96
    sc.cycles.use_denoising = False
    bake(obs, img, 'EMIT')
    save_image(img, os.path.join(BL.OUT, "tex_%s.png" % name))      # 留一份在 build/ 方便檢查
    img.pack()
    mat = flat_material("M_" + name, img)
    for ob in obs:
        use_one_material(ob, mat)


def export_part(part_id):
    fresh_scene()
    rot, fix = MB(), MB()
    P.PART_BUILD[part_id](rot, fix, 0.0)
    root = L.ROOT
    obs = []
    body = None
    if len(fix.bm.verts):
        body = fix.obj("Body", parent=root)
        obs.append(body)
    phase = node("Phase", root)
    kick = node("Kick", phase)
    rotor = None
    if len(rot.bm.verts):
        rotor = rot.obj("Rotor", parent=kick)
        obs.append(rotor)
    bake_color(obs, part_id, 512)
    anim = P.PART_ANIM.get(part_id, dict(run="z", trigger="kick"))
    # 繞 X 軸轉的（傳動軸）：軸心不在原點，要把 Rotor 的原點搬到軸心上，不然會繞著牆面甩一圈。
    pivot = anim.get("pivot", (0.0, 0.0, 0.27) if anim.get("run") == "x" else (0.0, 0.0, 0.0))
    if rotor is not None and any(pivot):
        for v in rotor.data.vertices:
            v.co = v.co - Vector(pivot)
        rotor.location = pivot
    # run：Rotor 繞指定的軸轉一整圈，2 秒、等速，頭尾相接。
    axis = anim.get("run")
    if rotor is not None and axis:
        idx = "xyz".index(axis)

        def spin(t):
            r = [0.0, 0.0, 0.0]
            r[idx] = tau * t / 2.0
            return {"rot": tuple(r)}
        keyframes(rotor, "run", 2.0, spin)
    # trigger：得分那一下。底座齒輪頓一下（Kick），不轉的部分照零件的風格動（Body）。
    keyframes(kick, "trigger", TRIGGER_LEN, lambda t: {"rot": ((0, 0, 0) if axis != "z" else (0, 0, radians(-9.0) * decay(t, TRIGGER_LEN, 1.5)))})
    if body is not None:
        keyframes(body, "trigger", TRIGGER_LEN, trigger_motion(anim.get("trigger", "kick")))
    bpy.context.scene.frame_set(0)
    export_glb(os.path.join(PARTS_DIR, "%s.glb" % part_id))


def export_simple(name, build, size=256):
    """沒有動畫的小東西（變體標記、木箱）：一個 Body。"""
    fresh_scene()
    mb = MB()
    build(mb)
    body = mb.obj("Body", parent=L.ROOT)
    bake_color([body], name, size)
    export_glb(os.path.join(PARTS_DIR, "%s.glb" % name))


def build_crate(mb):
    """選零件用的木箱：一排三格的淺木盤。原點在底面中心，放在桌上。"""
    mb.use(BL.M["wood"])
    wide, deep, high, t = 6.9, 1.9, 0.42, 0.09
    mb.box((0, 0.03, 0), (wide, 0.06, deep))
    for z in (-deep / 2 + t / 2, deep / 2 - t / 2):
        mb.box((0, high / 2, z), (wide, high, t))
    for x in (-wide / 2 + t / 2, -1.1, 1.1, wide / 2 - t / 2):
        mb.box((x, high / 2, 0), (t, high, deep))
    mb.use(BL.M["steel_room"])
    for x in (-wide / 2 + 0.2, wide / 2 - 0.2):
        for y in (0.12, 0.3):
            mb.rivet((x, y, deep / 2), 0.04, axis=(0, 0, 1))


def main():
    L.init_scene()
    BL.setup_render()
    BL.make_materials()
    BL.M["brass_room"] = BL.M["copper"]
    if "room" in STEPS:
        export_room()
    elif "haze" in STEPS:
        build_room_scene()
        export_haze()
    if "parts" in STEPS:
        only = [a.split("=")[1].split(",") for a in ARGS if a.startswith("--only=")]
        for part_id in (only[0] if only else P.PART_BUILD.keys()):
            export_part(part_id)
    if "extras" in STEPS:
        for badge, build in getattr(P, "BADGE_BUILD", {}).items():
            export_simple("badge_" + badge, build)
        export_simple("crate", build_crate, 512)
    print("export done")


main()
