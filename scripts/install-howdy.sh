#!/bin/bash
# Build and install Howdy 3.0.2 with the gstreamer recorder patch, point it at the
# Surface Laptop 7 IR camera through libcamera, and enrol your face.
# Run as your normal user (makepkg refuses root); sudo is used where needed.
#   ./scripts/install-howdy.sh
# Does not touch PAM; see enable-pam.sh.
set -euo pipefail
[ "$(id -u)" != 0 ] || { echo "run as your normal user, not root"; exit 1; }
REPO=$(cd "$(dirname "$0")/.." && pwd)

sudo pacman -S --needed --noconfirm python-opencv gst-plugin-libcamera base-devel git meson ninja
if ! pacman -Q python-dlib >/dev/null 2>&1; then
  command -v yay >/dev/null || { echo "python-dlib comes from the AUR; install it with your AUR helper first"; exit 1; }
  echo "Building python-dlib from the AUR (10-20 minutes)..."
  yay -S --asdeps --needed --noconfirm python-dlib
fi

BUILD=$(mktemp -d)
trap 'rm -rf "$BUILD"' EXIT
cp "$REPO"/howdy/* "$BUILD"/
cp "$REPO"/liveness/irlive.py "$REPO"/liveness/irflash.py "$BUILD"/   # liveness stamp
(cd "$BUILD" && makepkg -si --noconfirm)

CAM_ID=$(cam -l 2>/dev/null | sed -n "s/^[0-9]*: 'vd55g0' (\(.*\))$/\1/p")
[ -n "$CAM_ID" ] || { echo "IR camera not found by libcamera (cam -l). Install the kernel modules and reboot first."; exit 1; }
# GStreamer's parser eats one backslash, so double them in the camera id.
GST_ID=${CAM_ID//\\/\\\\}
PIPE="libcamerasrc camera-name=$GST_ID ! video/x-raw,width=636,height=604 ! videoconvert ! video/x-raw,format=GRAY8 ! appsink drop=true max-buffers=1"

CFG=/etc/howdy/config.ini
sudo cp -n "$CFG" "$CFG.orig"
sudo python3 -I - "$CFG" "$PIPE" <<'EOF'
import sys, re
p, pipe = sys.argv[1], sys.argv[2]
s = open(p).read()
for key, val in (("device_path", pipe), ("recording_plugin", "gstreamer")):
    s, n = re.subn(rf"(?m)^{key}\s*=.*$", lambda m: f"{key} = {val}", s, count=1)
    assert n == 1, key
open(p, "w").write(s)
EOF
grep -E '^(device_path|recording_plugin)' "$CFG"

echo; echo "== Enrolling $USER: look at the laptop"
sudo env LIBCAMERA_LOG_LEVELS='*:FATAL' howdy -U "$USER" -y add
sudo howdy -U "$USER" list
echo "Next: sudo ./scripts/enable-pam.sh   (face unlock for sudo, password kept as fallback)"
