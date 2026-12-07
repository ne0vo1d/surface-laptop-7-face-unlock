"""
Howdy rubberstamp: IR flash-challenge liveness check (see irlive.py).

After Howdy has matched the face, the IR emitter is flashed in a random on/off
pattern and the face must (a) follow the pattern and (b) brighten much more than
the background, as a real face close to the emitter does. A replayed video can't
know the pattern; a flat picture held up farther away fails the depth check.

/etc/howdy/config.ini:
  [rubberstamps]
  enabled = true
  stamp_rules =
  	irflash  4s  failsafe  min_pattern=0.9  min_depth=1.5

Fail-closed: any error, missing face or timeout denies (Howdy itself skips a stamp
that raises, which would let the login through, so errors are caught here).
"""
import os
import sys
import time

from i18n import _
from rubberstamps import RubberStamp

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class irflash(RubberStamp):
	def declare_config(self):
		self.options["min_pattern"] = 0.9
		self.options["min_depth"] = 1.5
		self.options["attempts"] = 2

	def run(self):
		try:
			return self._run()
		except Exception as e:  # fail closed
			print("irflash: error, denying: %s" % e)
			return False

	def _run(self):
		import irlive

		self.set_ui_text(_("Checking liveness"), self.UI_TEXT)
		cap = self.video_capture.internal
		emitter = irlive.Emitter()
		deadline = time.monotonic() + self.options["timeout"]
		try:
			for attempt in range(int(self.options["attempts"])):
				if time.monotonic() > deadline:
					break
				feats, why, pattern, frames = irlive.run_challenge(cap, emitter)
				if feats is None:
					if self.config.getboolean("debug", "verbose_stamps", fallback=False):
						print("irflash: attempt %d: %s" % (attempt + 1, why))
					continue
				live = (feats["pattern_r"] >= float(self.options["min_pattern"]) and
					feats["depth_ratio"] >= float(self.options["min_depth"]))
				if self.config.getboolean("debug", "verbose_stamps", fallback=False):
					print("irflash: pattern_r %.2f depth_ratio %.2f -> %s" %
						(feats["pattern_r"], feats["depth_ratio"], "live" if live else "REJECT"))
				return live
			return False
		finally:
			emitter.close()
