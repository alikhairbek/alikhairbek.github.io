"""Put the black hole on white. The picture is treated as light on black:

  - the disk and its two lensed arcs keep their own pixels; their light becomes ink of the same
    hue on white (bright parts keep their colour, faint parts turn into pale tints);
  - the shadow inside the ring stays dark, and the ring and the strip crossing it stay as they are;
  - the sky, its stars and every speck in it are dropped; in their place the disk gets a soft glow
    made from its own light, so it does not sit on the white like a cut-out.

    masks(img, geom) -> (disk, r, R, core, specks)     computed once, from the still
    whiten(img, geom, ox, oy, mk=...) -> img            sRGB uint8 in and out
"""
import json, sys
import numpy as np, cv2

def smoothstep(x, a, b):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)

def ink_alpha(m, a, b):
    """opacity of the ink for a pixel whose brightest channel is m: m itself for faint light,
    rising smoothly to 1 between a and b, so that bright parts keep their colour"""
    return np.maximum(m, m + (1 - m) * smoothstep(m, a, b))

def masks(img, geom, ox=0, oy=0):
    rgb = img.astype(np.float32) / 255.0
    h, w = rgb.shape[:2]
    m = rgb.max(-1)
    cx, cy, R = geom['cx'] - ox, geom['cy'] - oy, geom['R']
    ux, uy, nx, ny = geom['ux'], geom['uy'], geom['nx'], geom['ny']
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    r = np.hypot(xx - cx, yy - cy)
    # the disk's bright, strongly coloured core: large pieces only, so no speck of dust gets in
    core = (m > 0.45) & (rgb[..., 0] > rgb[..., 2] + 0.2)
    num, lab, st, cen = cv2.connectedComponentsWithStats(core.astype(np.uint8), 8)
    keep = np.zeros(num, bool)
    for k in range(1, num):
        x, y = cen[k][0] - cx, cen[k][1] - cy
        if st[k, cv2.CC_STAT_AREA] >= 300 and (np.hypot(x, y) < 3.2 * R or abs(x * nx + y * ny) < 70):
            keep[k] = True
    core = keep[lab]
    # grow a few pixels into its softer edge, never across dark sky; thin hairs are cut off
    soft = (m > 0.22) & (rgb[..., 0] > rgb[..., 2] + 0.08)
    k3 = np.ones((3, 3), np.uint8)
    grown = core.copy()
    for _ in range(4):
        grown = (cv2.dilate(grown.astype(np.uint8), k3) > 0) & (soft | grown)
    grown = (cv2.morphologyEx(grown.astype(np.uint8), cv2.MORPH_OPEN, k3) > 0) | core
    disk = grown | (r < R + 5)
    # fill pin-holes inside the disk
    inv = (~disk).astype(np.uint8)
    n2, lab2, st2, _ = cv2.connectedComponentsWithStats(inv, 4)
    for k in range(1, n2):
        if st2[k, cv2.CC_STAT_AREA] < 80:
            disk[lab2 == k] = True
    return disk, r, R, core, speck_mask(img, disk, core)

def speck_mask(img, disk, core):
    """stars and specks that sit in the soft edge of the disk, to be painted over from around them"""
    rgb = img.astype(np.float32) / 255.0
    lum = rgb.max(-1)
    band = cv2.dilate(disk.astype(np.uint8), np.ones((9, 9), np.uint8)) > 0
    band &= ~(cv2.erode(core.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0)
    bg = cv2.morphologyEx(lum, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)))
    cand = ((lum - bg) > 0.06) & band
    num, lab, st, _ = cv2.connectedComponentsWithStats(cand.astype(np.uint8), 8)
    small = np.zeros(num, bool); small[1:] = st[1:, cv2.CC_STAT_AREA] <= 90
    return cv2.dilate(small[lab].astype(np.uint8), np.ones((3, 3), np.uint8))

def whiten(img, geom, ox=0, oy=0, a=0.25, b=0.7, deepen=1.18, glow=(0.7, 0.45), sig=(12.0, 38.0), tint_gamma=1.0,
           shadow=0.38, mk=None):
    disk, r, R, core, specks = mk if mk is not None else masks(img, geom, ox, oy)
    img = cv2.inpaint(img, specks, 3, cv2.INPAINT_TELEA)
    rgb = img.astype(np.float32) / 255.0
    dsoft = cv2.GaussianBlur(disk.astype(np.float32), (0, 0), 1.8)[..., None]
    csoft = cv2.GaussianBlur(core.astype(np.float32), (0, 0), 2.5)[..., None]
    # the disk's core: its own pixels, light turned into ink, slightly deepened so the colour holds
    cd = np.power(rgb, deepen)
    md = cd.max(-1, keepdims=True)
    out_c = cd + (1 - ink_alpha(md, a, b))
    # its soft edge: the same hue at full strength, laid on thinly, so it reads as a warm fringe
    # rather than a brown one
    me = np.maximum(rgb.max(-1, keepdims=True), 1e-4)
    out_e = 1 - np.power(me, 0.85) * (1 - rgb / me)
    out_d = csoft * out_c + (1 - csoft) * out_e
    # the glow: a bloom of the disk's own light, as a pale tint of the same hue
    src = rgb * dsoft
    gl = glow[0] * cv2.GaussianBlur(src, (0, 0), sig[0]) + glow[1] * cv2.GaussianBlur(src, (0, 0), sig[1])
    mg = gl.max(-1, keepdims=True)
    t = np.power(np.clip(mg, 0, 1), tint_gamma)
    out_g = 1 - t + gl * (t / np.maximum(mg, 1e-5))
    out = dsoft * out_d + (1 - dsoft) * out_g
    # the shadow goes nearer black; the ring and the strip crossing it keep their light
    m0 = rgb.max(-1, keepdims=True)
    keep = (1 - smoothstep(r, R + 2.0, R + 5.0))[..., None]
    inner = (1 - smoothstep(r, R - 6.0, R - 1.0))[..., None]
    dark = shadow + (1 - shadow) * smoothstep(m0, 0.35, 0.7)
    kept = rgb * (1 - inner + inner * dark)
    out = keep * kept + (1 - keep) * out
    # pure white where nothing is left, so the picture has no visible edge on the page
    out = np.where((out.min(-1, keepdims=True) > 0.992), 1.0, out)
    return (np.clip(out, 0, 1) * 255 + 0.5).astype(np.uint8)

if __name__ == '__main__':
    src, gj, out = sys.argv[1:4]
    kw = json.loads(sys.argv[4]) if len(sys.argv) > 4 else {}
    for k in ('glow', 'sig'):
        if k in kw: kw[k] = tuple(kw[k])
    g = json.load(open(gj))
    img = cv2.cvtColor(cv2.imread(src), cv2.COLOR_BGR2RGB)
    res = whiten(img, g, **kw)
    cv2.imwrite(out, cv2.cvtColor(res, cv2.COLOR_RGB2BGR))
    e = np.r_[res[:4].reshape(-1, 3), res[-4:].reshape(-1, 3), res[:, :4].reshape(-1, 3), res[:, -4:].reshape(-1, 3)]
    print(out, 'edge pixels not pure white:', int((e.min(-1) < 255).sum()))
