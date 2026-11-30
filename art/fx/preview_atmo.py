# 空間感的模擬預覽：不開遊戲，在 Blender 裡照 atmosphere.gd 的位置把每一片霧、光、灰塵和剪影算出來，
# 再疊到一張「還沒加空間感」的遊戲截圖上。
#
# 這是模擬，不是遊戲畫面：位置、大小、顏色、濃度、疊加方式和 atmosphere.gd 相同（直接讀那個檔案的 LAYERS、LEAKS），
# 但剪影只用平塗的顏色、不會被燈照亮，介面（黑邊以外的文字、暗角）也分不出來。調整完還是要在遊戲裡截圖確認。
#
# 用法：
#   D:\Blender\blender.exe -b --factory-startup --python art/fx/preview_atmo.py
#   D:\Blender\blender.exe -b --factory-startup --python art/fx/preview_atmo.py -- --gd <atmosphere.gd> --shots <截圖資料夾> --out <輸出資料夾>
#
# 預設：--gd godot/scripts/atmosphere.gd，--shots build/atmo_work/shots_before，--out build/atmo_preview
# 截圖資料夾裡要有 tools/shot.sh 輸出的 01_title.png、r1_a_placed.png、r6_b_ignite.png、00_dawn_all_segments.png。
#
# 輸出（每個畫面三張）：
#   <名稱>_before.png      原本的遊戲截圖（引擎裡截的）
#   <名稱>_sim_after.png   疊上空間感的模擬圖
#   <名稱>_sim_layers.png  只有空間感、放在黑底上（方便看每一片的形狀和範圍）
# 另外會印出每個畫面「半透明的面疊了幾層」：把每一片的整個面都算進去（不管貼圖那裡是不是全透明），
# 平均幾層就是每一格要多畫幾次整個畫面，是估網頁版負擔用的。

import math
import os
import re
import shutil
import sys

import bpy
import numpy as np
from mathutils import Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []


def arg(name, default):
    return ARGS[ARGS.index(name) + 1] if name in ARGS else default


GD_PATH = arg("--gd", os.path.join(ROOT, "godot", "scripts", "atmosphere.gd"))
SHOT_DIR = arg("--shots", os.path.join(ROOT, "build", "atmo_work", "shots_before"))
OUT_DIR = arg("--out", os.path.join(ROOT, "build", "atmo_preview"))
FX_DIR = os.path.join(ROOT, "godot", "assets", "fx")
ROOM_DIR = os.path.join(ROOT, "godot", "assets", "room")
TMP_DIR = os.path.join(ROOT, "build", "fx_tmp")

VIEW = (640, 360)
TOP_BAR, BOTTOM_BAR = 30, 40                  # hud.gd 的上下黑邊（640×360 裡的像素）
HUD_AMBER = (1.0, 0.6, 0.15)                  # hud.gd 的 AMBER：主畫面的標題字，疊圖時保留
LAMP_RAISE = 0.65                             # world.gd 把吊燈往上移的量
TIME = 12.0                                   # 模擬開場後第幾秒（決定霧飄到哪裡、灰塵播到第幾格）
POSES = {                                     # world.gd 的 POSES
    "game": ((0.0, 2.5, 15.0), (0.0, -0.8, 0.0)),
    "title": ((2.6, 0.4, 8.6), (6.4, 0.9, 2.6)),
    "pick": ((0.0, 0.9, 12.6), (0.0, -4.3, 6.2)),
}
# 檔名、鏡頭、顯示到第幾段鐘塔機構、火力、天亮、要不要畫漏汽
SHOTS = [
    ("game_night", "r1_a_placed.png", "game", 0, 0.15, 0.0, []),
    ("game_ignite", "r6_b_ignite.png", "game", 5, 1.0, 0.0, [0, 2]),
    ("title", "01_title.png", "title", 0, 0.15, 0.0, []),
    ("dawn", "00_dawn_all_segments.png", "game", 8, 0.15, 1.0, [1]),
    ("pick", "r1_c_pick.png", "pick", 1, 0.15, 0.0, []),          # 選零件的鏡頭：確認近景的剪影沒有跑進畫面
]

G2B = Matrix(((1, 0, 0), (0, 0, -1), (0, 1, 0)))      # Godot (x, y, z) → Blender (x, -z, y)


# ---------------------------------------------------------------- 讀 atmosphere.gd ----

