#!/bin/bash
# Turn the IR flash-challenge liveness check (irflash rubberstamp) on or off in Howdy.
# "on" runs a real face check afterwards and reverts if you don't pass it.
#   sudo ./scripts/enable-liveness.sh on      (min_pattern / min_depth can be passed as env vars)
#   sudo ./scripts/enable-liveness.sh off
set -uo pipefail
[ "$(id -u)" = 0 ] || { echo "run with sudo"; exit 1; }
USR=${SUDO_USER:?run with sudo from your own account}
CFG=/etc/howdy/config.ini
[ -f /usr/lib/howdy/rubberstamps/irflash.py ] || { echo "irflash stamp not installed: rebuild Howdy with scripts/install-howdy.sh (pkgrel 1.2+)"; exit 1; }
MODE=${1:-on}
RULE="irflash	4s	failsafe	min_pattern=${MIN_PATTERN:-0.9}	min_depth=${MIN_DEPTH:-1.5}"

setcfg() {  # <enabled true|false> <stamp rule> <verbose true|false>
  python3 -I - "$CFG" "$1" "$2" "$3" <<'EOF'
import sys, re
p, enabled, rule, verbose = sys.argv[1:5]
s = open(p).read()
sec = re.search(r"(?ms)^\[rubberstamps\]\n(.*?)(?=^\[|\Z)", s)
assert sec, "no [rubberstamps] section"
body = sec.group(1)
body = re.sub(r"(?m)^enabled\s*=.*$", "enabled = " + enabled, body, count=1)
# stamp_rules = followed by indented continuation lines
body = re.sub(r"(?m)^stamp_rules\s*=.*(?:\n[ \t]+\S.*)*", "stamp_rules =\n\t" + rule, body, count=1)
s = s[:sec.start(1)] + body + s[sec.end(1):]
s, n = re.subn(r"(?m)^verbose_stamps\s*=.*$", "verbose_stamps = " + verbose, s, count=1)
if not n:
    s = re.sub(r"(?m)^\[debug\]\n", "[debug]\nverbose_stamps = " + verbose + "\n", s, count=1)
open(p, "w").write(s)
EOF
}

case $MODE in
  off) setcfg false "$RULE" false; echo "liveness check off"; exit 0 ;;
  on)  ;;
  *)   echo "usage: $0 [on|off]"; exit 1 ;;
esac

cp "$CFG" "$CFG.pre-liveness"
setcfg true "$RULE" true
echo "== Face + liveness check: look at the laptop (the emitter will flicker)"
LIBCAMERA_LOG_LEVELS='*:FATAL' python3 /usr/lib/howdy/compare.py "$USR" 2>&1 | grep -E 'irflash|rubber|Stamp|stamp' | grep -v 'Sending command'
rc=${PIPESTATUS[0]}
setcfg true "$RULE" false          # quiet again
case $rc in
  0)  echo "passed: liveness check is ON ($RULE)" ;;
  15) echo "you were matched but rejected as not live: reverting"; cp "$CFG.pre-liveness" "$CFG"; exit 1 ;;
  *)  echo "face check failed (exit $rc), reverting"; cp "$CFG.pre-liveness" "$CFG"; exit 1 ;;
esac
