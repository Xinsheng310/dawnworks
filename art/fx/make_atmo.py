# 空間感的素材：霧、光錐、月光光束、灰塵、漏汽的貼圖與序列圖，加上遠近景的剪影模型。
# 全部在 Blender 裡算好，遊戲裡的 atmosphere.gd 只負責擺放、逐格播放和平移。
#
# 重建方式（一次執行就會重算全部）：
#   D:\Blender\blender.exe -b --factory-startup --python art/fx/make_atmo.py
#   後面加「-- --no-preview」可以略過最後那兩張機房預覽圖；
#   加「-- --only mist,cone,shaft,dust,leak,set」可以只重算其中幾項（開發時用）。
#
# 輸出：
#   godot/assets/fx/atmo_mist.png    256×128，上下左右都能連續的霧（程式讓它慢慢平移）
#   godot/assets/fx/atmo_cone.png    128×128，頂燈的光錐（體積光算圖，燈在上緣中央）
#   godot/assets/fx/atmo_shaft.png   192×128，穿過鐘面窗格的光束（體積光算圖，窗在左緣）
#   godot/assets/fx/atmo_dust.png    8×4 共 32 格、每格 128×128，飄浮的灰塵（循環）
#   godot/assets/fx/steam_leak.png   4×4 共 16 格、每格 128×128，接頭斜斜噴出的一小股蒸汽（播一次）
#   godot/assets/room/atmo_set.glb   剪影（鐵柱、窗前欄杆、牆上管線、近景的管子與吊鏈、主畫面右下的大齒輪）
#                                    和三種邊緣漸淡的霧片（CardSoft、CardRadial、CardGround）
#   build/atmo_fx_preview/*.png      每張貼圖貼在深色背景上的預覽，以及機房預覽圖
#
# 座標：模型用 Godot 的座標寫（+X 右、+Y 上、+Z 朝玩家），建網格時才轉成 Blender 的 (x, -z, y)。

import math
import os
import random
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import make_fx as fx  # noqa: E402  共用算圖設定、蒸汽材質與粗像素處理

ROOT = fx.ROOT
FX_DIR = fx.OUT_DIR
ROOM_DIR = os.path.join(ROOT, "godot", "assets", "room")
PREVIEW_DIR = os.path.join(ROOT, "build", "atmo_fx_preview")
OUT_GLB = os.path.join(ROOM_DIR, "atmo_set.glb")

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
DO_PREVIEW = "--no-preview" not in ARGS
ONLY = ARGS[ARGS.index("--only") + 1].split(",") if "--only" in ARGS else []     # 例如 --only mist,shaft（開發時用）


# ---------------------------------------------------------------- 工具 ----

def smooth(x):
    return fx.smooth(x)


def np_smooth(x):
    x = np.clip(x, 0.0, 1.0)
    return x * x * (3.0 - 2.0 * x)


def scene_for(width, height, ortho_scale, samples, transparent, raw=False, denoise=False):
    """沿用 make_fx 的算圖設定，再改解析度。raw 為 True 時輸出的數值就是線性亮度。"""
    scene = fx.reset_scene()
    scene.render.resolution_x = width
    scene.render.resolution_y = height
    scene.render.film_transparent = transparent
    scene.cycles.samples = samples
    scene.camera.data.ortho_scale = ortho_scale
    if raw:
        scene.view_settings.view_transform = "Raw"
    if denoise:
        try:
            scene.cycles.use_denoising = True
        except Exception:
            pass
    return scene


def luminance(frame):
    return frame[:, :, 0] * 0.3 + frame[:, :, 1] * 0.5 + frame[:, :, 2] * 0.2


def soften(image, passes=1):
    """3×3 的平均，抹掉體積光算圖殘留的雜點。"""
    for _ in range(passes):
        padded = np.pad(image, 1, mode="edge")
        image = sum(padded[dy:dy + image.shape[0], dx:dx + image.shape[1]]
                    for dy in range(3) for dx in range(3)) / 9.0
    return image


def white_with_alpha(alpha, steps):
    """把一張亮度圖變成「白色＋透明度」的貼圖，透明度分階（粗、塊狀也看得懂）。"""
    alpha = np.clip(alpha, 0.0, 1.0)
    if steps > 0:
        alpha = np.round(alpha * steps) / steps
    out = np.ones(alpha.shape + (4,), dtype=np.float32)
    out[:, :, 3] = alpha
    return out


def save_preview(name, array, scale=2, grid=None):
    """貼在深色背景上的預覽圖。grid 是 (欄, 列) 時畫出格線。"""
    big = np.repeat(np.repeat(array, scale, axis=0), scale, axis=1)
    background = np.empty_like(big[:, :, :3])
    background[:] = (0.075, 0.062, 0.055)
    alpha = big[:, :, 3:4]
    rgb = big[:, :, :3] * alpha + background * (1.0 - alpha)
    if grid is not None:
        cols, rows = grid
        step_x = big.shape[1] // cols
        step_y = big.shape[0] // rows
        for k in range(1, cols):
            rgb[:, k * step_x - 1:k * step_x + 1] = (0.22, 0.20, 0.18)
        for k in range(1, rows):
            rgb[k * step_y - 1:k * step_y + 1, :] = (0.22, 0.20, 0.18)
    fx.save_png(os.path.join(PREVIEW_DIR, f"{name}_preview.png"),
                np.concatenate([rgb, np.ones_like(alpha)], axis=2))


