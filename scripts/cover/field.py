"""Segment the glowing structure of the cover image and build the velocity field used to animate it.

Nothing here repaints the picture. The field only says, for every pixel of the disk and of the
lensed arcs, in which direction and how fast the existing texture should stream:
  - the upper part of the disk image is the far side of the disk and moves to the left,
  - the lower part is the near side and moves to the right (the thin strip crossing the shadow too),
  - the arc under the shadow is the second image of the far side and moves to the left,
  - the thin ring around the shadow, the glow and the stars do not move.
Directions follow the painted strokes (structure tensor), so the texture slides along itself.
"""
import json, sys
import numpy as np, cv2

def srgb_to_lin(c):
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4).astype(np.float32)

def smoothstep(x, a, b):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)

def build(src, geom, x0, y0, w, h, diag=None):
    g = geom
    bgr = cv2.imread(src, cv2.IMREAD_COLOR)
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
    rgb = rgb[y0:y0 + h, x0:x0 + w]
    lum = 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]
    cx, cy, R = g["cx"] - x0, g["cy"] - y0, g["R"]
    u = np.array([g["ux"], g["uy"]], np.float32); n = np.array([g["nx"], g["ny"]], np.float32)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    dx, dy = xx - cx, yy - cy
    r = np.hypot(dx, dy)
    s = dx * u[0] + dy * u[1]
    d = dx * n[0] + dy * n[1]

    # ---- components of the bright structure
    bright = (lum > 0.22) & (rgb[..., 0] > rgb[..., 2] + 0.10)
    white = rgb.min(-1) > 0.70
    ring = white & (np.abs(r - R) < 5)                      # thin ring around the shadow
    ring_zone = cv2.dilate(ring.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    num, lab, stats, cen = cv2.connectedComponentsWithStats((bright & ~ring_zone).astype(np.uint8), 8)
    order = 1 + np.argsort(-stats[1:, cv2.CC_STAT_AREA])
    info = []
    body = np.zeros((h, w), bool); lower = np.zeros((h, w), bool)
    for k in order[:12]:
        area = int(stats[k, cv2.CC_STAT_AREA])
        if area < 150: break
        m = lab == k
        cs, cd, cr = float(s[m].mean()), float(d[m].mean()), float(r[m].mean())
        kind = "other"
        if area > 15000: kind = "body"; body |= m
        elif cd > 25 and cr < 2.0 * R: kind = "lower"; lower |= m
        info.append((int(k), area, round(cs, 1), round(cd, 1), round(cr, 1), kind))
    # small bright bits that touch the body or the lower arc belong to them (painted flakes)
    grow_b = cv2.dilate(body.astype(np.uint8), np.ones((7, 7), np.uint8)) > 0
    grow_l = cv2.dilate(lower.astype(np.uint8), np.ones((7, 7), np.uint8)) > 0
    for k in range(1, num):
        m = lab == k
        if stats[k, cv2.CC_STAT_AREA] < 15000 and not (m & (body | lower)).any():
            if (m & grow_l).any() and d[m].mean() > 25: lower |= m
            elif (m & grow_b).any(): body |= m

    # ---- soft masks: reach a little into the red rim so edges travel with the texture
    def soft(mask, reach):
        dil = cv2.dilate(mask.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * reach + 1, 2 * reach + 1)))
        return cv2.GaussianBlur(dil.astype(np.float32), (0, 0), reach * 0.6)
    warm = smoothstep(lum, 0.035, 0.11) * (rgb[..., 0] > rgb[..., 2] + 0.03)
    m_body = np.clip(soft(body, 9) * 1.4, 0, 1) * warm
    m_lower = np.clip(soft(lower, 7) * 1.4, 0, 1) * warm
    keep = 1 - smoothstep(cv2.GaussianBlur(ring_zone.astype(np.float32), (0, 0), 1.5), 0.05, 0.5)
    inside = smoothstep(r, R + 3, R + 9)                    # nothing moves inside the ring
    in_front = (d > 2) & (d < 44) & (np.abs(s) < R + 30)    # the strip that crosses the shadow
    inside = np.maximum(inside, cv2.GaussianBlur((in_front & (body | (m_body > 0.5))).astype(np.float32), (0, 0), 1.2))
    m_body *= keep * inside; m_lower *= keep * smoothstep(r, R + 3, R + 9)
    # lower arc wins where both claim a pixel below the strip
    below = smoothstep(d, 30, 46) * (r < 2.1 * R)
    m_lower_final = m_lower * below
    m_body_final = m_body * (1 - m_lower_final)

    # ---- stroke direction from the structure tensor
    L = cv2.GaussianBlur(np.sqrt(np.clip(lum, 0, 1)), (0, 0), 1.2)
    gx = cv2.Scharr(L, cv2.CV_32F, 1, 0); gy = cv2.Scharr(L, cv2.CV_32F, 0, 1)
    sig = 7.0
    jxx = cv2.GaussianBlur(gx * gx, (0, 0), sig); jyy = cv2.GaussianBlur(gy * gy, (0, 0), sig); jxy = cv2.GaussianBlur(gx * gy, (0, 0), sig)
    theta = 0.5 * np.arctan2(2 * jxy, jxx - jyy)            # direction of strongest change
    ex, ey = -np.sin(theta), np.cos(theta)                  # along the strokes
    coh = np.sqrt((jxx - jyy) ** 2 + 4 * jxy ** 2) / (jxx + jyy + 1e-6)

    # ---- reference sense of rotation
    rr = np.maximum(r, 1e-3)
    tx, ty = dy / rr, -dx / rr                              # counter-clockwise on screen
    dc = 4.0
    side = np.tanh((d - dc) / 7.0)                          # -1 far side (up), +1 near side (down)
    # disk: far side to the left, near side to the right; inside ~1.9 R the far side is the lensed
    # halo, which follows the circle rather than the straight axis
    halo_w = (1 - smoothstep(r, 1.55 * R, 2.3 * R)) * smoothstep(-d, -6, 10)
    rbx = side * u[0] * (1 - halo_w) + tx * halo_w
    rby = side * u[1] * (1 - halo_w) + ty * halo_w
    # lower arc: clockwise on screen (leftwards under the shadow)
    rlx, rly = -tx, -ty
    refx = rbx * m_body_final + rlx * m_lower_final
    refy = rby * m_body_final + rly * m_lower_final

    # ---- final direction: strokes where they are clear, reference elsewhere
    dot = ex * refx + ey * refy
    refn = np.hypot(refx, refy) + 1e-6
    align = np.abs(dot) / refn
    use = smoothstep(coh, 0.25, 0.6) * smoothstep(align, 0.55, 0.9)
    sx = np.sign(dot) * ex; sy = np.sign(dot) * ey
    vx = (sx * use + (refx / refn) * (1 - use)) * refn
    vy = (sy * use + (refy / refn) * (1 - use)) * refn

    # ---- how far can the texture travel along its own stroke before it leaves the structure?
    # The speed is tapered to zero towards every such end, so shapes keep their outline and
    # nothing is carried into the shadow, across the ring or past the tip of an arc.
    vn = np.hypot(vx, vy)
    ux_, uy_ = vx / (vn + 1e-6), vy / (vn + 1e-6)
    ux_ = cv2.GaussianBlur(ux_ * (vn > 0.02), (0, 0), 1.5); uy_ = cv2.GaussianBlur(uy_ * (vn > 0.02), (0, 0), 1.5)
    nn = np.hypot(ux_, uy_) + 1e-6
    ux_, uy_ = (ux_ / nn).astype(np.float32), (uy_ / nn).astype(np.float32)
    lab_field = np.where(m_lower_final > m_body_final, 2.0, 1.0).astype(np.float32)
    lab_field[(m_body_final + m_lower_final) < 0.22] = 0.0
    reach = np.zeros((h, w), np.float32)
    hstep, nstep = 1.5, 64
    for sgn in (1.0, -1.0):
        px, py = xx.copy(), yy.copy()
        alive = lab_field > 0
        dist = np.zeros((h, w), np.float32)
        for _ in range(nstep):
            ax = cv2.remap(ux_, px, py, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
            ay = cv2.remap(uy_, px, py, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
            px = px + sgn * hstep * ax; py = py + sgn * hstep * ay
            here = cv2.remap(lab_field, px, py, cv2.INTER_NEAREST, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
            alive &= (here == lab_field) & (np.hypot(ax, ay) > 0.5)
            dist += alive * hstep
        reach = dist if sgn > 0 else np.minimum(reach, dist)
    taper = smoothstep(cv2.GaussianBlur(reach, (0, 0), 2.0), 5.0, 80.0)

    # ---- speed: faster near the hole, slower towards the tips (Kepler-like)
    rho = np.maximum(r, 1.5 * R)
    speed = np.sqrt(1.5 * R / rho)
    tip = 1 - smoothstep(np.abs(s), 430, 560)               # the thin red tips stay put
    calm = 0.6 + 0.4 * smoothstep(cv2.GaussianBlur(coh, (0, 0), 4.0), 0.35, 0.75)   # patchy flakes drift more gently
    vx *= speed * tip * taper * calm; vy *= speed * tip * taper * calm
    vx = cv2.GaussianBlur(vx, (0, 0), 2.0); vy = cv2.GaussianBlur(vy, (0, 0), 2.0)

    out = dict(rgb=rgb, lum=lum, vx=vx, vy=vy, m_body=m_body_final, m_lower=m_lower_final, ring=ring_zone,
               body=body, lower=lower, r=r, s=s, d=d, coh=coh, cx=cx, cy=cy, R=R, info=info)
    if diag:
        lab_img = (rgb * 255 * 0.45).astype(np.uint8)
        lab_img[..., 0] = np.maximum(lab_img[..., 0], (m_body_final * 255).astype(np.uint8))
        lab_img[..., 2] = np.maximum(lab_img[..., 2], (m_lower_final * 255).astype(np.uint8))
        lab_img[ring_zone] = (0, 255, 0)
        cv2.imwrite(diag + "/masks.png", cv2.cvtColor(lab_img, cv2.COLOR_RGB2BGR))
        # arrows
        arr = cv2.cvtColor((rgb * 255 * 0.55).astype(np.uint8), cv2.COLOR_RGB2BGR)
        arr = cv2.resize(arr, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
        step = 14
        for j in range(step // 2, h, step):
            for i in range(step // 2, w, step):
                m = np.hypot(vx[j, i], vy[j, i])
                if m > 0.03:
                    p = (int(i * 2), int(j * 2)); q = (int(i * 2 + vx[j, i] * 22), int(j * 2 + vy[j, i] * 22))
                    col = (255, 255, 0) if vx[j, i] * u[0] + vy[j, i] * u[1] > 0 else (255, 0, 255)
                    cv2.arrowedLine(arr, p, q, col, 1, cv2.LINE_AA, tipLength=0.35)
        cv2.imwrite(diag + "/arrows.png", arr)
        sp = np.hypot(vx, vy)
        heat = cv2.applyColorMap((np.clip(sp, 0, 1) * 255).astype(np.uint8), cv2.COLORMAP_INFERNO)
        cv2.imwrite(diag + "/speed.png", cv2.addWeighted(heat, 0.75, cv2.cvtColor((rgb * 255).astype(np.uint8), cv2.COLOR_RGB2BGR), 0.45, 0))
    return out

if __name__ == "__main__":
    src, gj, diag = sys.argv[1:4]
    g = json.load(open(gj))
    o = build(src, g, 650, 92, 1280, 720, diag)
    for row in o["info"]: print(row)
    sp = np.hypot(o["vx"], o["vy"])
    print("moving pixels", int((sp > 0.03).sum()), "max speed factor %.3f" % sp.max())
