"""齒輪齒形（規格：節圓半徑 0.5、12 齒、齒頂約 0.56、齒根約 0.44、一齒正對 +X）。

這支檔案只用到 math，可以單獨用 Blender 內附的 Python 執行來檢查咬合：
    D:/Blender/5.1/python/bin/python.exe art/parts/gear_profile.py
會掃過一整個齒距的轉動，回報兩顆相鄰齒輪（間距 1.0、相位差半齒 15 度）的最大穿插深度。
"""
import math

TEETH = 12
R_PITCH = 0.5
R_TIP = 0.555     # 規格「約 0.56」，留 0.005 讓齒頂不會頂到對面的齒根弦
R_ROOT = 0.44
W_TIP = 0.060     # 齒頂寬（直線長度）
W_ROOT = 0.165    # 齒根寬
PITCH_DEG = 360.0 / TEETH


def tooth_points(index, r_tip=R_TIP, w_tip=W_TIP, r_root=R_ROOT, w_root=W_ROOT):
    """單一顆齒的四個點（逆時針），齒的中心線在 index * 30 度。"""
    a = math.radians(index * PITCH_DEG)
    hr = math.asin((w_root * 0.5) / r_root)
    ht = math.asin((w_tip * 0.5) / r_tip)
    return [
        (r_root, a - hr),
        (r_tip, a - ht),
        (r_tip, a + ht),
        (r_root, a + hr),
    ]


def gear_outline_polar(**kw):
    """整圈外輪廓，極座標 (r, 角度)，逆時針，從正對 +X 的那顆齒開始。"""
    pts = []
    for i in range(TEETH):
        pts.extend(tooth_points(i, **kw))
    return pts


def to_xy(polar, rot=0.0, ox=0.0, oy=0.0):
    return [(ox + r * math.cos(a + rot), oy + r * math.sin(a + rot)) for r, a in polar]


# ---------- 咬合檢查 ----------
def _inside(pt, poly):
    x, y = pt
    c = False
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 > y) != (y2 > y):
            if x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
                c = not c
    return c


def _dist_to_boundary(pt, poly):
    x, y = pt
    best = 1e9
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        dx, dy = x2 - x1, y2 - y1
        t = ((x - x1) * dx + (y - y1) * dy) / (dx * dx + dy * dy)
        t = max(0.0, min(1.0, t))
        d = math.hypot(x - (x1 + t * dx), y - (y1 + t * dy))
        best = min(best, d)
    return best


def _dense(poly, k=6):
    out = []
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        for j in range(k):
            t = j / k
            out.append((x1 + (x2 - x1) * t, y1 + (y2 - y1) * t))
    return out


def mesh_check(polar_a=None, polar_b=None, step_deg=0.5, spacing=1.0):
    """回傳 (最大穿插深度, 發生的角度, 最小齒隙)。A 在原點正轉，B 在 (spacing, 0) 反轉並差半齒。"""
    polar_a = polar_a or gear_outline_polar()
    polar_b = polar_b or gear_outline_polar()
    worst, worst_deg = 0.0, 0.0
    min_gap = 1e9
    steps = int(round(PITCH_DEG / step_deg))
    for s in range(steps):
        th = math.radians(s * step_deg)
        a = to_xy(polar_a, th)
        b = to_xy(polar_b, math.radians(PITCH_DEG * 0.5) - th, spacing, 0.0)
        # 只需要檢查靠近咬合區的點
        for src, dst in ((a, b), (b, a)):
            for p in _dense(src):
                if not (0.40 < p[0] < 0.60 and abs(p[1]) < 0.25):
                    continue
                d = _dist_to_boundary(p, dst)
                if _inside(p, dst):
                    if d > worst:
                        worst, worst_deg = d, s * step_deg
                else:
                    min_gap = min(min_gap, d)
    return worst, worst_deg, min_gap


if __name__ == "__main__":
    import sys
    if "--sweep" in sys.argv:
        for wt in (0.05, 0.06, 0.07, 0.08):
            for wr in (0.14, 0.15, 0.165, 0.18, 0.19, 0.20):
                pol = gear_outline_polar(w_tip=wt, w_root=wr)
                w, deg, gap = mesh_check(pol, pol, 1.0)
                print("w_tip=%.3f w_root=%.3f  max_penetration=%.4f at %.1f deg  min_gap=%.4f" % (wt, wr, w, deg, gap))
    else:
        w, deg, gap = mesh_check()
        print("gear mesh check: R_TIP=%.3f R_ROOT=%.3f W_TIP=%.3f W_ROOT=%.3f" % (R_TIP, R_ROOT, W_TIP, W_ROOT))
        print("max_penetration=%.4f (at %.1f deg)  min_gap=%.4f" % (w, deg, gap))
