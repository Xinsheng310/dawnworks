"""檢查預覽圖用的小工具：裁一塊下來並用最近點放大。

用法：
    D:/Blender/blender.exe -b --factory-startup --python art/parts/crop_image.py -- <來源.png> <輸出.png> x0 y0 x1 y1 [倍數]
座標以圖片左上角為原點（和一般看圖軟體一樣）。
"""
import os
import sys

import bpy
import numpy as np

args = sys.argv[sys.argv.index("--") + 1:]
src, dst = os.path.abspath(args[0]), os.path.abspath(args[1])
x0, y0, x1, y1 = (int(v) for v in args[2:6])
k = int(args[6]) if len(args) > 6 else 4

img = bpy.data.images.load(src)
w, h = img.size
px = np.array(img.pixels[:], dtype=np.float32).reshape(h, w, 4)[::-1]   # 轉成左上角原點
crop = px[y0:y1, x0:x1]
big = np.repeat(np.repeat(crop, k, axis=0), k, axis=1)[::-1]
out = bpy.data.images.new("crop", big.shape[1], big.shape[0], alpha=True)
out.pixels = big.ravel().tolist()
out.filepath_raw = dst
out.file_format = "PNG"
out.save()
print("CROPPED", dst, big.shape[1], big.shape[0])
