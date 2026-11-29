"""Turn the cover image into a seamless loop without repainting it.

  texture of the disk and arcs   streams along the velocity field (two cross-faded phases)
  stars                          twinkle slowly, each with its own period and phase
  everything else                is the uploaded picture, pixel for pixel

Usage: animate.py SRC geom.json OUTDIR [--frames N] [--shift PX] [--preview]
"""
import argparse, json, os, subprocess, sys
import numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from field import build, srgb_to_lin, smoothstep

def lin_to_srgb(c):
    c = np.clip(c, 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.power(c, 1 / 2.4) - 0.055)

ap = argparse.ArgumentParser()
ap.add_argument("src"); ap.add_argument("geom"); ap.add_argument("out")
ap.add_argument("--x0", type=int, default=650); ap.add_argument("--y0", type=int, default=92)
ap.add_argument("--w", type=int, default=1280); ap.add_argument("--h", type=int, default=720)
ap.add_argument("--seconds", type=float, default=12.0); ap.add_argument("--fps", type=int, default=30)
ap.add_argument("--cycles", type=int, default=2, help="cross-fade cycles per loop")
ap.add_argument("--shift", type=float, default=100.0, help="pixels travelled per cycle at full speed")
ap.add_argument("--gamma", type=float, default=0.0, help="detail compensation exponent")
ap.add_argument("--twinkle", type=float, default=1.0)
ap.add_argument("--only", type=str, default="", help="comma list of frame numbers to write as PNG only")
ap.add_argument("--raw", type=str, default="", help="write raw rgb24 frames to this file")
a = ap.parse_args()
os.makedirs(a.out, exist_ok=True)
g = json.load(open(a.geom))
F = build(a.src, g, a.x0, a.y0, a.w, a.h)
h, w = a.h, a.w
rgb = F["rgb"]; lin = srgb_to_lin(rgb)
vx, vy = F["vx"], F["vy"]
speed = np.hypot(vx, vy)

# ---- region that moves
mov = speed > 0.01
ys, xs = np.nonzero(mov)
pad = 10
bx0, bx1 = max(0, xs.min() - pad), min(w, xs.max() + pad + 1)
by0, by1 = max(0, ys.min() - pad), min(h, ys.max() + pad + 1)
bw, bh = bx1 - bx0, by1 - by0
print("moving box", bx0, by0, bw, bh)
sub_lin = np.ascontiguousarray(lin[by0:by1, bx0:bx1])
svx = np.ascontiguousarray(vx[by0:by1, bx0:bx1]); svy = np.ascontiguousarray(vy[by0:by1, bx0:bx1])
gy, gx = np.mgrid[0:bh, 0:bw].astype(np.float32)

