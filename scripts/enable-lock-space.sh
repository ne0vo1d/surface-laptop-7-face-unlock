#!/bin/bash
# Omarchy lock screen: press Space (or Enter) on an empty password field to start
# the Howdy face check. Clones the built-in lock plugin into your config (Omarchy's
# supported way to customise it), applies omarchy/lock-space-unlock.patch, and
# restarts the shell so the edited copy is loaded.
# Run as your normal user, after: sudo ./scripts/enable-pam.sh lock
#   ./scripts/enable-lock-space.sh
# Undo: rm -rf ~/.config/omarchy/plugins/$USER.lock && omarchy plugin enable omarchy.lock && omarchy restart shell
set -euo pipefail
[ "$(id -u)" != 0 ] || { echo "run as your normal user, not root"; exit 1; }
REPO=$(cd "$(dirname "$0")/.." && pwd)
CLONE=$HOME/.config/omarchy/plugins/$USER.lock

[ -d "$CLONE" ] || omarchy plugin clone omarchy.lock
if grep -q 'Key_Space' "$CLONE/LockView.qml"; then
  echo "Space-to-unlock already applied in $CLONE"
else
  patch --forward -p1 -d "$CLONE" < "$REPO/omarchy/lock-space-unlock.patch"
fi
# Hot reload keeps the previously loaded LockView; a restart picks up the edit.
omarchy restart shell
echo "Done. Lock the screen and press Space while looking at the laptop."
