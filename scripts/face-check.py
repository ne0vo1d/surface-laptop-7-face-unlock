#!/usr/bin/env python3
# Live check of what Howdy's face detector sees on the IR camera (no root needed).
# Look straight at the screen while it runs (~8 s):  python3 ./scripts/face-check.py
# Uses the Howdy device_path pipeline if set, else the Surface Laptop 7 default.
import os, time, cv2, dlib
os.environ.setdefault("LIBCAMERA_LOG_LEVELS", "*:FATAL")
OUT = os.path.expanduser("~/face-check"); os.makedirs(OUT, exist_ok=True)
import configparser
_cfg = configparser.ConfigParser(interpolation=None); _cfg.read("/etc/howdy/config.ini")
PIPE = _cfg.get("video", "device_path", fallback="") if _cfg.get("video", "recording_plugin", fallback="") == "gstreamer" else ""
PIPE = PIPE or (r"libcamerasrc camera-name=\\_SB_.PC00.I2C3.CAM3 ! video/x-raw,width=636,height=604 ! "
        "videoconvert ! video/x-raw,format=GRAY8 ! appsink drop=true max-buffers=1")
det = dlib.get_frontal_face_detector()
clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
cap = cv2.VideoCapture(PIPE, cv2.CAP_GSTREAMER)
assert cap.isOpened(), "could not open IR camera"
print("Look straight at the screen...")
hits = 0; t0 = time.time(); i = 0
while time.time() - t0 < 8:
    ok, f = cap.read()
    if not ok: continue
    i += 1
    g = clahe.apply(f)
    faces = det(g, 1)                     # what howdy add / compare does (max_height aside)
    small = cv2.resize(g, (336, 320))     # howdy scales frames down to max_height=320
    faces_small = det(small, 1)
    hits += bool(faces)
    if i % 5 == 0 or faces:
        print(f"frame {i:3d} t={time.time()-t0:4.1f}s mean={f.mean():5.1f}  full={len(faces)}  320px={len(faces_small)}")
    if i in (5, 25, 45): cv2.imwrite(f"{OUT}/frame{i}.png", g)
cap.release()
print(f"\nface found in {hits}/{i} frames; samples in {OUT}")
