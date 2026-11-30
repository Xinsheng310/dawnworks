"""一次重建全部 15 個零件並匯出 glb。

用法（在專案根目錄）：
    D:\Blender\blender.exe -b --factory-startup --python art/parts/build_parts.py
    D:\Blender\blender.exe -b --factory-startup --python art/parts/build_parts.py -- gear bell   （只重建指定零件）

輸出：
    godot/assets/parts/<id>.glb     給遊戲用
    build/parts_blend/<id>.blend    除錯用的來源檔（不進版控，隨時可重建）
預覽圖另外執行 art/parts/render_preview.py。
"""
import os
import sys

sys.dont_write_bytecode = True   # 不要在 art/parts 留下 __pycache__
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
ROOT = os.path.dirname(os.path.dirname(HERE))

import common
import gear_profile as gp
import parts_def

OUT_GLB = os.path.join(ROOT, "godot", "assets", "parts")
OUT_BLEND = os.path.join(ROOT, "build", "parts_blend")


def main():
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    only = set(args)

    # 咬合檢查：標準齒形彼此、標準齒形對磨合齒輪
    std = gp.gear_outline_polar()
    worn = parts_def.worn_polar()
    for label, a, b in (("gear x gear", std, std), ("gear x worn_gear", std, worn), ("worn_gear x gear", worn, std), ("worn x worn", worn, worn)):
        pen, deg, gap = gp.mesh_check(a, b)
        print("MESH %-18s max_penetration=%.4f min_gap=%.4f" % (label, pen, gap))
        if pen > 0.002:
            raise RuntimeError("齒形穿插超過 0.002：%s" % label)

    rows = []
    for part_id, builder in parts_def.PARTS:
        if only and part_id not in only:
            continue
        part = common.Part(part_id)
        builder(part)
        b = part.bounds()
        part.export(os.path.join(OUT_GLB, part_id + ".glb"), os.path.join(OUT_BLEND, part_id + ".blend"))
        names = [o.name for o in part.objects]
        rows.append((part_id, part.tris, b, names, part.animated))

    print("")
    print("PART            tris   x-range          y-range          depth          animated")
    for part_id, tris, b, names, animated in rows:
        print("%-14s %5d   %+.3f..%+.3f   %+.3f..%+.3f   %.3f..%.3f   %s" % (
            part_id, tris, b["x"][0], b["x"][1], b["y_up"][0], b["y_up"][1], b["depth"][0], b["depth"][1], ",".join(animated)))
        if b["depth"][0] < -1e-6 or b["depth"][1] > 0.35 + 1e-6:
            print("  !! 厚度超出 0~0.35")
    print("BUILD_PARTS_DONE %d" % len(rows))


main()