def read_gd(path):
    text = open(path, encoding="utf-8").read()
    env = {"Vector3": lambda *a: tuple(a), "Vector2": lambda *a: tuple(a), "Color": lambda *a: tuple(a)}

    def table(name):
        match = re.search(r"^const %s := \[\n(.*?)^\]" % name, text, re.S | re.M)
        return eval("[" + match.group(1) + "]", env)

    def value(name):
        match = re.search(r"^const %s := ([^#\n]+)" % name, text, re.M)
        return eval(match.group(1), env)

    return {
        "layers": table("LAYERS"), "leaks": table("LEAKS"),
        "mist_tile": value("MIST_TILE"), "dust_grid": value("DUST_GRID"),
        "beam": Vector(value("BEAM_DIR")).normalized(), "nozzle": value("LEAK_NOZZLE"),
    }


# ---------------------------------------------------------------- 場景 ----

def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 24
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.use_denoising = False
    scene.cycles.max_bounces = 0
    scene.cycles.transparent_max_bounces = 64
    scene.render.resolution_x, scene.render.resolution_y = VIEW
    scene.render.resolution_percentage = 100
    try:
        scene.render.image_settings.media_type = "IMAGE"
    except (AttributeError, TypeError):
        pass
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.image_settings.color_depth = "16"
    scene.view_settings.view_transform = "Raw"        # 算出來的數字直接當成畫面上的顏色，疊加方式才會和遊戲一樣
    scene.view_settings.look = "None"
    world = bpy.data.worlds.new("World")
    world.use_nodes = True
    next(n for n in world.node_tree.nodes if n.type == "BACKGROUND").inputs[0].default_value = (0, 0, 0, 1)
    scene.world = world
    return scene


def flat_material(name, kind, color=(0, 0, 0)):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    if kind == "holdout":
        shader = nt.nodes.new("ShaderNodeHoldout")
    else:
        shader = nt.nodes.new("ShaderNodeEmission")
        shader.inputs["Color"].default_value = (*color, 1.0)
    nt.links.new(shader.outputs[0], out.inputs["Surface"])
    return mat


def override_material(objects, mat):
    for ob in objects:
        if ob.type != "MESH":
            continue
        if len(ob.material_slots) == 0:
            ob.data.materials.append(mat)
        for slot in ob.material_slots:
            slot.link = "OBJECT"
            slot.material = mat


def import_glb(path):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=path)
    return [ob for ob in bpy.data.objects if ob not in before]


def godot_matrix(basis_columns, origin):
    """Godot 的變換（三個軸和原點）→ Blender 物件的矩陣。"""
    m = Matrix.Identity(4)
    for col, axis in enumerate(basis_columns):
        for row in range(3):
            m[row][col] = axis[row]
    for row in range(3):
        m[row][3] = origin[row]
    c = G2B.to_4x4()
    return c @ m @ c.inverted()


def yaw_basis(yaw, size):
    c, s = math.cos(yaw), math.sin(yaw)
    return (Vector((c, 0, -s)) * size[0], Vector((0, 1, 0)) * size[1], Vector((s, 0, c)))


def quad_mesh():
    mesh = bpy.data.meshes.new("Quad")
    mesh.from_pydata([(-0.5, 0, -0.5), (0.5, 0, -0.5), (0.5, 0, 0.5), (-0.5, 0, 0.5)], [], [(0, 1, 2, 3)])
    uv = mesh.uv_layers.new(name="UVMap")
    for loop, coord in zip(mesh.loops, ((0, 0), (1, 0), (1, 1), (0, 1))):
        uv.data[loop.index].uv = coord
    return mesh


IMAGES = {}


def image(file):
    if file not in IMAGES:
        img = bpy.data.images.load(os.path.join(FX_DIR, file + ".png"))
        img.colorspace_settings.name = "Non-Color"
        IMAGES[file] = img
    return IMAGES[file]


