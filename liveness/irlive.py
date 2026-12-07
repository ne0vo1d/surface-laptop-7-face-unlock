"""
IR flash-challenge liveness for the ST VD55G0 IR camera (Surface Laptop 7 Intel and
similar). The emitter is switched on/off in a random pattern while streaming
(V4L2 FLASH_LED_MODE on the sensor subdev, takes effect within 1-2 frames) and the
face's response is measured:

  pattern   face brightness must follow the random pattern (defeats replayed video)
  depth     a real face is close to the emitter: it brightens far more than the
            background (inverse-square falloff)
  shading   the emitter sits next to the lens, ambient light does not: on a real 3D
            face the emitter-only image (on - off) is shaded differently from the
            ambient image; on a flat print both show the same printed shading
  glints    real eyes show small specular highlights only while the emitter is on

Used by capture.py (dataset), analyze.py (thresholds / model) and the Howdy
rubberstamp. Needs python-opencv with GStreamer, gst-plugin-libcamera, python-dlib.
"""
import fcntl, glob, os, random, struct, time

import cv2
import numpy as np

VIDIOC_S_CTRL = 0xC008561C            # _IOWR('V', 28, struct v4l2_control)
V4L2_CID_FLASH_LED_MODE = 0x009C0901  # 0 = none, 1 = flash (strobe)
V4L2_CID_AUTO_EXPOSURE_BIAS = 0x009A0913  # vd55g0: AE target, menu index 0-12, default 6
V4L2_CID_3A_LOCK = 0x009A091B             # bit 0 = freeze exposure
AE_BIAS_DEFAULT = 6
# libcamera's software AGC rewrites manual exposure/gain every frame, so the challenge
# keeps the sensor's own AE, aims it darker so the emitter-lit face isn't clipped,
# and freezes it while the pattern runs.
DLIB_DATA = "/usr/share/dlib-data"
DEFAULT_PIPE = (r"libcamerasrc camera-name=\\_SB_.PC00.I2C3.CAM3 ! video/x-raw,width=636,height=604 ! "
                "videoconvert ! video/x-raw,format=GRAY8 ! appsink drop=true max-buffers=1")
CROP = 64                             # saved face crop size (for the trained model)


def find_subdev(name="vd55g0"):
    for d in glob.glob("/sys/class/video4linux/v4l-subdev*"):
        try:
            if open(d + "/name").read().startswith(name):
                return "/dev/" + os.path.basename(d)
        except OSError:
            pass
    raise RuntimeError("vd55g0 subdev not found")


class Emitter:
    def __init__(self, subdev=None):
        self.fd = os.open(subdev or find_subdev(), os.O_RDWR)

    def ctrl(self, cid, value):
        fcntl.ioctl(self.fd, VIDIOC_S_CTRL, struct.pack("Ii", cid, int(value)))

    def set(self, on):
        self.ctrl(V4L2_CID_FLASH_LED_MODE, 1 if on else 0)

    def exposure(self, bias=None, lock=False):
        if bias is not None:
            self.ctrl(V4L2_CID_AUTO_EXPOSURE_BIAS, bias)
        self.ctrl(V4L2_CID_3A_LOCK, 1 if lock else 0)

    def close(self):
        try:                          # leave it as Howdy expects: emitter on, normal AE
            self.exposure(AE_BIAS_DEFAULT, lock=False)
            self.set(True)
        finally:
            os.close(self.fd)


def random_pattern(slots=10, rng=random.SystemRandom()):
    """Unpredictable on/off pattern, starts on (to find the face), >=3 of each."""
    while True:
        p = [1] + [rng.randint(0, 1) for _ in range(slots - 1)]
        if 3 <= sum(p) <= slots - 3:
            return p


def capture_sequence(cap, emitter, pattern, settle=2, keep=2):
    """Per slot: set the emitter, drop `settle` frames, keep `keep`. Returns (frames, states)."""
    frames, states = [], []
    for s in pattern:
        emitter.set(s)
        for _ in range(settle):
            cap.read()
        for _ in range(keep):
            ok, f = cap.read()
            if ok:
                frames.append(f if f.ndim == 2 else cv2.cvtColor(f, cv2.COLOR_BGR2GRAY))
                states.append(s)
    return frames, np.array(states)


_det = _pose = None


def _models():
    global _det, _pose
    if _det is None:
        import dlib
        _det = dlib.get_frontal_face_detector()
        _pose = dlib.shape_predictor(DLIB_DATA + "/shape_predictor_5_face_landmarks.dat")
    return _det, _pose


def locate_face(img):
    """Face box (x0,y0,x1,y1) and 5 landmarks [(x,y)] on an emitter-on frame, or None."""
    det, pose = _models()
    g = cv2.createCLAHE(2.0, (8, 8)).apply(img)
    faces = det(g, 1)
    locate_face.last_count = len(faces)
    if len(faces) != 1:
        return None
    r = faces[0]
    lm = pose(g, r)
    pts = [(lm.part(i).x, lm.part(i).y) for i in range(5)]
    h, w = img.shape
    box = (max(r.left(), 0), max(r.top(), 0), min(r.right(), w), min(r.bottom(), h))
    return box, pts


def _region_mean(a, x0, y0, x1, y1):
    x0, y0, x1, y1 = (int(round(v)) for v in (x0, y0, x1, y1))
    sub = a[max(y0, 0):max(y1, 1), max(x0, 0):max(x1, 1)]
    return float(sub.mean()) if sub.size else 0.0


