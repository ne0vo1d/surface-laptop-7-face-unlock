#!/bin/bash
# Build and install the surface-sl7-fixes DKMS package (battery/AC, speakers, mic,
# webcam, IR camera + IR emitter) for linux-surface 7.3.x kernels, then rebuild the
# initramfs. Reboot afterwards: ipu-bridge and vd55g0 can't be swapped while loaded.
#
#   sudo ./scripts/install-kernel-modules.sh            # current kernel
#   sudo ./scripts/install-kernel-modules.sh <kver>     # a specific installed kernel
#
# Uninstall: sudo dkms remove surface-sl7-fixes/1.2 --all && sudo limine-mkinitcpio
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "run with sudo"; exit 1; }
REPO=$(cd "$(dirname "$0")/.." && pwd)
SRC=$REPO/dkms/surface-sl7-fixes
VER=$(sed -n 's/^PACKAGE_VERSION="\(.*\)"/\1/p' "$SRC/dkms.conf")
KV=${1:-$(uname -r)}
DST=/usr/src/surface-sl7-fixes-$VER

[[ $KV =~ ^7\.3\..*-surface$ ]] || { echo "kernel $KV is not a 7.3.x linux-surface kernel; this package is built for those only"; exit 1; }
[ -d "/usr/lib/modules/$KV/build" ] || { echo "kernel headers for $KV missing (install linux-surface-headers)"; exit 1; }
command -v dkms >/dev/null || { echo "dkms not installed (pacman -S dkms)"; exit 1; }

dkms remove "surface-sl7-fixes/$VER" --all 2>/dev/null || true
rm -rf "$DST"
cp -r "$SRC" "$DST"
dkms add "surface-sl7-fixes/$VER"
dkms install "surface-sl7-fixes/$VER" -k "$KV"
dkms status surface-sl7-fixes
for m in surface_aggregator_registry snd-soc-sdw-utils ov02c10 intel-ipu7-isys ipu-bridge vd55g0; do
  echo "  $m -> $(modinfo -k "$KV" -n "$m")"
done

# Omarchy puts surface_aggregator_registry in the initramfs, so rebuild it or the
# stock module (no battery support) wins at boot.
if command -v limine-mkinitcpio >/dev/null; then limine-mkinitcpio; else mkinitcpio -P; fi
echo "Done. Reboot to load the new modules, then check: cam -l   (expect 'vd55g0')"
