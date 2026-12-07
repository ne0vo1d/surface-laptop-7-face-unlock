#!/usr/bin/env python3
"""
Summarise the IR liveness dataset and fit a small classifier.

  python3 liveness/analyze.py [--dir ~/ir-liveness] [--save model.json]

Per feature: range for real faces vs each spoof type, and how well a single threshold
separates real from all spoofs. Then a logistic regression on the features, scored
with leave-one-session-out style hold-out (by capture minute), so the reported
accuracy isn't just memorised samples. Sequences where no face was found never
reach here: a spoof that isn't even detected as a face already fails Howdy.
"""
import argparse, glob, json, os

import numpy as np

FEATS = ["pattern_r", "depth_ratio", "shade_corr", "resp_cv", "nose_cheek", "glint_min", "glint_max"]

ap = argparse.ArgumentParser()
ap.add_argument("--dir", default=os.path.expanduser("~/ir-liveness"))
ap.add_argument("--save", help="write the fitted model (json) here")
a = ap.parse_args()

rows = []
for f in sorted(glob.glob(os.path.join(a.dir, "*", "*.npz"))):
    z = np.load(f)
    ft = json.loads(str(z["feats"]))
    label = os.path.basename(os.path.dirname(f))
    session = os.path.basename(f)[:13]          # YYYYmmdd-HHMM
    rows.append((label, session, [ft[k] for k in FEATS]))
if not rows:
    raise SystemExit(f"no samples in {a.dir}")

labels = sorted({r[0] for r in rows}, key=lambda l: (l != "real", l))
X = np.array([r[2] for r in rows], float)
y = np.array([r[0] == "real" for r in rows], int)
sess = np.array([r[0] + "/" + r[1] for r in rows])
print("samples: " + ", ".join(f"{l} {sum(r[0] == l for r in rows)}" for l in labels))

print("\nper-feature ranges (min / median / max)")
print(f"{'feature':12s}" + "".join(f"{l:>24s}" for l in labels) + "   best split")
for j, k in enumerate(FEATS):
    line = f"{k:12s}"
    for l in labels:
        v = X[[r[0] == l for r in rows], j]
        line += f"{v.min():8.2f}{np.median(v):8.2f}{v.max():8.2f}"
    if y.min() != y.max():
        best = (0, None, None)
        for t in np.unique(X[:, j]):
            for sign in (1, -1):
                pred = (sign * X[:, j] >= sign * t).astype(int)
                acc = (pred == y).mean()
                if acc > best[0]:
                    best = (acc, t, ">=" if sign == 1 else "<=")
        line += f"   real if {k} {best[2]} {best[1]:.2f}: {100 * best[0]:.0f}%"
    print(line)

if y.min() == y.max():
    print("\nonly one class so far: capture some spoofs to fit a classifier")
    raise SystemExit


def fit(Xt, yt, l2=1.0, it=3000, lr=0.1):
    mu, sd = Xt.mean(0), Xt.std(0) + 1e-6
    Z = (Xt - mu) / sd
    w, b = np.zeros(Z.shape[1]), 0.0
    for _ in range(it):
        p = 1 / (1 + np.exp(-(Z @ w + b)))
        w -= lr * (Z.T @ (p - yt) / len(yt) + l2 * w / len(yt))
        b -= lr * (p - yt).mean()
    return mu, sd, w, b


def prob(model, Xs):
    mu, sd, w, b = model
    return 1 / (1 + np.exp(-(((Xs - mu) / sd) @ w + b)))


# hold out one capture session at a time
pred = np.zeros(len(y))
for s in np.unique(sess):
    te = sess == s
    if y[~te].min() == y[~te].max():
        pred[te] = np.nan
        continue
    pred[te] = prob(fit(X[~te], y[~te]), X[te])
ok = ~np.isnan(pred)
print("\nlogistic regression, held-out by session:")
for l in labels:
    m = ok & np.array([r[0] == l for r in rows])
    if m.any():
        want = 1 if l == "real" else 0
        acc = ((pred[m] >= 0.5).astype(int) == want).mean()
        print(f"  {l:12s} {100 * acc:5.1f}% correct  (n={m.sum()})")

model = fit(X, y)
print("\nweights (standardised): " + ", ".join(f"{k} {w:+.2f}" for k, w in zip(FEATS, model[2])))
if a.save:
    json.dump({"features": FEATS, "mu": model[0].tolist(), "sd": model[1].tolist(),
               "w": model[2].tolist(), "b": model[3]}, open(a.save, "w"), indent=1)
    print("saved", a.save)