def features(frames, states):
    """Liveness features for one challenge. Returns (dict, crops) or (None, reason)."""
    if len(frames) < 8 or states.min() == states.max():
        return None, "too few frames"
    on = np.mean([f for f, s in zip(frames, states) if s], axis=0).astype(np.float32)
    off = np.mean([f for f, s in zip(frames, states) if not s], axis=0).astype(np.float32)
    loc = locate_face(on.astype(np.uint8))
    if loc is None:
        n = getattr(locate_face, "last_count", 0)
        return None, ("no face found" if n == 0 else f"{n} faces found")
    (x0, y0, x1, y1), pts = loc
    fw, fh = x1 - x0, y1 - y0
    h, w = on.shape

    # 1. pattern: per-frame face brightness vs the emitter pattern
    face_series = np.array([_region_mean(f, x0, y0, x1, y1) for f in frames])
    pattern_r = float(np.corrcoef(face_series, states)[0, 1]) if face_series.std() > 0 else 0.0

    # 2. depth: face vs background gain (background = everything outside 1.6x the face box)
    mask = np.ones_like(on, bool)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    mask[int(max(cy - fh * .8, 0)):int(min(cy + fh * .8, h)), int(max(cx - fw * .8, 0)):int(min(cx + fw * .8, w))] = False
    face_on, face_off = _region_mean(on, x0, y0, x1, y1), _region_mean(off, x0, y0, x1, y1)
    bg_on, bg_off = float(on[mask].mean()), float(off[mask].mean())
    face_delta, bg_delta = face_on - face_off, bg_on - bg_off
    depth_ratio = face_delta / max(abs(bg_delta), 1.0)

    # 3. shading: emitter-only image vs ambient image inside the face
    d = on - off
    fd = cv2.resize(d[y0:y1, x0:x1], (16, 16), interpolation=cv2.INTER_AREA).ravel()
    fo = cv2.resize(off[y0:y1, x0:x1], (16, 16), interpolation=cv2.INTER_AREA).ravel()
    shade_corr = float(np.corrcoef(fd, fo)[0, 1]) if fd.std() > 0 and fo.std() > 0 else 1.0
    resp = d[y0:y1, x0:x1] / (off[y0:y1, x0:x1] + 8.0)
    resp16 = cv2.resize(resp, (16, 16), interpolation=cv2.INTER_AREA)
    resp_cv = float(resp16.std() / max(abs(resp16.mean()), 1e-3))

    # nose (landmark 4) vs outer cheeks, emitter-only light: closer + facing the lens on a real face
    (rx_o, ry_o), (rx_i, _), (lx_o, ly_o), (lx_i, _), (nx, ny) = pts
    r = max(fw * 0.06, 3)
    nose = _region_mean(d, nx - r, ny - 2 * r, nx + r, ny)
    cheek_l = _region_mean(d, lx_o - r, ly_o + 2 * r, lx_o + r, ly_o + 4 * r)
    cheek_r = _region_mean(d, rx_o - r, ry_o + 2 * r, rx_o + r, ry_o + 4 * r)
    nose_cheek = nose / max((cheek_l + cheek_r) / 2, 1.0)

    # 4. glints: brightest emitter-only spot in each eye box relative to its surroundings
    def glint(xa, xb, y):
        ex0, ex1 = min(xa, xb), max(xa, xb)
        pad = max((ex1 - ex0) * 0.3, 3)
        box = d[int(max(y - pad, 0)):int(y + pad), int(max(ex0 - pad, 0)):int(ex1 + pad)]
        return float(box.max() - np.median(box)) if box.size else 0.0
    glint_l, glint_r = glint(lx_o, lx_i, ly_o), glint(rx_o, rx_i, ry_o)

    feats = {
        "pattern_r": pattern_r, "depth_ratio": depth_ratio, "face_delta": face_delta,
        "bg_delta": bg_delta, "shade_corr": shade_corr, "resp_cv": resp_cv,
        "nose_cheek": nose_cheek, "glint_min": min(glint_l, glint_r),
        "glint_max": max(glint_l, glint_r), "face_w": float(fw),
    }
    sq = lambda a: cv2.resize(a[y0:y1, x0:x1], (CROP, CROP), interpolation=cv2.INTER_AREA)
    crops = np.stack([sq(on), sq(off), sq(d)]).astype(np.float32)   # model input
    return feats, crops


def open_camera(pipe=None):
    os.environ["LIBCAMERA_LOG_LEVELS"] = "*:FATAL"
    cap = cv2.VideoCapture(pipe or DEFAULT_PIPE, cv2.CAP_GSTREAMER)
    if not cap.isOpened():
        raise RuntimeError("could not open the IR camera pipeline")
    return cap


def run_challenge(cap, emitter, warmup=25, slots=10, bias=3):
    """One complete challenge on an open camera. Returns (feats|None, crops|reason, pattern, frames).
    bias: darker AE target during warm-up (emitter on) so the lit face isn't clipped."""
    emitter.set(True)
    emitter.exposure(bias, lock=False)
    for _ in range(warmup):
        cap.read()
    emitter.exposure(lock=True)       # freeze exposure for the whole pattern
    try:
        pattern = random_pattern(slots)
        frames, states = capture_sequence(cap, emitter, pattern)
    finally:
        emitter.exposure(AE_BIAS_DEFAULT, lock=False)
        emitter.set(True)
    feats, crops = features(frames, states)
    if feats is not None:
        on = crops[0]
        feats["sat_pct"] = float(100 * (on >= 250).mean())
        feats["face_on"] = float(on.mean())
    return feats, crops, pattern, frames
