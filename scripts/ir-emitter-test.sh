#!/bin/bash
# Check the IR flood emitter, or find which VD55G0 GPIO drives it on another model.
# Streams the IR camera with the emitter off, on each sensor GPIO 0-3, then off again,
# and compares face (centre) vs background (top) brightness. Sit facing the laptop,
# ideally in a dark room:
#   sudo ./scripts/ir-emitter-test.sh
# On the Surface Laptop 7 (Intel) only the gpio1 round should light your face.
# The emitter lights near objects (your face) much more than the far wall, so the
# face/background ratio jumps for the right GPIO even though auto-exposure evens out
# overall brightness. A phone camera on the bezel also shows the emitter glowing.
set -uo pipefail
[ "$(id -u)" = 0 ] || { echo "run with sudo"; exit 1; }
P=/sys/module/vd55g0/parameters
[ -w $P/ir_led_gpio ] || { echo "vd55g0 params not writable: install surface-sl7-fixes 1.2 again and reboot"; exit 1; }
O=$(getent passwd "${SUDO_USER:-root}" | cut -d: -f6)/ir-emitter-test
rm -rf "$O"; mkdir -p "$O"
LOG=$O/result.txt
exec > >(tee "$LOG") 2>&1
echo 'file drivers/media/i2c/vd55g0.c +p' > /sys/kernel/debug/dynamic_debug/control 2>/dev/null

ID=$(cam -l 2>/dev/null | sed -n "s/^\([0-9]*\): 'vd55g0'.*/\1/p")
[ -n "$ID" ] || { echo "IR camera not listed by libcamera"; exit 1; }

grab() {  # <label>
  mkdir -p "$O/$1"
  timeout 20 cam -c "$ID" --capture=30 --stream role=viewfinder --file="$O/$1/f-#.ppm" >/dev/null 2>&1
  python3 -I - "$O/$1" "$1" <<'EOF'
import sys, glob, statistics as st
fs = sorted(glob.glob(sys.argv[1] + "/f-*.ppm"))[-10:]
if not fs: print(f"{sys.argv[2]}: no frames"); sys.exit()
face, back = [], []
for f in fs:
    d = open(f, "rb").read(); hdr = d.split(b"\n", 3); w = int(hdr[1].split()[0]); px = hdr[3]
    W = w * 3; h = len(px) // W
    region = lambda y0, y1, x0, x1: st.mean(px[y*W + x0*3 + k] for y in range(y0, y1, 6) for k in range(0, (x1-x0)*3, 21))
    face.append(region(h*45//100, h*75//100, w*35//100, w*65//100))   # centre: you
    back.append(region(h*10//100, h*30//100, w*25//100, w*75//100))   # top: ceiling/wall
print(f"{sys.argv[2]:9s} face {st.mean(face):6.1f}  background {st.mean(back):6.1f}  ratio {st.mean(face)/max(st.mean(back),1):.2f}")
EOF
  journalctl -k -b --no-pager -n 80 | grep -E 'stream on: IR|exposure max|applied exposure' | tail -3
}

OLD_G=$(cat $P/ir_led_gpio); OLD_F=$(cat $P/ir_flash_default)
for g in -1 0 1 2 3 -1; do
  echo $g > $P/ir_led_gpio
  [ "$g" -ge 0 ] && echo Y > $P/ir_flash_default || echo N > $P/ir_flash_default
  label=$([ "$g" -ge 0 ] && echo "gpio$g" || echo "off")
  [ -d "$O/$label" ] && label="${label}-again"
  echo "== $label"; sleep 1
  grab "$label"
done
echo "$OLD_G" > $P/ir_led_gpio; echo "$OLD_F" > $P/ir_flash_default   # restore
chown -R "${SUDO_USER:-root}": "$O"
echo "results in $LOG"
