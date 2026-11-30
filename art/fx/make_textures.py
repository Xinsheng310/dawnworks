# 髒污貼圖：把 Codex 生出來的原圖處理成遊戲用的貼圖。
#
# 重建方式：
#   D:\Blender\blender.exe -b --factory-startup --python art/fx/make_textures.py
#
# 輸入：build/tex_src/<名稱>.png（Codex 生圖的原圖；提示詞與產生方式見 art/fx/gen_tex_src.sh）
# 輸出：
#   godot/assets/tex/{brass,iron,steel,rust,wood,concrete,paper}.png  256×256，可四方連續
#   godot/assets/tex/glass_clock.png                                  1024×1024，不連續
#   build/tex_src/seam_check.png  接縫放大圖：四個角的交會點放大三倍，有接縫會看到十字線
#   build/tex_src/sheet.png   總覽圖：每張貼圖 2×2 重複鋪排（鐘面只放一張），
#                             上排 brass、iron、steel、rust；下排 wood、concrete、paper、glass_clock
#
# 做法：裁成正方形 → 左右、上下各拿一段重疊區，用帶雜訊的遮罩交叉混合，接成可連續
#       → 面積平均縮成 256 → 去掉大範圍的明暗不均 → 降飽和、壓暗 → 顏色壓成每色 5 位元。
# 系統的 python 會卡住，所以用 Blender 內建的 Python（沒有 PIL，影像讀寫用 bpy、運算用 numpy）。

import os
import sys

import bpy
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
SRC_DIR = os.path.join(ROOT, "build", "tex_src")
OUT_DIR = os.path.join(ROOT, "godot", "assets", "tex")

TILE = 256
CLOCK = 1024

# crop：從原圖中央取多大的正方形當一個週期（像素）；overlap：交叉混合用的重疊寬度
# luma：處理後的平均亮度（sRGB，0～1）；sat：飽和度倍率；flatten：去掉大範圍明暗不均的強度
SETTINGS = {
    "brass":    {"crop": 1024, "overlap": 200, "luma": 0.33, "sat": 0.72, "flatten": 0.6},
    "iron":     {"crop": 1024, "overlap": 200, "luma": 0.20, "sat": 0.70, "flatten": 0.6},
    "steel":    {"crop": 1024, "overlap": 200, "luma": 0.33, "sat": 0.60, "flatten": 0.6},
    "rust":     {"crop": 1024, "overlap": 200, "luma": 0.25, "sat": 0.72, "flatten": 0.6},
    "concrete": {"crop": 1024, "overlap": 200, "luma": 0.29, "sat": 0.60, "flatten": 0.5},
    "paper":    {"crop": 1024, "overlap": 200, "luma": 0.50, "sat": 0.70, "flatten": 0.6},
    # 木板要對齊板縫，另外處理（取兩塊板當一個週期）
    "wood":     {"planks": 2, "overlap": 150, "luma": 0.21, "sat": 0.70, "flatten": 0.4},
}
CLOCK_SETTINGS = {"gain": 0.78, "sat": 0.70}
ORDER = ["brass", "iron", "steel", "rust", "wood", "concrete", "paper"]


# ---------------------------------------------------------------- 讀寫 ----

def load_rgb(path):
    """讀成由上到下的 (高, 寬, 3) 陣列，sRGB、值域 0～1。"""
    image = bpy.data.images.load(path, check_existing=False)
    width, height = image.size
    pixels = np.empty(width * height * 4, dtype=np.float32)
    image.pixels.foreach_get(pixels)
    is_float = image.is_float
    bpy.data.images.remove(image)
    rgb = pixels.reshape(height, width, 4)[::-1, :, :3].astype(np.float64)
    if is_float:        # 浮點影像是線性色彩，轉回 sRGB
        rgb = np.clip(rgb, 0.0, 1.0)
        rgb = np.where(rgb <= 0.0031308, rgb * 12.92, 1.055 * rgb ** (1 / 2.4) - 0.055)
    return rgb


def save_rgb(path, rgb):
    height, width = rgb.shape[:2]
    rgba = np.concatenate([np.clip(rgb, 0.0, 1.0), np.ones((height, width, 1))], axis=2)
    image = bpy.data.images.new("out", width, height, alpha=False)
    image.pixels.foreach_set(np.ascontiguousarray(rgba[::-1]).astype(np.float32).ravel())
    image.filepath_raw = path
    image.file_format = "PNG"
    image.save()
    bpy.data.images.remove(image)


# ---------------------------------------------------------------- 運算 ----

def luminance(rgb):
    return rgb[:, :, 0] * 0.299 + rgb[:, :, 1] * 0.587 + rgb[:, :, 2] * 0.114


def smoothstep(x):
    x = np.clip(x, 0.0, 1.0)
    return x * x * (3.0 - 2.0 * x)


