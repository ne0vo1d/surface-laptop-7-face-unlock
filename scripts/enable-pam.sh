#!/bin/bash
# Test Howdy face matching, then (only if it matches) enable it in PAM.
# pam_howdy is "sufficient": a failed or timed-out face check falls through to the
# normal password prompt, so your password always keeps working.
#
#   sudo ./scripts/enable-pam.sh          sudo
#   sudo ./scripts/enable-pam.sh lock     Omarchy lock screen (omarchy-lock-password)
#   sudo ./scripts/enable-pam.sh revert   remove Howdy from both
set -uo pipefail
[ "$(id -u)" = 0 ] || { echo "run with sudo"; exit 1; }
USR=${SUDO_USER:?run with sudo from your own account}
SUDO_PAM=/etc/pam.d/sudo
LOCK_PAM=/etc/pam.d/omarchy-lock-password
LINE="auth		sufficient	pam_howdy.so"

case "${1:-sudo}" in
  revert)
    for f in "$SUDO_PAM" "$LOCK_PAM"; do
      [ -f "$f" ] && sed -i '/pam_howdy\.so/d' "$f" && echo "removed Howdy from $f"
    done
    exit 0 ;;
  lock) PAM=$LOCK_PAM ;;
  sudo) PAM=$SUDO_PAM ;;
  *) echo "usage: $0 [sudo|lock|revert]"; exit 1 ;;
esac
[ -f "$PAM" ] || { echo "$PAM not found"; exit 1; }

echo "== Face check: look at the laptop"
LIBCAMERA_LOG_LEVELS='*:FATAL' python3 /usr/lib/howdy/compare.py "$USR" 2>&1 | grep -v 'WARN:0'
rc=${PIPESTATUS[0]}
case $rc in
  0)  echo "match: OK" ;;
  10) echo "no face model for $USR (run install-howdy.sh)"; exit 1 ;;
  11) echo "timed out without a match"; exit 1 ;;
  13) echo "frames too dark: is the IR emitter lit? (scripts/ir-emitter-test.sh)"; exit 1 ;;
  *)  echo "compare failed, exit $rc"; exit 1 ;;
esac

if grep -q pam_howdy "$PAM"; then
  echo "Howdy already enabled in $PAM"
else
  cp -n "$PAM" "$PAM.pre-howdy"
  sed -i "1a $LINE" "$PAM"
  echo "enabled Howdy in $PAM (backup $PAM.pre-howdy)"
fi
cat "$PAM"