def math_node(nt, operation, a, b=None):
    node = nt.nodes.new("ShaderNodeMath")
    node.operation = operation
    for index, value in enumerate((a, b)):
        if value is None:
            continue
        if isinstance(value, (int, float)):
            node.inputs[index].default_value = value
        else:
            nt.links.new(value, node.inputs[index])
    return node.outputs[0]


def emission_material(name):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    emission = nt.nodes.new("ShaderNodeEmission")
    nt.links.new(emission.outputs["Emission"], out.inputs["Surface"])
    return mat, nt, emission


def volume_material(name, density):
    """均勻的散射體積。回傳 (材質, 節點樹, 散射節點)，要改密度分布時再接節點。"""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    scatter = nt.nodes.new("ShaderNodeVolumeScatter")
    scatter.inputs["Density"].default_value = density
    nt.links.new(scatter.outputs["Volume"], out.inputs["Volume"])
    return mat, nt, scatter


def blocker_material(name, transmission=0.0):
    """擋光用：transmission 是 0 就完全不透光，大於 0 就是髒玻璃，只透過一部分的光。"""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    if transmission <= 0.0:
        shader = nt.nodes.new("ShaderNodeBsdfDiffuse")
        shader.inputs["Color"].default_value = (0, 0, 0, 1)
    else:
        shader = nt.nodes.new("ShaderNodeBsdfTransparent")
        shader.inputs["Color"].default_value = (transmission, transmission, transmission, 1)
    nt.links.new(shader.outputs[0], out.inputs["Surface"])
    return mat


def add_mesh_object(scene, name, verts, faces, material=None):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([tuple(v) for v in verts], [], faces)
    mesh.update()
    if material is not None:
        mesh.materials.append(material)
    obj = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(obj)
    return obj


