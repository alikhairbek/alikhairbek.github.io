"""Measure the geometry of the cover picture: the ring around the shadow and the axis of the disk.

Usage: geom.py PICTURE OUTDIR   (writes OUTDIR/geom.json and two check images)
"""
import sys, json, os
import numpy as np, cv2

SRC = sys.argv[1]
OUT = sys.argv[2]
os.makedirs(OUT, exist_ok=True)
bgr = cv2.imread(SRC, cv2.IMREAD_COLOR)
rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
H, W = rgb.shape[:2]
lum = 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]
mx = rgb.max(-1); mn = rgb.min(-1)

# thin white ring: bright and nearly unsaturated, close to the image centre
white = (mn > 0.80)
yy, xx = np.nonzero(white)
sel = (np.abs(xx - W / 2) < 260) & (np.abs(yy - H / 2) < 260)
xw, yw = xx[sel].astype(np.float64), yy[sel].astype(np.float64)
print("white pixels near centre:", xw.size)
# robust circle fit (algebraic, then iterate on inliers)
def fit(x, y):
    A = np.c_[2 * x, 2 * y, np.ones_like(x)]
    b = x * x + y * y
    cx, cy, c = np.linalg.lstsq(A, b, rcond=None)[0]
    return cx, cy, np.sqrt(c + cx * cx + cy * cy)
cx, cy, R = fit(xw, yw)
for _ in range(8):
    d = np.abs(np.hypot(xw - cx, yw - cy) - R)
    keep = d < max(2.5, np.percentile(d, 60))
    cx, cy, R = fit(xw[keep], yw[keep])
print("ring centre %.2f %.2f radius %.2f  inliers %d" % (cx, cy, R, keep.sum()))

# disk axis from bright warm pixels well outside the halo
warm = (lum > 0.18) & (rgb[..., 0] > rgb[..., 2] + 0.15)
num, lab, stats, _ = cv2.connectedComponentsWithStats(warm.astype(np.uint8), 8)
big = 1 + np.argmax(stats[1:, cv2.CC_STAT_AREA])
body = lab == big
print("body area", int(body.sum()), "bbox", stats[big, :4])
ys, xs = np.nonzero(body)
far = np.hypot(xs - cx, ys - cy) > 2.2 * R
P = np.c_[xs[far] - cx, ys[far] - cy].astype(np.float64)
wgt = lum[ys[far], xs[far]].astype(np.float64)
mean = (P * wgt[:, None]).sum(0) / wgt.sum()
C = ((P - mean).T * wgt) @ (P - mean) / wgt.sum()
ev, evec = np.linalg.eigh(C)
u = evec[:, 1]
if u[0] < 0: u = -u
n = np.array([-u[1], u[0]])            # points "below" the band on screen when u points right-up
d0 = float(mean @ n)
ang = float(np.degrees(np.arctan2(-u[1], u[0])))
s = P @ u
print("axis angle %.2f deg (rising to the right), offset d0 %.2f px, s range %.1f .. %.1f" % (ang, d0, s.min(), s.max()))

json.dump(dict(W=W, H=H, cx=cx, cy=cy, R=R, ux=float(u[0]), uy=float(u[1]), nx=float(n[0]), ny=float(n[1]),
               d0=d0, angle=ang, smin=float((np.c_[xs - cx, ys - cy] @ u).min()), smax=float((np.c_[xs - cx, ys - cy] @ u).max()),
               bbox=[int(v) for v in stats[big, :4]]), open(OUT + "/geom.json", "w"), indent=1)

# diagnostics
vis = bgr.copy()
cv2.circle(vis, (int(round(cx)), int(round(cy))), int(round(R)), (0, 255, 0), 1)
p1 = (int(cx + u[0] * -700 + n[0] * d0), int(cy + u[1] * -700 + n[1] * d0))
p2 = (int(cx + u[0] * 700 + n[0] * d0), int(cy + u[1] * 700 + n[1] * d0))
cv2.line(vis, p1, p2, (255, 255, 0), 1)
x0, y0 = int(cx) - 620, int(cy) - 400
cv2.imwrite(OUT + "/geom_overlay.png", vis[max(0, y0):y0 + 800, x0:x0 + 1240])
cv2.imwrite(OUT + "/body_mask.png", (body[max(0, y0):y0 + 800, x0:x0 + 1240] * 255).astype(np.uint8))
# band cross-section widths along s
ds = (np.c_[xs - cx, ys - cy] @ n) - d0
ss = (np.c_[xs - cx, ys - cy] @ u)
for a in range(-560, 600, 80):
    m = (ss > a) & (ss <= a + 80) & (np.hypot(xs - cx, ys - cy) > 1.7 * R)
    if m.sum(): print("s %5d..%5d  d range %6.1f .. %6.1f  n=%d" % (a, a + 80, ds[m].min(), ds[m].max(), m.sum()))