def periodic_blur(field, sigma):
    """用 FFT 做高斯模糊，邊界是循環的（不會破壞連續性）。"""
    height, width = field.shape
    fy = np.fft.fftfreq(height)[:, None]
    fx = np.fft.fftfreq(width)[None, :]
    kernel = np.exp(-2.0 * (np.pi ** 2) * (sigma ** 2) * (fx ** 2 + fy ** 2))
    return np.real(np.fft.ifft2(np.fft.fft2(field) * kernel))


def periodic_noise(height, width, sigma, rng):
    """循環的平滑雜訊，值域大約 -1～1。"""
    noise = periodic_blur(rng.standard_normal((height, width)), sigma)
    return noise / (np.abs(noise).max() + 1e-9)


def blend_axis(image, overlap, rng):
    """讓 image 在橫向可連續：把最右邊 overlap 寬的那段疊到最左邊交叉混合，寬度會少 overlap。
    遮罩加了雜訊，交界是不規則的形狀而不是一條直的漸層，髒污材質比較看不出來。"""
    height, width = image.shape[:2]
    out_width = width - overlap
    head = image[:, :overlap]
    tail = image[:, out_width:]
    ramp = (np.arange(overlap) + 0.5) / overlap
    noise = periodic_noise(height, overlap, max(4.0, overlap / 14.0), rng)
    mask = smoothstep((ramp[None, :] - 0.5 + 0.30 * noise * np.sin(np.pi * ramp)[None, :]) * 2.2 + 0.5)
    mask[:, 0] = 0.0
    out = image[:, :out_width].copy()
    out[:, :overlap] = tail * (1.0 - mask[:, :, None]) + head * mask[:, :, None]
    return out


def make_tileable(image, overlap_x, overlap_y, rng):
    out = blend_axis(image, overlap_x, rng)
    out = blend_axis(out.transpose(1, 0, 2), overlap_y, rng).transpose(1, 0, 2)
    return out


def area_weights(src, dst):
    """面積平均用的權重矩陣（dst × src）。"""
    weights = np.zeros((dst, src))
    scale = src / dst
    for i in range(dst):
        start = i * scale
        end = (i + 1) * scale
        for j in range(int(np.floor(start)), min(src, int(np.ceil(end)))):
            weights[i, j] = max(0.0, min(end, j + 1) - max(start, j))
    return weights / weights.sum(axis=1, keepdims=True)


def resize_area(image, out_height, out_width):
    wy = area_weights(image.shape[0], out_height)
    wx = area_weights(image.shape[1], out_width)
    return np.stack([wy @ image[:, :, c] @ wx.T for c in range(image.shape[2])], axis=2)


def tone(rgb, luma, sat, flatten):
    """去掉大範圍明暗不均、降飽和、把平均亮度調到 luma，最後壓成每色 5 位元。"""
    if flatten > 0.0:
        low = periodic_blur(luminance(rgb), rgb.shape[0] * 0.22)
        rgb = rgb * ((low.mean() / np.maximum(low, 1e-3)) ** flatten)[:, :, None]
    lum = luminance(rgb)[:, :, None]
    rgb = lum + (rgb - lum) * sat
    rgb = rgb * (luma / max(1e-6, luminance(rgb).mean()))
    return quantize(rgb)


def quantize(rgb):
    return np.round(np.clip(rgb, 0.0, 1.0) * 31.0) / 31.0


def center_crop(image, height, width):
    y0 = (image.shape[0] - height) // 2
    x0 = (image.shape[1] - width) // 2
    return image[y0:y0 + height, x0:x0 + width]


def find_plank_gaps(image):
    """找橫向板縫的位置（每一列的平均亮度最暗的地方）。回傳由上到下的列號。"""
    rows = periodic_blur(luminance(image).mean(axis=1)[:, None], 3.0)[:, 0]
    rows = rows - periodic_blur(rows[:, None], 60.0)[:, 0]
    threshold = rows.min() * 0.45
    gaps = []
    y = 0
    while y < len(rows):
        if rows[y] < threshold:
            end = y
            while end + 1 < len(rows) and rows[end + 1] < threshold:
                end += 1
            gaps.append(y + int(np.argmin(rows[y:end + 1])))
            y = end + 40
        else:
            y += 1
    return gaps


# ------------------------------------------------------------ 各張貼圖 ----

def build_generic(name, cfg, rng):
    src = load_rgb(os.path.join(SRC_DIR, f"{name}.png"))
    size = min(src.shape[0], src.shape[1])
    overlap = cfg["overlap"]
    crop = min(cfg["crop"], size - overlap)
    piece = center_crop(src, crop + overlap, crop + overlap)
    tile = make_tileable(piece, overlap, overlap, rng)
    tile = resize_area(tile, TILE, TILE)
    return tone(tile, cfg["luma"], cfg["sat"], cfg["flatten"])


