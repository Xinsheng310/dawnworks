# 蒸汽與火花序列圖：在 Blender 裡逐格算圖，再拼成 4×4 的序列圖。
#
# 重建方式（一次執行就會重算三張序列圖與三張預覽圖）：
#   D:\Blender\blender.exe -b --factory-startup --python art/fx/make_fx.py
#
# 輸出：
#   godot/assets/fx/steam_puff.png   一團蒸汽噴出、散開、消失（播一次）
#   godot/assets/fx/steam_idle.png   細蒸汽往上飄（循環，第 16 格接回第 1 格）
#   godot/assets/fx/sparks.png       琥珀色火花迸開、落下、熄滅（播一次）
#   build/fx_preview/<名稱>_preview.png  貼在深色背景上的預覽圖
#
# 規格：每格 128×128、4×4 共 16 格，由左到右、由上到下，透明背景。
# 風格：先用 64×64 算圖再放大兩倍（最近點），顏色壓成每色 5 位元、透明度分 6 階，
#       畫面最後是 480×270，所以刻意做得粗、塊狀。

import math
import os
import random
import sys

import bmesh
import bpy
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
OUT_DIR = os.path.join(ROOT, "godot", "assets", "fx")
TMP_DIR = os.path.join(ROOT, "build", "fx_tmp")
PREVIEW_DIR = os.path.join(ROOT, "build", "fx_preview")

CELL = 128          # 每格輸出的邊長
PIXEL = 2           # 一個「粗像素」等於幾個輸出像素
RENDER = CELL // PIXEL
COLS = 4
ROWS = 4
FRAMES = COLS * ROWS
ALPHA_STEPS = 6     # 透明度分幾階
SAMPLES = 24


# ---------------------------------------------------------------- 工具 ----

def srgb_to_linear(c):
    return tuple(
        (v / 12.92) if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
        for v in c
    )


def smooth(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3.0 - 2.0 * x)


def lerp(a, b, t):
    return a + (b - a) * t


def lerp3(a, b, t):
    return tuple(lerp(a[i], b[i], t) for i in range(3))


def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = SAMPLES
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.use_denoising = False
    scene.cycles.pixel_filter_type = "BOX"
    scene.cycles.transparent_max_bounces = 64
    scene.cycles.max_bounces = 0
    scene.cycles.seed = 1
    scene.render.film_transparent = True
    scene.render.resolution_x = RENDER
    scene.render.resolution_y = RENDER
    scene.render.resolution_percentage = 100
    scene.render.use_file_extension = True
    try:
        scene.render.image_settings.media_type = "IMAGE"
    except (AttributeError, TypeError):
        pass
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.image_settings.color_depth = "8"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.display_settings.display_device = "sRGB"

    world = bpy.data.worlds.new("World")
    world.use_nodes = True
    bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs[0].default_value = (0, 0, 0, 1)
    scene.world = world

    # 正交鏡頭：畫面涵蓋 x、z ∈ [-1, 1]，+X 往右、+Z 往上
    cam_data = bpy.data.cameras.new("Cam")
    cam_data.type = "ORTHO"
    cam_data.ortho_scale = 2.0
    cam = bpy.data.objects.new("Cam", cam_data)
    cam.location = (0.0, -10.0, 0.0)
    cam.rotation_euler = (math.radians(90.0), 0.0, 0.0)
    scene.collection.objects.link(cam)
    scene.camera = cam
    return scene


def make_blob_mesh(subdivisions):
    """低面數的球（平面著色），蒸汽的每一團都用它。subdivisions 越小越有稜角。"""
    mesh = bpy.data.meshes.new("Blob")
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=subdivisions, radius=1.0)
    bm.to_mesh(mesh)
    bm.free()
    return mesh


def make_shard_mesh():
    """雙錐（沿 X 拉長的菱形），火花用。"""
    mesh = bpy.data.meshes.new("Shard")
    bm = bmesh.new()
    tip_a = bm.verts.new((1.0, 0.0, 0.0))
    tip_b = bm.verts.new((-1.0, 0.0, 0.0))
    ring = [
        bm.verts.new((0.25, 0.0, 1.0)),
        bm.verts.new((0.25, 1.0, 0.0)),
        bm.verts.new((0.25, 0.0, -1.0)),
        bm.verts.new((0.25, -1.0, 0.0)),
    ]
    for i in range(4):
        a = ring[i]
        b = ring[(i + 1) % 4]
        bm.faces.new((tip_a, a, b))
        bm.faces.new((tip_b, b, a))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    return mesh