# ---- backward maps along the field, one per pixel of travel
K = int(np.ceil(a.shift / 2))
ds = (a.shift / 2) / K
maps = np.empty((2 * K + 1, bh, bw, 2), np.float32)
maps[K, ..., 0] = gx; maps[K, ..., 1] = gy
def step(px, py, sgn):
    # midpoint rule
    ax = cv2.remap(svx, px, py, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    ay = cv2.remap(svy, px, py, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    mx = px + sgn * 0.5 * ds * ax; my = py + sgn * 0.5 * ds * ay
    bx = cv2.remap(svx, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    by = cv2.remap(svy, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    return px + sgn * ds * bx, py + sgn * ds * by
px, py = gx.copy(), gy.copy()
for j in range(1, K + 1):                     # texture has moved forward: look backwards
    px, py = step(px, py, -1.0)
    maps[K + j, ..., 0] = px; maps[K + j, ..., 1] = py
px, py = gx.copy(), gy.copy()
for j in range(1, K + 1):
    px, py = step(px, py, +1.0)
    maps[K - j, ..., 0] = px; maps[K - j, ..., 1] = py
print("maps", maps.shape, "max travel %.1f px" % np.hypot(maps[-1, ..., 0] - gx, maps[-1, ..., 1] - gy).max())

# only blend where something moves; elsewhere keep the picture exactly
blend = cv2.GaussianBlur(cv2.dilate(mov[by0:by1, bx0:bx1].astype(np.uint8), np.ones((5, 5), np.uint8)).astype(np.float32), (0, 0), 1.5)
blend = np.clip(blend * 1.5, 0, 1)[..., None]

# ---- stars
lum = F["lum"]
bg = cv2.GaussianBlur(lum, (0, 0), 7)
cand = (lum - bg > 0.09)
struct = cv2.dilate((F["body"] | F["lower"] | F["ring"] | (F["m_body"] > 0.05) | (F["m_lower"] > 0.05)).astype(np.uint8), np.ones((13, 13), np.uint8)) > 0
cand &= ~struct
cand &= F["r"] > F["R"] + 4                 # the speck inside the shadow stays still
num, lab, stats, cen = cv2.connectedComponentsWithStats(cand.astype(np.uint8), 8)
rng = np.random.default_rng(20261130)
amp = np.zeros((h, w), np.float32); ph = np.zeros((h, w), np.float32); kk = np.zeros((h, w), np.float32)
nstar = 0
for k in range(1, num):
    area = stats[k, cv2.CC_STAT_AREA]
    if area > 140: continue
    x, y, ww, hh = stats[k, :4]
    x0, y0, x1, y1 = max(0, x - 3), max(0, y - 3), min(w, x + ww + 3), min(h, y + hh + 3)
    m = cv2.dilate((lab[y0:y1, x0:x1] == k).astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    A = rng.uniform(0.12, 0.5) if rng.random() < 0.8 else rng.uniform(0.5, 0.75)
    amp[y0:y1, x0:x1][m] = A * a.twinkle
    ph[y0:y1, x0:x1][m] = rng.uniform(0, 2 * np.pi)
    kk[y0:y1, x0:x1][m] = rng.choice([1, 2, 2, 3, 3, 4])
    nstar += 1
star_w = cv2.GaussianBlur((amp > 0).astype(np.float32), (0, 0), 1.0)
amp *= star_w
print("stars that twinkle:", nstar)

# ---- frames
n = int(round(a.seconds * a.fps))
only = [int(x) for x in a.only.split(",") if x] if a.only else None
raw = open(a.raw, "wb") if a.raw else None
hp_e, prev, diffs, first = [], None, [], None
mask_e = (F["m_body"] + F["m_lower"] > 0.5)
def frame(f):
    t = f / n
    acc = np.zeros_like(sub_lin); wsum2 = 0.0
    for k in range(2):
        aph = (t * a.cycles + k / 2.0) % 1.0
        wgt = np.sin(np.pi * aph) ** 2
        if wgt < 1e-6: continue
        idx = aph * 2 * K
        i0 = min(int(np.floor(idx)), 2 * K - 1); fr = idx - i0
        mp = maps[i0] * (1 - fr) + maps[i0 + 1] * fr
        lay = cv2.remap(sub_lin, mp[..., 0], mp[..., 1], cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)
        acc += wgt * lay; wsum2 += wgt * wgt
    if a.gamma > 0:
        base = cv2.GaussianBlur(acc, (0, 0), 3.0)
        acc = base + (acc - base) * (wsum2 ** (-0.5 * a.gamma))
    out = lin.copy()
    out[by0:by1, bx0:bx1] = sub_lin * (1 - blend) + np.clip(acc, 0, 1) * blend
    tw = 1.0 + amp * np.sin(2 * np.pi * kk * t + ph)
    out *= tw[..., None]
    return (lin_to_srgb(out) * 255.0 + 0.5).astype(np.uint8)

for f in (only if only is not None else range(n)):
    img = frame(f)
    if raw: raw.write(img.tobytes())
    if only is not None or f % 45 == 0:
        cv2.imwrite(os.path.join(a.out, "f%03d.png" % f), cv2.cvtColor(img, cv2.COLOR_RGB2BGR))
    L = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY).astype(np.float32)
    hp = L - cv2.GaussianBlur(L, (0, 0), 2.0)
    hp_e.append(float((hp[mask_e] ** 2).mean()))
    if prev is not None: diffs.append(float(np.abs(L - prev)[mask_e].mean()))
    if first is None: first = L
    prev = L
if raw: raw.close()
if only is None:
    diffs.append(float(np.abs(first - prev)[mask_e].mean()))
    e = np.array(hp_e); dd = np.array(diffs)
    print("detail energy  min %.2f  max %.2f  ratio %.3f" % (e.min(), e.max(), e.min() / e.max()))
    print("frame-to-frame change in the disk (levels)  mean %.3f  min %.3f  max %.3f  seam %.3f" % (dd.mean(), dd.min(), dd.max(), dd[-1]))
    np.save(os.path.join(a.out, "energy.npy"), e)