def build_wood(cfg, rng):
    """木板：上下邊界切在板縫中央（縫本身會蓋住不連續），左右用交叉混合。"""
    src = load_rgb(os.path.join(SRC_DIR, "wood.png"))
    gaps = [g for g in find_plank_gaps(src) if 30 < g < src.shape[0] - 30]
    print(f"[tex] wood 板縫列號：{gaps}")
    planks = cfg["planks"]
    if len(gaps) <= planks:
        raise RuntimeError("木板原圖找不到足夠的板縫，請檢查 build/tex_src/wood.png")
    top = gaps[0]
    bottom = gaps[planks]
    period = bottom - top
    overlap_y = 14
    overlap_x = cfg["overlap"]
    y0 = top - overlap_y // 2
    x0 = (src.shape[1] - (period + overlap_x)) // 2
    piece = src[y0:y0 + period + overlap_y, x0:x0 + period + overlap_x]
    tile = make_tileable(piece, overlap_x, overlap_y, rng)
    tile = resize_area(tile, TILE, TILE)
    return tone(tile, cfg["luma"], cfg["sat"], cfg["flatten"])


def build_clock():
    src = load_rgb(os.path.join(SRC_DIR, "glass_clock.png"))
    size = min(src.shape[0], src.shape[1])
    piece = center_crop(src, size, size)
    if size >= CLOCK:
        clock = resize_area(piece, CLOCK, CLOCK)
    else:
        index = np.minimum((np.arange(CLOCK) * size / CLOCK).astype(int), size - 1)
        clock = piece[index][:, index]
    lum = luminance(clock)[:, :, None]
    clock = lum + (clock - lum) * CLOCK_SETTINGS["sat"]
    return quantize(clock * CLOCK_SETTINGS["gain"])


def build_sheet(tiles, clock):
    cell = TILE * 2
    gap = 8
    cols = 4
    rows = 2
    sheet = np.zeros((rows * cell + (rows + 1) * gap, cols * cell + (cols + 1) * gap, 3))
    sheet[:] = (0.9, 0.0, 0.9)      # 洋紅色的間隔，方便分辨哪裡是貼圖的邊
    cells = [np.tile(tiles[name], (2, 2, 1)) for name in ORDER]
    cells.append(resize_area(clock, cell, cell))
    for index, image in enumerate(cells):
        row, col = divmod(index, cols)
        y = gap + row * (cell + gap)
        x = gap + col * (cell + gap)
        sheet[y:y + cell, x:x + cell] = image
    save_rgb(os.path.join(SRC_DIR, "sheet.png"), sheet)


def build_seam_check(tiles):
    """接縫放大圖：把每張貼圖位移半張，讓四個角的交會點跑到中央，取中央 128×128 放大三倍。
    有接縫的話會在每一格的正中央看到十字線。順序同 ORDER，一排四張。"""
    size = 128
    zoom = 3
    cell = size * zoom
    gap = 8
    cols = 4
    rows = 2
    sheet = np.zeros((rows * cell + (rows + 1) * gap, cols * cell + (cols + 1) * gap, 3))
    sheet[:] = (0.9, 0.0, 0.9)
    for index, name in enumerate(ORDER):
        rolled = np.roll(tiles[name], (TILE // 2, TILE // 2), axis=(0, 1))
        piece = center_crop(rolled, size, size)
        piece = np.repeat(np.repeat(piece, zoom, axis=0), zoom, axis=1)
        row, col = divmod(index, cols)
        y = gap + row * (cell + gap)
        x = gap + col * (cell + gap)
        sheet[y:y + cell, x:x + cell] = piece
    save_rgb(os.path.join(SRC_DIR, "seam_check.png"), sheet)


def seam_report(name, tile):
    """接縫檢查：比較「跨過邊界的相鄰像素差」和「圖內相鄰像素差」，兩者接近才算沒有接縫。"""
    lum = luminance(tile)
    inner_x = np.abs(np.diff(lum, axis=1)).mean()
    inner_y = np.abs(np.diff(lum, axis=0)).mean()
    edge_x = np.abs(lum[:, 0] - lum[:, -1]).mean()
    edge_y = np.abs(lum[0, :] - lum[-1, :]).mean()
    print(f"[tex] {name}: 平均亮度 {lum.mean():.3f}　左右接縫/圖內 {edge_x / inner_x:.2f}　上下接縫/圖內 {edge_y / inner_y:.2f}")


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    rng = np.random.default_rng(2026)
    tiles = {}
    for name in ORDER:
        cfg = SETTINGS[name]
        tiles[name] = build_wood(cfg, rng) if name == "wood" else build_generic(name, cfg, rng)
        save_rgb(os.path.join(OUT_DIR, f"{name}.png"), tiles[name])
        seam_report(name, tiles[name])
    clock = build_clock()
    save_rgb(os.path.join(OUT_DIR, "glass_clock.png"), clock)
    print(f"[tex] glass_clock: 平均亮度 {luminance(clock).mean():.3f}")
    build_sheet(tiles, clock)
    build_seam_check(tiles)
    print("[tex] 完成")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        traceback.print_exc()
        sys.exit(1)
