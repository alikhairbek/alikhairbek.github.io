"""Make the white cover from the source picture: the still, and the loop laid over its middle.

    python3 make_white.py SOURCE.jpg OUTDIR

The loop is rendered from the source exactly as before (the disk streams along its own strokes),
without the twinkling stars, and each frame is then put on white with the same masks as the still,
pasted back into the whole picture first so that the two match exactly.
Writes OUTDIR/cover-white.jpg, OUTDIR/cover-white-loop.mp4 and OUTDIR/geom.json.
"""
import json, os, subprocess, sys
import numpy as np, cv2
here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, here)
from whiten import masks, whiten

src, out = sys.argv[1], sys.argv[2]
os.makedirs(out, exist_ok=True)
X0, Y0, W, H, FPS, N = 650, 92, 1280, 720, 30, 360
subprocess.run([sys.executable, os.path.join(here, 'geom.py'), src, out], check=True, stdout=subprocess.DEVNULL)
g = json.load(open(os.path.join(out, 'geom.json')))
img = cv2.cvtColor(cv2.imread(src), cv2.COLOR_BGR2RGB)
mk = masks(img, g)
still = whiten(img, g, mk=mk)
cv2.imwrite(os.path.join(out, 'cover-white.jpg'), cv2.cvtColor(still, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 92, cv2.IMWRITE_JPEG_OPTIMIZE, 1])
raw = os.path.join(out, 'frames-source.rgb')
subprocess.run([sys.executable, os.path.join(here, 'animate.py'), src, os.path.join(out, 'geom.json'), out,
                '--gamma', '0.45', '--shift', '108', '--twinkle', '0', '--raw', raw], check=True, stdout=subprocess.DEVNULL)
frames = np.memmap(raw, dtype=np.uint8, mode='r').reshape(-1, H, W, 3)
enc = subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', '%dx%d' % (W, H), '-r', str(FPS), '-i', '-',
                        '-an', '-vf', 'scale=out_color_matrix=bt709:out_range=tv,format=yuv420p', '-c:v', 'libx264', '-preset', 'veryslow',
                        '-crf', '21', '-profile:v', 'high', '-level', '4.0', '-g', '90', '-x264-params', 'aq-mode=3:aq-strength=0.9',
                        '-color_primaries', 'bt709', '-color_trc', 'bt709', '-colorspace', 'bt709', '-color_range', 'tv',
                        '-movflags', '+faststart', os.path.join(out, 'cover-white-loop.mp4')], stdin=subprocess.PIPE)
full = img.copy()
for f in range(frames.shape[0]):
    full[Y0:Y0 + H, X0:X0 + W] = frames[f]
    enc.stdin.write(np.ascontiguousarray(whiten(full, g, mk=mk)[Y0:Y0 + H, X0:X0 + W]).tobytes())
enc.stdin.close(); enc.wait()
os.remove(raw)
print('frames:', frames.shape[0], '| still and loop written to', out)
