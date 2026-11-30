# 用法：blender -b --python build/crop.py -- 輸入.png 輸出.png x0 y0 x1 y1 倍率   （座標從左上角算）
import bpy, sys
import numpy as np
a = sys.argv[sys.argv.index("--") + 1:]
src, dst = a[0], a[1]
x0, y0, x1, y1, k = [int(v) for v in a[2:7]]
img = bpy.data.images.load(src, check_existing=False)
w, h = img.size
px = np.array(img.pixels[:], dtype=np.float32).reshape(h, w, 4)[::-1]
c = px[y0:y1, x0:x1]
c = np.repeat(np.repeat(c, k, axis=0), k, axis=1)[::-1]
out = bpy.data.images.new("o", c.shape[1], c.shape[0], alpha=False)
out.pixels = c.reshape(-1).tolist()
out.filepath_raw = dst
out.file_format = 'PNG'
out.save()
print("crop saved")