def add_box(scene, name, lo, hi, material):
    x0, y0, z0 = lo
    x1, y1, z1 = hi
    verts = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
             (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
    faces = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    return add_mesh_object(scene, name, verts, faces, material)


# ------------------------------------------------------------ 霧（可連續） ----

def make_mist():
    """一張上下左右都接得起來的霧。
    做法：把畫面的橫向和縱向各捲成一個圓，拿圓上的座標去取四維雜訊，所以走一圈剛好回到原點。"""
    name = "atmo_mist"
    width, height = 256, 128
    scene = scene_for(width, height, 2.0, 16, False, raw=True)
    mat, nt, emission = emission_material("FX_Mist")
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(geo.outputs["Position"], sep.inputs[0])
    theta = math_node(nt, "MULTIPLY", math_node(nt, "ADD", sep.outputs[0], 1.0), math.pi)        # x ∈ [-1,1] → 0～2π
    phi = math_node(nt, "MULTIPLY", math_node(nt, "ADD", sep.outputs[2], 0.5), 2.0 * math.pi)   # z ∈ [-0.5,0.5] → 0～2π

    def torus_noise(radius_x, radius_y, scale, detail, roughness):
        combine = nt.nodes.new("ShaderNodeCombineXYZ")
        nt.links.new(math_node(nt, "MULTIPLY", math_node(nt, "COSINE", theta), radius_x), combine.inputs[0])
        nt.links.new(math_node(nt, "MULTIPLY", math_node(nt, "SINE", theta), radius_x), combine.inputs[1])
        nt.links.new(math_node(nt, "MULTIPLY", math_node(nt, "COSINE", phi), radius_y), combine.inputs[2])
        noise = nt.nodes.new("ShaderNodeTexNoise")
        noise.noise_dimensions = "4D"
        noise.inputs["Scale"].default_value = scale
        noise.inputs["Detail"].default_value = detail
        noise.inputs["Roughness"].default_value = roughness
        nt.links.new(combine.outputs[0], noise.inputs["Vector"])
        nt.links.new(math_node(nt, "MULTIPLY", math_node(nt, "SINE", phi), radius_y), noise.inputs["W"])
        return noise.outputs[0]

    # 大團的形狀（橫向拉長，看起來像被風吹著走），再疊一層小的碎邊
    big = torus_noise(0.62, 0.50, 1.0, 1.5, 0.45)
    small = torus_noise(1.9, 1.3, 1.0, 3.0, 0.6)
    mixed = math_node(nt, "ADD", math_node(nt, "MULTIPLY", big, 0.78), math_node(nt, "MULTIPLY", small, 0.22))
    remap = nt.nodes.new("ShaderNodeMapRange")
    remap.interpolation_type = "SMOOTHSTEP"
    remap.inputs["From Min"].default_value = 0.36
    remap.inputs["From Max"].default_value = 0.74
    nt.links.new(mixed, remap.inputs["Value"])
    nt.links.new(remap.outputs["Result"], emission.inputs["Strength"])

    add_mesh_object(scene, "MistPlane", [(-1, 0, -0.5), (1, 0, -0.5), (1, 0, 0.5), (-1, 0, 0.5)], [(0, 1, 2, 3)], mat)
    frame = fx.render_frame(scene, name, 0)
    alpha = luminance(frame)
    out = white_with_alpha(alpha, 12)
    fx.save_png(os.path.join(FX_DIR, f"{name}.png"), out)
    save_preview(name, np.tile(out, (2, 2, 1)), scale=1)      # 2×2 重複鋪排，接縫有問題會看得到
    print(f"[atmo] {name}: 平均透明度 {out[:, :, 3].mean():.2f}，全空的比例 {(out[:, :, 3] == 0).mean():.2f}")


# ------------------------------------------------------------ 頂燈的光錐 ----

def make_cone():
    """聚光燈照在有霧的空氣裡，從側面看到的光錐。燈在畫面上緣中央往下照。"""
    name = "atmo_cone"
    size = 128
    scene = scene_for(size, size, 2.0, 512, False, raw=True, denoise=True)
    mat, _nt, _scatter = volume_material("FX_Air", 0.35)
    add_box(scene, "Air", (-2, -2, -2), (2, 2, 2), mat)
    light_data = bpy.data.lights.new("Lamp", "SPOT")
    light_data.energy = 60.0
    light_data.spot_size = math.radians(64.0)
    light_data.spot_blend = 0.85
    light_data.shadow_soft_size = 0.05
    light = bpy.data.objects.new("Lamp", light_data)
    light.location = (0.0, 0.0, 0.93)
    light.visible_camera = False
    scene.collection.objects.link(light)

    frame = fx.render_frame(scene, name, 0)
    lum = soften(luminance(frame), 2)
    rows = np.linspace(1.0, -1.0, size)[:, None]             # 由上到下
    cols = np.linspace(-1.0, 1.0, size)[None, :]
    # 離燈 0.35 的地方當作「全亮」，更近的地方會爆掉所以壓平；再往下照距離自然變暗
    ref_row = int(round((1.0 - (0.93 - 0.35)) / 2.0 * (size - 1)))
    alpha = np.clip(lum / max(float(lum[ref_row, size // 2]), 1e-4), 0.0, 1.0) ** 0.8
    # 邊緣和底部一定要淡到 0，貼在遊戲裡才不會看到方框
    alpha = np.clip((alpha - 0.03) / 0.97, 0.0, 1.0)
    alpha *= np_smooth((rows + 1.0) / 1.1) * np_smooth((1.0 - np.abs(cols)) / 0.3)
    out = white_with_alpha(alpha, 24)
    fx.save_png(os.path.join(FX_DIR, f"{name}.png"), out)
    save_preview(name, out)
    print(f"[atmo] {name}: 平均透明度 {out[:, :, 3].mean():.2f}")


# ------------------------------------------------------------ 月光光束 ----

SHAFT_WINDOW = 0.62


def make_shaft():
    """平行光穿過鐘面（輪圈、十二根輻條、有髒有乾淨的玻璃格、指針）照進有霧的空氣，從側面看到的光束。
    窗在畫面左緣，光往右走，稍微發散，靠窗的四分之一慢慢亮起來，之後越遠越淡。窗的半徑（2.75 單位）是畫面半高的 SHAFT_WINDOW 倍。"""
    name = "atmo_shaft"
    width, height = 192, 128
    scene = scene_for(width, height, 3.0, 768, False, raw=True, denoise=True)
    rng = random.Random(11)
    k = SHAFT_WINDOW / 2.75         # 遊戲裡的 1 單位在這裡是多長
    wall_x = -1.44

    # 有霧的空氣：越往右越稀薄
    mat, nt, scatter = volume_material("FX_Air", 0.5)
    coord = nt.nodes.new("ShaderNodeNewGeometry")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(coord.outputs["Position"], sep.inputs[0])
    fade = nt.nodes.new("ShaderNodeMapRange")
    fade.inputs["From Min"].default_value = wall_x
    fade.inputs["From Max"].default_value = 1.45
    fade.inputs["To Min"].default_value = 0.55
    fade.inputs["To Max"].default_value = 0.0
    nt.links.new(sep.outputs[0], fade.inputs["Value"])
    wisps = nt.nodes.new("ShaderNodeTexNoise")                # 空氣裡的霧有濃有淡，光束才不會像一塊板子
    wisps.inputs["Scale"].default_value = 1.7
    wisps.inputs["Detail"].default_value = 2.0
    nt.links.new(coord.outputs["Position"], wisps.inputs["Vector"])
    uneven = math_node(nt, "ADD", math_node(nt, "MULTIPLY", wisps.outputs[0], 1.5), 0.25)
    nt.links.new(math_node(nt, "MULTIPLY", fade.outputs["Result"], uneven), scatter.inputs["Density"])
    add_box(scene, "Air", (wall_x + 0.01, -1.2, -1.2), (1.6, 1.2, 1.2), mat)

    moon_data = bpy.data.lights.new("Moon", "POINT")          # 放在窗外遠處，光線穿過窗後稍微發散
    moon_data.energy = 9000.0
    moon_data.shadow_soft_size = 0.5
    moon = bpy.data.objects.new("Moon", moon_data)
    moon.location = (wall_x - 8.5, 0.0, 0.0)
    moon.visible_camera = False
    scene.collection.objects.link(moon)

    opaque = blocker_material("Blocker")

    def gobo(obj_name, verts2d, faces, material):
        """verts2d 是窗面上的 (y, z)。這些擋光片只投影，不讓鏡頭看到。"""
        obj = add_mesh_object(scene, obj_name, [(wall_x, y, z) for (y, z) in verts2d], faces, material)
        obj.visible_camera = False
        return obj

    def ring_sector(r0, r1, a0, a1, steps=3):
        verts, faces = [], []
        for i in range(steps + 1):
            a = a0 + (a1 - a0) * i / steps
            verts.append((r0 * math.cos(a), r0 * math.sin(a)))
            verts.append((r1 * math.cos(a), r1 * math.sin(a)))
        for i in range(steps):
            faces.append((2 * i, 2 * i + 1, 2 * i + 3, 2 * i + 2))
        return verts, faces

    def bar(p0, p1, half_width):
        dx, dy = p1[0] - p0[0], p1[1] - p0[1]
        length = math.hypot(dx, dy)
        nx, ny = -dy / length * half_width, dx / length * half_width
        return ([(p0[0] + nx, p0[1] + ny), (p0[0] - nx, p0[1] - ny), (p1[0] - nx, p1[1] - ny), (p1[0] + nx, p1[1] + ny)],
                [(0, 1, 2, 3)])

    # 牆（窗洞以外全部擋住）、鐘面外圈、內圈、輪轂
    gobo("Wall", *ring_sector(2.75 * k, 6.0, 0.0, math.tau, 24), opaque)
    gobo("Rim", *ring_sector(2.42 * k, 2.60 * k, 0.0, math.tau, 24), opaque)
    gobo("Inner", *ring_sector(1.48 * k, 1.66 * k, 0.0, math.tau, 24), opaque)
    gobo("Hub", *ring_sector(0.0, 0.30 * k, 0.0, math.tau, 12), opaque)
    # 十二根輻條（比模型上的粗一點，影子才看得到）、兩根指針（十點十分左右）
    for i in range(12):
        a = math.tau * i / 12
        gobo(f"Spoke{i}", *bar((0.24 * k * math.cos(a), 0.24 * k * math.sin(a)),
                               (2.5 * k * math.cos(a), 2.5 * k * math.sin(a)), 0.085 * k), opaque)
    for index, (angle_deg, length, half) in enumerate(((118.0, 1.5, 0.16), (35.0, 2.35, 0.11))):
        a = math.radians(angle_deg)
        gobo(f"Hand{index}", *bar((-0.4 * k * math.cos(a), -0.4 * k * math.sin(a)),
                                  (length * k * math.cos(a), length * k * math.sin(a)), half * k), opaque)
    # 玻璃格：每一格髒的程度不同，透過的光就不一樣多，才會分成一道一道的
    for band, (r0, r1) in enumerate(((0.30, 1.48), (1.66, 2.42), (2.60, 2.75))):
        for i in range(12):
            dirt = rng.choice((0.03, 0.08, 0.2, 0.45, 0.8, 1.0, 1.0))
            if dirt >= 1.0:
                continue
            a0 = math.tau * i / 12
            gobo(f"Pane{band}_{i}", *ring_sector(r0 * k, r1 * k, a0, a0 + math.tau / 12, 3),
                 blocker_material(f"Dirt{band}_{i}", dirt))

    frame = fx.render_frame(scene, name, 0)
    lum = soften(luminance(frame), 1)
    cols = np.linspace(-1.5, 1.5, width)[None, :]
    rows = np.linspace(1.0, -1.0, height)[:, None]
    alpha = np.clip(lum / max(float(np.percentile(lum, 99.0)), 1e-4), 0.0, 1.0) ** 0.9
    alpha = np.clip((alpha - 0.03) / 0.97, 0.0, 1.0)
    alpha *= np_smooth((1.5 - cols) / 2.0)                    # 往右一路淡出
    alpha *= np_smooth((cols + 1.5) / 0.75)                   # 靠窗的那一端慢慢亮起來：光束是一片平面，一開始就全亮會看到一條硬邊
    half_width = SHAFT_WINDOW * (1.0 + (cols - wall_x) / 8.5)   # 光束越遠越寬
    alpha *= np_smooth((half_width - np.abs(rows)) / 0.3)      # 上下兩邊往內淡出，才不會像一片玻璃板
    alpha *= np_smooth((1.0 - np.abs(rows)) / 0.12)
    out = white_with_alpha(alpha, 32)
    fx.save_png(os.path.join(FX_DIR, f"{name}.png"), out)
    save_preview(name, out)
    print(f"[atmo] {name}: 平均透明度 {out[:, :, 3].mean():.2f}")


# ------------------------------------------------------------ 灰塵 ----

DUST_COLS = 8
DUST_ROWS = 4
DUST_CELL = 128


def make_dust():
    """飄在光裡的灰塵。每一粒的進度只跟 (格數/32 + 相位) 的小數部分有關，淡入、飄一小段、淡出，所以頭尾相接。
    粒子集中在格子中間，靠邊的很少，貼在遊戲裡才不會看到方框。"""
    name = "atmo_dust"
    frames_total = DUST_COLS * DUST_ROWS
    rng = random.Random(41)
    scene = scene_for(DUST_CELL, DUST_CELL, 2.0, 24, True)
    motes = fx.add_objects(scene, fx.make_blob_mesh(1), fx.make_spark_material(), 54, "Mote")
    texel = 2.0 / DUST_CELL
    params = []
    for i in range(len(motes)):
        radius = rng.uniform(0.0, 1.0) ** 0.7 * 0.86
        angle = rng.uniform(0.0, math.tau)
        big = rng.random() < 0.18                              # 少數離鏡頭近的：大一點、淡一點
        params.append({
            "x": radius * math.cos(angle),
            "z": radius * math.sin(angle) * 0.95,
            "phase": (i + rng.uniform(0.0, 1.0)) / len(motes) * 7.0 % 1.0,
            "drift_x": rng.uniform(-0.10, 0.10),
            "drift_z": rng.uniform(-0.16, 0.03),              # 大多慢慢往下沉
            "sway": rng.uniform(0.01, 0.035),
            "sway_turns": rng.choice((1, 1, 2)),
            "sway_phase": rng.uniform(0.0, math.tau),
            "size": texel * (rng.uniform(1.0, 1.35) if big else rng.uniform(0.55, 0.85)),
            "alpha": rng.uniform(0.35, 0.6) if big else rng.uniform(0.6, 1.0),
            "twinkle": rng.choice((1, 2, 3)),
            "twinkle_phase": rng.uniform(0.0, math.tau),
            "depth": rng.uniform(-0.5, 0.5),
        })
    frames = []
    for f in range(frames_total):
        loop = f / frames_total
        for obj, p in zip(motes, params):
            u = (loop + p["phase"]) % 1.0
            envelope = smooth(u / 0.22) * (1.0 - smooth((u - 0.72) / 0.28))
            sway = p["sway"] * math.sin(math.tau * p["sway_turns"] * u + p["sway_phase"])
            x = p["x"] + p["drift_x"] * (u - 0.5) + sway
            z = p["z"] + p["drift_z"] * (u - 0.5)
            twinkle = 0.72 + 0.28 * math.sin(math.tau * p["twinkle"] * loop + p["twinkle_phase"])
            fx.place(obj, x, z, p["depth"], p["size"], (1.0, 1.0, 1.0), p["alpha"] * envelope * twinkle)
        frame = fx.render_frame(scene, name, f)
        alpha = np.round(np.clip(frame[:, :, 3] * 1.6, 0.0, 1.0) * 6.0) / 6.0
        rgb = np.repeat((alpha[:, :, None] > 0.0).astype(np.float32), 3, axis=2)      # 白色，顏色由程式染
        frames.append(np.concatenate([rgb, alpha[:, :, None]], axis=2).astype(np.float32))
    sheet = np.zeros((DUST_ROWS * DUST_CELL, DUST_COLS * DUST_CELL, 4), dtype=np.float32)
    for index, frame in enumerate(frames):
        row, col = divmod(index, DUST_COLS)
        sheet[row * DUST_CELL:(row + 1) * DUST_CELL, col * DUST_CELL:(col + 1) * DUST_CELL] = frame
    fx.save_png(os.path.join(FX_DIR, f"{name}.png"), sheet)
    save_preview(name, sheet, scale=1, grid=(DUST_COLS, DUST_ROWS))
    counts = [int((f[:, :, 3] > 0).sum()) for f in frames]
    print(f"[atmo] {name}: 每格有顏色的像素數 {min(counts)}～{max(counts)}")


# ------------------------------------------------------------ 漏汽 ----

def make_steam_leak():
    """接頭漏汽：從格子左下角（x=-0.72、z=-0.62）斜斜往右上噴一小股，噴完往上飄散。
    前半段一直有新的蒸汽噴出來，後半段停掉，剩下的慢慢散掉。格式和 steam_puff 一樣（4×4、每格 128）。"""
    name = "steam_leak"
    rng = random.Random(19)
    scene = fx.reset_scene()
    blobs = fx.add_objects(scene, fx.make_blob_mesh(1), fx.make_steam_material(), 22, "Leak")
    origin = (-0.72, -0.62)
    aim = math.radians(30.0)
    direction = (math.cos(aim), math.sin(aim))
    normal = (-direction[1], direction[0])
    params = []
    for i in range(len(blobs)):
        life = rng.uniform(0.40, 0.56)
        birth = min(0.42 * (i + rng.uniform(0.0, 0.9)) / len(blobs), 0.97 - life)
        params.append({
            "birth": birth,
            "life": life,
            "reach": rng.uniform(0.80, 1.38),
            "spread": rng.uniform(-0.20, 0.20),
            "lift": rng.uniform(0.22, 0.40),
            "radius": rng.uniform(0.85, 1.15),
            "depth": rng.uniform(-0.5, 0.5),
            "shade": rng.uniform(0.86, 1.0),
            "spin": rng.uniform(0.0, 6.28),
        })
    frames = []
    for f in range(fx.FRAMES):
        t = f / fx.FRAMES
        for obj, p in zip(blobs, params):
            age = (t - p["birth"]) / p["life"]
            if age < 0.0 or age >= 1.0:
                fx.place(obj, 0.0, 0.0, 0.0, 0.0, (1, 1, 1), 0.0)
                continue
            along = p["reach"] * (1.0 - (1.0 - age) ** 2.2)
            side = p["spread"] * age ** 1.2
            x = origin[0] + direction[0] * along + normal[0] * side
            z = origin[1] + direction[1] * along + normal[1] * side + p["lift"] * age * age
            radius = fx.lerp(0.045, 0.19, age ** 0.7) * p["radius"] * (1.0 - smooth((age - 0.62) / 0.38))
            alpha = 1.0 - 0.75 * smooth((age - 0.3) / 0.7)
            shade = p["shade"]
            fx.place(obj, x, z, p["depth"], radius, (shade, shade, shade), alpha, angle=p["spin"] + age * 2.0)
        frames.append(fx.stylize(fx.render_frame(scene, name, f)))
    fx.build_sheet(name, frames)


# ------------------------------------------------------------ 模型 ----

SIDE_DEG = 35.0                                   # 右牆的角度（和 art/room/build_room.py 一致）
DIRX, DIRZ = math.cos(math.radians(SIDE_DEG)), math.sin(math.radians(SIDE_DEG))
NRMX, NRMZ = -math.sin(math.radians(SIDE_DEG)), math.cos(math.radians(SIDE_DEG))

PREVIEW_COLORS = {
    "M_Iron": (0.10, 0.09, 0.085),
    "M_Rust": (0.30, 0.13, 0.06),
    "M_Dark": (0.012, 0.012, 0.016),
    "FX_Card": (0.5, 0.6, 0.8),
}


def side_to_world(t, y, zl):
    """右牆座標（t 沿牆、y 高度、zl 離牆距離）轉成 Godot 的世界座標。"""
    return (6.0 + t * DIRX + zl * NRMX, y, t * DIRZ + zl * NRMZ)


def g2b(p):
    return (p[0], -p[2], p[1])


class Solid:
    """用 Godot 座標堆出來的一堆方塊和圓柱，最後變成一個物件。"""

    def __init__(self):
        self.verts = []
        self.faces = []
        self.mats = []

    def _add(self, pts, faces, mat):
        base = len(self.verts)
        self.verts.extend(Vector(p) for p in pts)
        for face in faces:
            self.faces.append(tuple(base + i for i in face))
            self.mats.append(mat)

    def box(self, center, size, mat, axes=None):
        c = Vector(center)
        ax = [Vector(a).normalized() for a in axes] if axes else [Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1))]
        h = [s / 2.0 for s in size]
        pts = [c + ax[0] * sx * h[0] + ax[1] * sy * h[1] + ax[2] * sz * h[2]
               for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)]
        self._add(pts, [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)], mat)

    def cyl(self, p0, p1, radius, mat, n=8, radius1=None):
        p0, p1 = Vector(p0), Vector(p1)
        axis = (p1 - p0).normalized()
        ref = Vector((0, 0, 1)) if abs(axis.z) < 0.9 else Vector((1, 0, 0))
        a = axis.cross(ref).normalized()
        b = axis.cross(a)
        r1 = radius if radius1 is None else radius1
        pts = []
        for (p, r) in ((p0, radius), (p1, r1)):
            for i in range(n):
                ang = math.tau * (i + 0.5) / n
                pts.append(p + (a * math.cos(ang) + b * math.sin(ang)) * r)
        faces = [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)]
        faces.append(tuple(range(n - 1, -1, -1)))
        faces.append(tuple(range(n, 2 * n)))
        self._add(pts, faces, mat)

    def wheel(self, center, right, up, radius, rim, thick, mat, segments=16, spokes=6, spoke_width=0.2, teeth=0):
        """立著的輪子：外圈一段一段的方塊、輻條、輪轂，teeth 大於 0 就在外圈加齒。"""
        c, right, up = Vector(center), Vector(right).normalized(), Vector(up).normalized()
        normal = right.cross(up)
        mid = radius - rim / 2.0
        seg_len = math.tau * mid / segments * 1.12
        for i in range(segments):
            a = math.tau * i / segments
            radial = right * math.cos(a) + up * math.sin(a)
            tangent = up * math.cos(a) - right * math.sin(a)
            self.box(c + radial * mid, (rim, seg_len, thick), mat, (radial, tangent, normal))
        for i in range(spokes):
            a = math.tau * i / spokes + 0.3
            radial = right * math.cos(a) + up * math.sin(a)
            tangent = up * math.cos(a) - right * math.sin(a)
            self.box(c + radial * (mid / 2.0), (mid, spoke_width, thick * 0.7), mat, (radial, tangent, normal))
        for i in range(teeth):
            a = math.tau * (i + 0.5) / teeth
            radial = right * math.cos(a) + up * math.sin(a)
            tangent = up * math.cos(a) - right * math.sin(a)
            self.box(c + radial * (radius + rim * 0.3), (rim * 0.8, math.tau * radius / teeth * 0.5, thick), mat,
                     (radial, tangent, normal))
        self.cyl(c - normal * thick * 0.6, c + normal * thick * 0.6, radius * 0.2, mat, n=8)