def layer_material(name, file, blend, color, alpha, uv_scale, uv_offset, vertex_color):
    """和 atmosphere.gd 的材質同樣的算法：貼圖的透明度 × 霧片頂點的透明度 × 濃度；add 只加亮，mix 是一般的半透明。"""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    coord = nt.nodes.new("ShaderNodeTexCoord")
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.vector_type = "POINT"
    mapping.inputs["Scale"].default_value = (uv_scale[0], uv_scale[1], 1.0)
    mapping.inputs["Location"].default_value = (uv_offset[0], uv_offset[1], 0.0)
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = image(file)
    tex.interpolation = "Closest"
    tex.extension = "REPEAT"
    nt.links.new(coord.outputs["UV"], mapping.inputs["Vector"])
    nt.links.new(mapping.outputs["Vector"], tex.inputs["Vector"])
    total = nt.nodes.new("ShaderNodeMath")
    total.operation = "MULTIPLY"
    total.inputs[1].default_value = alpha
    nt.links.new(tex.outputs["Alpha"], total.inputs[0])
    strength = total.outputs[0]
    if vertex_color:
        vcol = nt.nodes.new("ShaderNodeVertexColor")
        vcol.layer_name = vertex_color
        both = nt.nodes.new("ShaderNodeMath")
        both.operation = "MULTIPLY"
        nt.links.new(strength, both.inputs[0])
        nt.links.new(vcol.outputs["Alpha"], both.inputs[1])
        strength = both.outputs[0]
    emission = nt.nodes.new("ShaderNodeEmission")
    emission.inputs["Color"].default_value = (*color[:3], 1.0)
    transparent = nt.nodes.new("ShaderNodeBsdfTransparent")
    if blend == "add":
        nt.links.new(strength, emission.inputs["Strength"])
        combine = nt.nodes.new("ShaderNodeAddShader")
        nt.links.new(transparent.outputs[0], combine.inputs[0])
        nt.links.new(emission.outputs[0], combine.inputs[1])
    else:
        combine = nt.nodes.new("ShaderNodeMixShader")
        nt.links.new(strength, combine.inputs["Fac"])
        nt.links.new(transparent.outputs[0], combine.inputs[1])
        nt.links.new(emission.outputs[0], combine.inputs[2])
    nt.links.new(combine.outputs[0], out.inputs["Surface"])
    return mat


def count_material():
    mat = bpy.data.materials.get("Count")
    if mat is None:
        mat = bpy.data.materials.new("Count")
        mat.use_nodes = True
        nt = mat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        emission = nt.nodes.new("ShaderNodeEmission")
        emission.inputs["Strength"].default_value = 1.0 / 32.0
        transparent = nt.nodes.new("ShaderNodeBsdfTransparent")
        combine = nt.nodes.new("ShaderNodeAddShader")
        nt.links.new(transparent.outputs[0], combine.inputs[0])
        nt.links.new(emission.outputs[0], combine.inputs[1])
        nt.links.new(combine.outputs[0], out.inputs["Surface"])
    return mat


def lerp(a, b, t):
    return a + (b - a) * t


def lerp_color(a, b, t):
    return tuple(lerp(a[i], b[i], t) for i in range(3))


def render(scene, path, transparent):
    scene.render.film_transparent = transparent
    scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
    img = bpy.data.images.load(path, check_existing=False)
    img.colorspace_settings.name = "Non-Color"
    width, height = img.size
    pixels = np.empty(width * height * 4, dtype=np.float32)
    img.pixels.foreach_get(pixels)
    bpy.data.images.remove(img)
    return pixels.reshape(height, width, 4)[::-1].copy()


def load_png(path):
    img = bpy.data.images.load(path, check_existing=False)
    img.colorspace_settings.name = "Non-Color"
    width, height = img.size
    pixels = np.empty(width * height * 4, dtype=np.float32)
    img.pixels.foreach_get(pixels)
    bpy.data.images.remove(img)
    return pixels.reshape(height, width, 4)[::-1].copy()


def save_png(path, rgb):
    height, width = rgb.shape[:2]
    out = np.concatenate([np.clip(rgb, 0.0, 1.0), np.ones((height, width, 1), dtype=np.float32)], axis=2)
    img = bpy.data.images.new("out", width, height, alpha=True)
    img.colorspace_settings.name = "Non-Color"
    img.pixels.foreach_set(np.ascontiguousarray(out[::-1]).ravel())
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    bpy.data.images.remove(img)


# ---------------------------------------------------------------- 一個畫面 ----

