# -*- coding: utf-8 -*-
"""把幾張同樣大小的圖左右排在一起，方便比較。
用法：blender -b --python art/lookdev/make_sheet.py -- 輸出.png 圖1.png 圖2.png ..."""
import bpy
import sys
import numpy as np

args = sys.argv[sys.argv.index("--") + 1:]
out_path, paths = args[0], args[1:]
tiles = []
for p in paths:
    img = bpy.data.images.load(p, check_existing=False)
    w, h = img.size
    tiles.append(np.array(img.pixels[:], dtype=np.float32).reshape(h, w, 4))
gap = np.zeros((tiles[0].shape[0], 16, 4), dtype=np.float32)
gap[:, :, 3] = 1.0
row = []
for t in tiles:
    row += [t, gap]
sheet = np.concatenate(row[:-1], axis=1)
out = bpy.data.images.new("sheet", sheet.shape[1], sheet.shape[0], alpha=False)
out.pixels = sheet.reshape(-1).tolist()
out.filepath_raw = out_path
out.file_format = 'PNG'
out.save()
print("sheet saved", out_path)