MATERIALS = {}


def material(name):
    if name not in MATERIALS:
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        bsdf.inputs["Base Color"].default_value = (*PREVIEW_COLORS[name], 1.0)
        bsdf.inputs["Roughness"].default_value = 0.9
        MATERIALS[name] = mat
    return MATERIALS[name]


def solid_object(scene, name, solid):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([g2b(v) for v in solid.verts], [], solid.faces)
    names = sorted(set(solid.mats))
    for mat_name in names:
        mesh.materials.append(material(mat_name))
    for poly, mat_name in zip(mesh.polygons, solid.mats):
        poly.material_index = names.index(mat_name)
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(obj)
    return obj


def card_object(scene, name, mask, cols=12, rows=8, parent=None):
    """1×1 的霧片（在 Godot 裡是 XY 平面、面向 +Z、中心在原點），頂點顏色的透明度照 mask(u, v) 漸淡。
    v=0 是下緣。貼圖座標 0～1。程式拿它的網格去用，放大、擺位置、換材質。"""
    verts, faces, alphas, uvs = [], [], [], []
    for j in range(rows + 1):
        for i in range(cols + 1):
            u, v = i / cols, j / rows
            verts.append(g2b((u - 0.5, v - 0.5, 0.0)))
            alphas.append(max(0.0, min(1.0, mask(u, v))))
            uvs.append((u, v))
    for j in range(rows):
        for i in range(cols):
            a = j * (cols + 1) + i
            faces.append((a, a + 1, a + cols + 2, a + cols + 1))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.materials.append(material("FX_Card"))
    uv_layer = mesh.uv_layers.new(name="UVMap")
    color = mesh.color_attributes.new(name="Color", type="FLOAT_COLOR", domain="CORNER")
    for loop in mesh.loops:
        uv_layer.data[loop.index].uv = uvs[loop.vertex_index]
        color.data[loop.index].color = (1.0, 1.0, 1.0, alphas[loop.vertex_index])
    mesh.color_attributes.active_color = color
    mesh.color_attributes.render_color_index = 0
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    obj.parent = parent
    scene.collection.objects.link(obj)
    return obj