def build_shot(gd, pose, segments, fire, dawn, leaks):
    scene = reset()
    IMAGES.clear()
    room = import_glb(os.path.join(ROOM_DIR, "room.glb"))
    anchors = {"": Vector((0, 0, 0))}
    for ob in room:
        match = re.match(r"Seg(\d)", ob.name)
        if (match and int(match.group(1)) > segments) or ob.name.startswith("Crate") or ob.name == "ClockNumerals":
            ob.hide_render = True
        if ob.name == "Lamp":
            ob.location.z += LAMP_RAISE
    bpy.context.view_layer.update()
    for ob in room:
        godot_pos = G2B.inverted() @ ob.matrix_world.translation
        if ob.name == "BoilerFire":
            anchors["boiler"] = godot_pos
        elif ob.name == "ClockFace":
            anchors["clock"] = godot_pos
        elif ob.name == "LampBulb":
            anchors["lamp"] = godot_pos
    override_material(room, flat_material("Holdout", "holdout"))

    props = import_glb(os.path.join(ROOM_DIR, "atmo_set.glb"))
    cards = {}
    silhouettes = []
    for ob in props:
        if ob.name.startswith("Card"):
            ob.hide_render = True
            if ob.type == "MESH":
                cards[ob.name] = ob.data
        elif ob.type == "MESH":
            silhouettes.append(ob)
    # 剪影：夜裡幾乎全黑；天亮時用一個平塗的鏽鐵色代替（遊戲裡會被晨光照亮，這裡沒有算燈光）
    night_iron, dawn_iron = (0.012, 0.012, 0.014), (0.36, 0.25, 0.13)
    silhouette_mat = flat_material("Silhouette", "emission", lerp_color(night_iron, dawn_iron, dawn))
    override_material(silhouettes, silhouette_mat)

    eye = Vector(POSES[pose][0])
    look = Vector(POSES[pose][1])
    cam_data = bpy.data.cameras.new("Cam")
    cam_data.sensor_fit = "VERTICAL"
    cam_data.angle_y = math.radians(40.0)
    cam_data.clip_start = 0.3
    cam_data.clip_end = 80.0
    cam = bpy.data.objects.new("Cam", cam_data)
    cam.location = G2B @ eye
    cam.rotation_euler = ((G2B @ look) - (G2B @ eye)).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(cam)
    scene.camera = cam

    tile = gd["mist_tile"]
    grid = gd["dust_grid"]
    quad = quad_mesh()
    adds, mixes = [], []
    for d in gd["layers"]:
        size = d["size"]
        origin = anchors[d.get("anchor", "")] + Vector(d["at"])
        face = d.get("face", "yaw")
        if face == "beam":
            beam = gd["beam"]
            center = origin + beam * size[0] * 0.5
            to_eye = eye - center
            normal = (to_eye - beam * to_eye.dot(beam)).normalized()
            basis = (beam * size[0], normal.cross(beam) * size[1], normal)
            origin = center
        elif face == "spin":
            to_eye = eye - origin
            basis = yaw_basis(math.atan2(to_eye.x, to_eye.z), size)
        else:
            basis = yaw_basis(math.radians(d.get("yaw", 0.0)), size)
        time = TIME + d.get("phase", 0.0)
        if "scroll" in d:
            start = d.get("uv", (0.0, 0.0))
            scale = (size[0] / tile[0], size[1] / tile[1])
            off_u = (start[0] - time * d["scroll"][0] / tile[0]) % 1.0
            off_v = (start[1] + time * d["scroll"][1] / tile[1]) % 1.0
            offset = (off_u, 1.0 - scale[1] - off_v)
        elif "fps" in d:
            cols, rows = int(grid[0]), int(grid[1])
            frame = int(time * d["fps"]) % (cols * rows)
            scale = (1.0 / cols, 1.0 / rows)
            offset = ((frame % cols) / cols, (rows - 1 - frame // cols) / rows)
        else:
            scale, offset = (1.0, 1.0), (0.0, 0.0)
        color = lerp_color(d["night"], d["dawn"], dawn)
        if "fire" in d:
            color = lerp_color(color, d["fire"], fire * (1.0 - 0.6 * dawn))
        alpha = min(1.0, lerp(d["a_night"], d["a_dawn"], dawn) + d.get("a_fire", 0.0) * fire)
        is_card = d["mesh"] != "Quad"
        mesh = cards[d["mesh"]] if is_card else quad
        vertex_color = mesh.color_attributes[0].name if is_card and len(mesh.color_attributes) else ""
        ob = bpy.data.objects.new(d["name"], mesh)
        ob.matrix_world = godot_matrix(basis, origin)
        scene.collection.objects.link(ob)
        ob.data = mesh.copy()
        ob.data.materials.clear()
        ob.data.materials.append(layer_material(d["name"], d["tex"], d["blend"], color, alpha, scale, offset, vertex_color))
        (adds if d["blend"] == "add" else mixes).append(ob)

    # 漏汽：序列圖的第 6 格（噴得最長的時候）
    nozzle = gd["nozzle"]
    for index in leaks:
        d = gd["leaks"][index]
        size = d["size"]
        flipped = d["flip"] == 1
        joint = anchors["boiler"] + Vector(d["at"])
        center = joint + Vector(((-nozzle[0] if flipped else nozzle[0]), nozzle[1], 0.0)) * size * 0.5
        to_eye = eye - center
        basis = yaw_basis(math.atan2(to_eye.x, to_eye.z), (size, size))
        frame, cols, rows = 6, 4, 4
        col, row = frame % cols, frame // cols
        scale = ((-1.0 if flipped else 1.0) / cols, 1.0 / rows)
        offset = ((col + (1 if flipped else 0)) / cols, (rows - 1 - row) / rows)
        tint = lerp_color(lerp_color((0.62, 0.66, 0.74), (1.0, 0.8, 0.58), fire), (1.0, 0.9, 0.7), dawn)
        ob = bpy.data.objects.new("Leak_" + d["name"], quad.copy())
        ob.matrix_world = godot_matrix(basis, center)
        scene.collection.objects.link(ob)
        ob.data.materials.append(layer_material("Leak_" + d["name"], "steam_leak", "mix", tint, 0.9, scale, offset, ""))
        mixes.append(ob)
    return scene, adds, mixes, silhouettes


def simulate(gd, name, shot_file, pose, segments, fire, dawn, leaks):
    scene, adds, mixes, silhouettes = build_shot(gd, pose, segments, fire, dawn, leaks)
    # 第一次：一般半透明的霧、漏汽和剪影（透明背景）
    for ob in adds:
        ob.hide_render = True
    mix_pass = render(scene, os.path.join(TMP_DIR, f"atmo_sim_{name}_mix.png"), True)
    # 第二次：只會加亮的光（黑底）。剪影在這裡當成不發光的遮擋物。
    for ob in adds:
        ob.hide_render = False
    for ob in mixes:
        ob.hide_render = True
    override_material(silhouettes, flat_material("Black", "holdout"))
    add_pass = render(scene, os.path.join(TMP_DIR, f"atmo_sim_{name}_add.png"), False)

    # 第三次：數每個像素被幾片半透明的面蓋到（每一片不管貼圖，整個面都加 1/32）
    for ob in adds + mixes:
        ob.hide_render = False
        ob.data.materials.clear()
        ob.data.materials.append(count_material())
    count_pass = render(scene, os.path.join(TMP_DIR, f"atmo_sim_{name}_count.png"), False)
    stacked = count_pass[TOP_BAR:VIEW[1] - BOTTOM_BAR, :, 0] * 32.0
    print(f"[sim] {name}: 半透明的面平均疊 {float(stacked.mean()):.2f} 層，最多 {float(stacked.max()):.1f} 層，"
          f"疊到 3 層以上的畫面比例 {float((stacked > 2.5).mean()):.2f}")

    shot_path = os.path.join(SHOT_DIR, shot_file)
    if os.path.exists(shot_path):
        full = load_png(shot_path)[:, :, :3]
        factor = full.shape[1] // VIEW[0]
        before = full[::factor, ::factor]
    else:
        print(f"[sim] 找不到 {shot_path}，改用黑底")
        factor = 2
        before = np.zeros((VIEW[1], VIEW[0], 3), dtype=np.float32)
    alpha = mix_pass[:, :, 3:4]
    after = before * (1.0 - alpha) + mix_pass[:, :, :3] * alpha + add_pass[:, :, :3]
    layers = mix_pass[:, :, :3] * alpha + add_pass[:, :, :3]
    # 介面不是 3D 畫面的一部分：上下黑邊和標題的橘色字照原樣留著
    keep = np.zeros((VIEW[1], VIEW[0], 1), dtype=bool)
    keep[:TOP_BAR] = True
    keep[VIEW[1] - BOTTOM_BAR:] = True
    keep |= (np.abs(before - np.array(HUD_AMBER, dtype=np.float32)).max(axis=2, keepdims=True) < 0.06)
    after = np.where(keep, before, after)

    def upscale(a):
        return np.repeat(np.repeat(a, factor, axis=0), factor, axis=1)

    if os.path.exists(shot_path):
        shutil.copyfile(shot_path, os.path.join(OUT_DIR, f"{name}_before.png"))
    save_png(os.path.join(OUT_DIR, f"{name}_sim_after.png"), upscale(after))
    save_png(os.path.join(OUT_DIR, f"{name}_sim_layers.png"), upscale(layers))
    inside = slice(TOP_BAR, VIEW[1] - BOTTOM_BAR)
    change = np.abs(after[inside] - before[inside]).mean()
    print(f"[sim] {name}: 黑邊以外平均每個像素變動 {change * 255:.1f}/255")


def main():
    for folder in (OUT_DIR, TMP_DIR):
        os.makedirs(folder, exist_ok=True)
    gd = read_gd(GD_PATH)
    print(f"[sim] {os.path.basename(GD_PATH)}: {len(gd['layers'])} 片半透明面，{len(gd['leaks'])} 個漏汽點")
    only = arg("--only", "")
    for shot in SHOTS:
        if only and shot[0] not in only.split(","):
            continue
        simulate(gd, *shot)
    print("[sim] 完成")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        traceback.print_exc()
        sys.exit(1)
