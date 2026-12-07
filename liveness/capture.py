#!/usr/bin/env python3
"""
Record labelled IR flash-challenge samples for liveness thresholds / model training.

  python3 liveness/capture.py real          # you, looking at the laptop
  python3 liveness/capture.py print-color   # a colour print of your face held up
  python3 liveness/capture.py print-bw      # black-and-white (laser) print
  python3 liveness/capture.py phone-photo   # a photo of you on a phone screen
  python3 liveness/capture.py phone-video   # a video of you playing on a phone
  options: -n 15 (samples)   --dir ~/ir-liveness (dataset)

Between samples, move a little (distance, angle, glasses on/off, room light on/off):
variety is what makes the thresholds and model generalise.
"""
import argparse, json, os, sys, time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import irlive

LABELS = ["real", "print-color", "print-bw", "phone-photo", "phone-video", "other-spoof"]

ap = argparse.ArgumentParser()
ap.add_argument("label", choices=LABELS)
ap.add_argument("-n", type=int, default=15)
ap.add_argument("--dir", default=os.path.expanduser("~/ir-liveness"))
ap.add_argument("--gap", type=float, default=1.5, help="seconds between samples")
a = ap.parse_args()

out = os.path.join(a.dir, a.label)
os.makedirs(out, exist_ok=True)
cap = irlive.open_camera()
em = irlive.Emitter()
ok = 0
try:
    print(f"Recording {a.n} '{a.label}' samples into {out}")
    for i in range(a.n):
        feats, crops, pattern, frames = irlive.run_challenge(cap, em)
        stamp = time.strftime("%Y%m%d-%H%M%S") + f"-{i:02d}"
        if feats is None:
            # keep what the camera saw, to check a skip really was the spoof failing
            skipdir = os.path.join(out, "skipped"); os.makedirs(skipdir, exist_ok=True)
            if frames:
                import cv2
                cv2.imwrite(os.path.join(skipdir, stamp + ".png"), frames[0])
            print(f"  {i + 1:2d}/{a.n}  skipped: {crops}")
        else:
            ok += 1
            np.savez_compressed(os.path.join(out, stamp + ".npz"), crops=crops, pattern=np.array(pattern),
                                feats=json.dumps(feats))
            print(f"  {i + 1:2d}/{a.n}  " + "  ".join(f"{k}={v:.2f}" for k, v in feats.items()))
        time.sleep(a.gap)
finally:
    em.close()
    cap.release()
print(f"saved {ok}/{a.n} samples")