def build_set():
    scene = fx.reset_scene()
    MATERIALS.clear()
    iron, rust = "M_Iron", "M_Rust"

    # --- 牆角的鐵柱：盤面那面牆和右牆交界的地方，夜裡是鐘面藍光前面的一道黑邊 ---
    s = Solid()
    s.box((6.17, 0.0, 0.16), (0.3, 24.0, 0.32), iron)
    for y in (-2.6, 0.3, 3.1, 5.6):
        s.box((6.17, y, 0.19), (0.44, 0.14, 0.4), rust)
    solid_object(scene, "AtmoColumn", s)

    # --- 窗前的欄杆：鎖在右牆上，離牆 1 單位，擋在鐘面下緣前面 ---
    s = Solid()
    for y in (-1.15, -0.5):
        s.cyl(side_to_world(0.75, y, 1.0), side_to_world(6.4, y, 1.0), 0.065, iron, n=6)
    for t in (0.9, 2.65, 4.4, 6.15):
        s.cyl(side_to_world(t, -1.95, 1.0), side_to_world(t, -0.4, 1.0), 0.075, iron, n=6)
        s.cyl(side_to_world(t, -1.9, 1.0), side_to_world(t, -1.9, 0.0), 0.06, iron, n=6)
        s.box(side_to_world(t, -0.36, 1.0), (0.2, 0.1, 0.2), rust)
    solid_object(scene, "AtmoRail", s)

    # --- 鍋爐上方牆上的蒸汽管：從左邊畫面外接到煙管，兩個法蘭是漏汽的位置 ---
    s = Solid()
    s.cyl((-11.0, 2.62, 0.5), (-7.45, 2.62, 0.62), 0.17, rust, n=8)
    for x in (-9.75, -8.05):
        s.cyl((x - 0.07, 2.62, 0.5 + (x + 11.0) * 0.034), (x + 0.07, 2.62, 0.5 + (x + 11.0) * 0.034), 0.27, iron, n=8)
    for x in (-10.4, -8.7):                                     # 管夾
        s.box((x, 2.62, 0.28), (0.14, 0.5, 0.56), iron)
    solid_object(scene, "AtmoPipes", s)

    # --- 近景（在鏡頭和盤面中間，貼著畫面左右兩邊）：左邊兩根管子和一個閥門手輪，右上角垂下來的吊鏈和小鉤子 ---
    # 在 640×360 的畫面上：管子大約佔最左邊 22 像素，吊鏈在右緣往內 15 像素、垂到畫面三分之一高。
    s = Solid()
    s.cyl((-4.3, -8.0, 8.8), (-4.3, 9.0, 8.8), 0.16, rust, n=8)
    s.cyl((-4.05, -8.0, 8.5), (-4.05, 9.0, 8.5), 0.1, iron, n=8)
    for y in (3.3, 0.6):
        s.cyl((-4.05, y - 0.045, 8.5), (-4.05, y + 0.045, 8.5), 0.17, iron, n=8)
    s.box((-4.05, 2.4, 8.5), (0.26, 0.3, 0.26), iron)                                # 閥體
    s.cyl((-4.05, 2.4, 8.5), (-4.05, 2.4, 8.8), 0.03, iron, n=6)                     # 閥桿朝鏡頭
    s.wheel((-3.93, 2.4, 8.8), (1, 0, 0), (0, 1, 0), 0.2, 0.045, 0.035, iron, segments=10, spokes=4, spoke_width=0.03)
    link_y = 9.0
    k = 0
    while link_y > 2.2:                                                               # 吊鏈：一環正、一環側
        size = (0.07, 0.16, 0.02) if k % 2 == 0 else (0.02, 0.16, 0.07)
        s.box((4.0, link_y, 8.5), size, iron)
        link_y -= 0.128
        k += 1
    s.box((4.0, 2.1, 8.5), (0.045, 0.2, 0.045), iron)                                # 小鉤子
    s.box((3.95, 2.0, 8.5), (0.14, 0.045, 0.045), iron)
    s.box((3.9, 2.045, 8.5), (0.045, 0.12, 0.045), iron)
    solid_object(scene, "AtmoFore", s)

    # --- 主畫面右下角的大齒輪：只有主畫面的鏡頭看得到，遊戲鏡頭的視野在它左邊 ---
    s = Solid()
    center = Vector((7.6, -0.95, 6.4))
    toward = Vector((2.6 - center.x, 0.0, 8.6 - center.z)).normalized()             # 朝主畫面鏡頭
    right = Vector((0, 1, 0)).cross(toward)
    s.wheel(center, right, (0, 1, 0), 1.62, 0.3, 0.2, iron, segments=16, spokes=6, spoke_width=0.22, teeth=14)
    s.cyl(center - toward * 1.2, center + toward * 0.5, 0.14, iron, n=6)             # 輪軸
    solid_object(scene, "AtmoTitleGear", s)

    # --- 霧片：三種邊緣漸淡的方式 ---
    cards = bpy.data.objects.new("Cards", None)
    scene.collection.objects.link(cards)

    def soft(u, v):
        return smooth(min(u, 1.0 - u) / 0.32) * smooth(min(v, 1.0 - v) / 0.36)

    def radial(u, v):
        return 1.0 - smooth((math.hypot(u - 0.5, v - 0.5) * 2.0 - 0.08) / 0.92)

    def ground(u, v):                         # 貼著桌面：下面濃、往上淡掉，左右也淡掉
        return smooth(min(u, 1.0 - u) / 0.28) * (1.0 - smooth(v / 0.95)) ** 1.3

    card_object(scene, "CardSoft", soft, parent=cards)
    card_object(scene, "CardRadial", radial, cols=12, rows=12, parent=cards)
    card_object(scene, "CardGround", ground, parent=cards)

    os.makedirs(ROOM_DIR, exist_ok=True)
    bpy.ops.object.select_all(action="DESELECT")
    bpy.ops.export_scene.gltf(
        filepath=OUT_GLB, export_format="GLB", export_yup=True, export_apply=False,
        export_texcoords=True, export_normals=True, export_materials="EXPORT",
        export_cameras=False, export_lights=False, export_extras=False, export_animations=False,
        export_vertex_color="ACTIVE", export_active_vertex_color_when_no_material=True,
        export_all_vertex_colors=False, use_selection=False,
    )
    tris = sum(sum(len(p.vertices) - 2 for p in ob.data.polygons) for ob in scene.objects if ob.type == "MESH")
    print(f"[atmo] atmo_set.glb: {tris} 個三角形")
    return scene