def make_steam_material():
    """三階的塊狀明暗（依面的法線），顏色乘上物件顏色，透明度用物件的 alpha。"""
    mat = bpy.data.materials.new("FX_Steam")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    mix = nt.nodes.new("ShaderNodeMixShader")
    transparent = nt.nodes.new("ShaderNodeBsdfTransparent")
    emission = nt.nodes.new("ShaderNodeEmission")
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    dot = nt.nodes.new("ShaderNodeVectorMath")
    dot.operation = "DOT_PRODUCT"
    light = (-0.45, -0.55, 0.70)
    length = math.sqrt(sum(v * v for v in light))
    dot.inputs[1].default_value = tuple(v / length for v in light)
    remap = nt.nodes.new("ShaderNodeMapRange")
    remap.inputs["From Min"].default_value = -1.0
    remap.inputs["From Max"].default_value = 1.0
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.interpolation = "CONSTANT"
    elements = ramp.color_ramp.elements
    elements[0].position = 0.0
    elements[0].color = (*srgb_to_linear((0.47, 0.50, 0.55)), 1.0)
    elements[1].position = 0.52
    elements[1].color = (*srgb_to_linear((0.72, 0.74, 0.76)), 1.0)
    top = elements.new(0.78)
    top.color = (*srgb_to_linear((0.95, 0.95, 0.92)), 1.0)
    info = nt.nodes.new("ShaderNodeObjectInfo")
    tint = nt.nodes.new("ShaderNodeMixRGB")
    tint.blend_type = "MULTIPLY"
    tint.inputs["Fac"].default_value = 1.0
    front = nt.nodes.new("ShaderNodeMath")       # 背面不畫，半透明時才不會看到球的內側
    front.operation = "SUBTRACT"
    front.inputs[0].default_value = 1.0
    alpha = nt.nodes.new("ShaderNodeMath")
    alpha.operation = "MULTIPLY"

    nt.links.new(geo.outputs["Normal"], dot.inputs[0])
    nt.links.new(dot.outputs["Value"], remap.inputs["Value"])
    nt.links.new(remap.outputs["Result"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], tint.inputs["Color1"])
    nt.links.new(info.outputs["Color"], tint.inputs["Color2"])
    nt.links.new(tint.outputs["Color"], emission.inputs["Color"])
    nt.links.new(geo.outputs["Backfacing"], front.inputs[1])
    nt.links.new(front.outputs["Value"], alpha.inputs[0])
    nt.links.new(info.outputs["Alpha"], alpha.inputs[1])
    nt.links.new(alpha.outputs["Value"], mix.inputs["Fac"])
    nt.links.new(transparent.outputs["BSDF"], mix.inputs[1])
    nt.links.new(emission.outputs["Emission"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    return mat


def make_spark_material():
    """純發光，顏色與透明度都來自物件顏色。"""
    mat = bpy.data.materials.new("FX_Spark")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    mix = nt.nodes.new("ShaderNodeMixShader")
    transparent = nt.nodes.new("ShaderNodeBsdfTransparent")
    emission = nt.nodes.new("ShaderNodeEmission")
    info = nt.nodes.new("ShaderNodeObjectInfo")
    nt.links.new(info.outputs["Color"], emission.inputs["Color"])
    nt.links.new(info.outputs["Alpha"], mix.inputs["Fac"])
    nt.links.new(transparent.outputs["BSDF"], mix.inputs[1])
    nt.links.new(emission.outputs["Emission"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    return mat


def add_objects(scene, mesh, material, count, prefix):
    mesh.materials.append(material)
    objects = []
    for i in range(count):
        obj = bpy.data.objects.new(f"{prefix}{i:02d}", mesh)
        scene.collection.objects.link(obj)
        objects.append(obj)
    return objects


def place(obj, x, z, y, scale, color, alpha, angle=0.0):
    """scale 可以是數字或 (sx, sy, sz)。看不見的直接隱藏，省算圖時間。"""
    if isinstance(scale, (int, float)):
        scale = (scale, scale, scale)
    visible = alpha > 0.01 and min(scale) > 0.002
    obj.hide_render = not visible
    obj.location = (x, y, z)
    obj.scale = scale if visible else (0.001, 0.001, 0.001)
    obj.rotation_euler = (0.0, -angle, 0.0)
    obj.color = (*srgb_to_linear(color), max(0.0, min(1.0, alpha)))


def render_frame(scene, name, index):
    path = os.path.join(TMP_DIR, f"{name}_{index:02d}.png")
    scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
    image = bpy.data.images.load(path, check_existing=False)
    width, height = image.size
    pixels = np.empty(width * height * 4, dtype=np.float32)
    image.pixels.foreach_get(pixels)
    bpy.data.images.remove(image)
    return pixels.reshape(height, width, 4)[::-1].copy()      # 轉成由上到下


def stylize(frame):
    """壓成粗像素風格：透明度分階、顏色每色 5 位元，再放大成 CELL。"""
    rgb = frame[:, :, :3]
    alpha = frame[:, :, 3]
    alpha = np.round(alpha * ALPHA_STEPS) / ALPHA_STEPS
    rgb = np.round(rgb * 31.0) / 31.0
    rgb = np.where(alpha[:, :, None] > 0.0, rgb, 0.0)
    out = np.concatenate([rgb, alpha[:, :, None]], axis=2)
    out = np.repeat(np.repeat(out, PIXEL, axis=0), PIXEL, axis=1)
    return out.astype(np.float32)


def save_png(path, array):
    """array：由上到下的 (高, 寬, 4) 浮點陣列，值域 0～1（sRGB、非預乘）。"""
    height, width = array.shape[:2]
    image = bpy.data.images.new("out", width, height, alpha=True)
    image.alpha_mode = "STRAIGHT"
    image.pixels.foreach_set(np.ascontiguousarray(array[::-1]).ravel())
    image.filepath_raw = path
    image.file_format = "PNG"
    image.save()
    bpy.data.images.remove(image)


def build_sheet(name, frames):
    sheet = np.zeros((ROWS * CELL, COLS * CELL, 4), dtype=np.float32)
    for index, frame in enumerate(frames):
        row, col = divmod(index, COLS)
        sheet[row * CELL:(row + 1) * CELL, col * CELL:(col + 1) * CELL] = frame
    save_png(os.path.join(OUT_DIR, f"{name}.png"), sheet)

    # 預覽：貼在深色背景上，放大兩倍，畫出格線
    scale = 2
    big = np.repeat(np.repeat(sheet, scale, axis=0), scale, axis=1)
    background = np.empty_like(big[:, :, :3])
    background[:] = (0.075, 0.062, 0.055)
    alpha = big[:, :, 3:4]
    rgb = big[:, :, :3] * alpha + background * (1.0 - alpha)
    step = CELL * scale
    for k in range(1, COLS):
        rgb[:, k * step - 1:k * step + 1] = (0.22, 0.20, 0.18)
    for k in range(1, ROWS):
        rgb[k * step - 1:k * step + 1, :] = (0.22, 0.20, 0.18)
    preview = np.concatenate([rgb, np.ones_like(alpha)], axis=2)
    save_png(os.path.join(PREVIEW_DIR, f"{name}_preview.png"), preview)

    covered = [(f[:, :, 3] > 0).mean() for f in frames]
    print(f"[fx] {name}: 每格不透明像素比例 " + " ".join(f"{c:.2f}" for c in covered))


# ------------------------------------------------------------ 三種特效 ----

def make_steam_puff():
    """噴出點在格子下方中央（x=0、z=-0.7，也就是離格子底邊 15% 的地方），往上呈扇形散開後消失。"""
    name = "steam_puff"
    rng = random.Random(5)
    scene = reset_scene()
    blobs = add_objects(scene, make_blob_mesh(2), make_steam_material(), 18, "Puff")
    origin_z = -0.70
    params = []
    for i in range(len(blobs)):
        # 角度平均分佈在 ±55° 的扇形裡，遠近隨機；太斜的不讓它飛出格子
        angle = math.radians(lerp(-55.0, 55.0, (i + rng.uniform(0.2, 0.8)) / len(blobs)))
        reach = rng.uniform(0.0, 1.0)
        dist = lerp(0.25, 1.0, reach)
        dist = min(dist, 0.62 / max(0.05, abs(math.sin(angle))))
        params.append({
            "dir": (math.sin(angle), math.cos(angle)),
            "dist": dist,
            "radius": lerp(0.36, 0.19, reach) * rng.uniform(0.9, 1.1),
            "depth": rng.uniform(-0.6, 0.6),
            "die_from": rng.uniform(0.30, 0.58),
            "die_to": rng.uniform(0.74, 1.02),
            "shade": rng.uniform(0.88, 1.0),
            "spin": rng.uniform(0.0, 6.28),
        })
    frames = []
    for f in range(FRAMES):
        t = f / FRAMES
        travel = 1.0 - (1.0 - t) ** 3
        fade = 1.0 - 0.7 * smooth((t - 0.40) / 0.60)
        for obj, p in zip(blobs, params):
            x = p["dir"][0] * p["dist"] * travel
            z = origin_z + p["dir"][1] * p["dist"] * travel + 0.15 * t
            grow = lerp(0.50, 1.0, smooth(t / 0.22)) * (1.0 + 0.35 * t)
            die = 1.0 - smooth((t - p["die_from"]) / (p["die_to"] - p["die_from"]))
            shade = p["shade"]
            place(obj, x, z, p["depth"], p["radius"] * grow * die,
                  (shade, shade, shade), fade, angle=p["spin"] + t * 1.5)
        frames.append(stylize(render_frame(scene, name, f)))
    build_sheet(name, frames)


def make_steam_idle():
    """細蒸汽從格子底部中央往上飄。每一團的進度只跟 (格數/16 + 相位) 的小數部分有關，所以頭尾相接。"""
    name = "steam_idle"
    rng = random.Random(23)
    scene = reset_scene()
    count = 16
    blobs = add_objects(scene, make_blob_mesh(1), make_steam_material(), count, "Idle")
    params = []
    for i in range(count):
        params.append({
            "phase": (i + rng.uniform(-0.45, 0.45)) / count,
            "radius": rng.uniform(0.085, 0.140),
            "drift": rng.uniform(-0.10, 0.10),
            "depth": rng.uniform(-0.4, 0.4),
            "shade": rng.uniform(0.86, 1.0),
            "spin": rng.uniform(0.0, 6.28),
        })
    frames = []
    for f in range(FRAMES):
        loop = f / FRAMES
        for obj, p in zip(blobs, params):
            u = (loop + p["phase"]) % 1.0
            z = -0.86 + 1.62 * u
            wave = math.sin(2.0 * math.pi * (1.15 * u - loop))
            x = (0.02 + 0.15 * u) * wave + p["drift"] * u
            envelope = smooth(u / 0.12) * (1.0 - smooth((u - 0.62) / 0.38))
            radius = p["radius"] * (0.55 + 0.95 * u) * envelope
            alpha = 1.0 - 0.75 * smooth((u - 0.35) / 0.65)
            shade = p["shade"]
            place(obj, x, z, p["depth"], radius, (shade, shade, shade), alpha,
                  angle=p["spin"] + u * 2.0)
        frames.append(stylize(render_frame(scene, name, f)))
    build_sheet(name, frames)


def make_sparks():
    """琥珀色火花從格子中心迸開，受阻力與重力落下，由亮黃轉橘再熄滅。"""
    name = "sparks"
    rng = random.Random(37)
    scene = reset_scene()
    shard_mesh = make_shard_mesh()
    material = make_spark_material()
    sparks = add_objects(scene, shard_mesh, material, 22, "Spark")
    flash = add_objects(scene, shard_mesh, material, 8, "Flash")

    hot = (1.00, 0.93, 0.62)
    amber = (1.00, 0.63, 0.12)
    ember = (0.92, 0.36, 0.06)
    drag = 2.4
    gravity = 1.25

    params = []
    for i in range(len(sparks)):
        angle = (i + rng.uniform(-0.4, 0.4)) / len(sparks) * 2.0 * math.pi
        speed = rng.uniform(0.7, 2.2)
        vz = math.sin(angle) * speed + 0.45
        life = rng.uniform(0.55, 1.03)
        if vz < -0.8:       # 往下衝的火花早一點熄滅，免得飛出格子
            life = min(life, 0.78)
        params.append({
            "vx": math.cos(angle) * speed,
            "vz": vz,
            "life": life,
            "width": rng.uniform(0.040, 0.060),
            "depth": rng.uniform(-0.5, 0.5),
        })

    frames = []
    for f in range(FRAMES):
        t = f / FRAMES
        decay = math.exp(-drag * t)
        for obj, p in zip(sparks, params):
            u = t / p["life"]
            x = p["vx"] * (1.0 - decay) / drag
            z = p["vz"] * (1.0 - decay) / drag - 0.5 * gravity * t * t
            vel_x = p["vx"] * decay
            vel_z = p["vz"] * decay - gravity * t
            speed = math.hypot(vel_x, vel_z)
            angle = math.atan2(vel_z, vel_x)
            if u < 0.35:
                color = lerp3(hot, amber, u / 0.35)
            else:
                color = lerp3(amber, ember, min(1.0, (u - 0.35) / 0.55))
            alpha = 1.0 - smooth((u - 0.80) / 0.20)
            width = p["width"] * (1.0 - 0.45 * smooth(u))
            length = width * (1.2 + 2.2 * speed)
            if u >= 1.0:
                alpha = 0.0
            place(obj, x, z, p["depth"], (length, width, width), color, alpha, angle=angle)
        # 中心的閃光：只在前三格，八道光芒快速縮小
        for k, obj in enumerate(flash):
            angle = k / len(flash) * 2.0 * math.pi + 0.2
            burst = 1.0 - smooth(t / 0.19)
            length = (0.34 if k % 2 == 0 else 0.22) * burst
            width = 0.075 * burst
            place(obj, math.cos(angle) * length * 0.55, math.sin(angle) * length * 0.55,
                  0.8, (length, width, width), hot, 1.0 if burst > 0.02 else 0.0, angle=angle)
        frames.append(stylize(render_frame(scene, name, f)))
    build_sheet(name, frames)


def main():
    for folder in (OUT_DIR, TMP_DIR, PREVIEW_DIR):
        os.makedirs(folder, exist_ok=True)
    make_steam_puff()
    make_steam_idle()
    make_sparks()
    print("[fx] 完成")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        traceback.print_exc()
        sys.exit(1)