# ------------------------------------------------------------ 機房預覽 ----

def render_set_preview(scene):
    """把機房（room.glb，全部機構都顯示）和剪影放在一起，用遊戲鏡頭和主畫面鏡頭各算一張，檢查位置有沒有擋到東西。
    這裡只看形狀和位置（平光、霧片用線框的顏色），真正的樣子要看遊戲裡的截圖。"""
    room_path = os.path.join(ROOM_DIR, "room.glb")
    if os.path.exists(room_path):
        bpy.ops.import_scene.gltf(filepath=room_path)
    for ob in list(scene.objects):
        if ob.name.startswith("Card") or ob.name.startswith("Crate"):
            ob.hide_render = True
    scene.render.film_transparent = False
    scene.render.resolution_x = 640
    scene.render.resolution_y = 360
    scene.cycles.samples = 24
    scene.cycles.max_bounces = 2
    scene.view_settings.view_transform = "Standard"
    scene.world.node_tree.nodes["Background"].inputs[0].default_value = (0.35, 0.4, 0.5, 1)
    scene.world.node_tree.nodes["Background"].inputs[1].default_value = 1.0
    sun_data = bpy.data.lights.new("PreviewSun", "SUN")
    sun_data.energy = 2.0
    sun = bpy.data.objects.new("PreviewSun", sun_data)
    sun.rotation_euler = (math.radians(50.0), 0.0, math.radians(20.0))
    scene.collection.objects.link(sun)
    for label, pos, look in (("game", (0.0, 2.5, 15.0), (0.0, -0.8, 0.0)), ("title", (2.6, 0.4, 8.6), (6.4, 0.9, 2.6))):
        cam_data = bpy.data.cameras.new(f"Cam_{label}")
        cam_data.sensor_fit = "VERTICAL"
        cam_data.angle_y = math.radians(40.0)
        cam_data.clip_start = 0.3
        cam = bpy.data.objects.new(f"Cam_{label}", cam_data)
        cam.location = g2b(pos)
        direction = Vector(g2b(look)) - Vector(g2b(pos))
        cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
        scene.collection.objects.link(cam)
        scene.camera = cam
        scene.render.filepath = os.path.join(PREVIEW_DIR, f"set_{label}.png")
        bpy.ops.render.render(write_still=True)


def main():
    for folder in (FX_DIR, ROOM_DIR, fx.TMP_DIR, fx.PREVIEW_DIR, PREVIEW_DIR):
        os.makedirs(folder, exist_ok=True)
    steps = (("mist", make_mist), ("cone", make_cone), ("shaft", make_shaft), ("dust", make_dust), ("leak", make_steam_leak))
    for key, step in steps:
        if not ONLY or key in ONLY:
            step()
    if not ONLY or "set" in ONLY:
        scene = build_set()
        if DO_PREVIEW:
            render_set_preview(scene)
    print("[atmo] 完成")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        traceback.print_exc()
        sys.exit(1)
