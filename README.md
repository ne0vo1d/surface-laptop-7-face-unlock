# Windows Hello face unlock on the Surface Laptop 7 (Intel) with Omarchy

Face unlock with the built-in Windows Hello IR camera on the Intel Surface Laptop 7 (Core Ultra 200V, `MSHW0551`), running [Omarchy](https://omarchy.org) with the [linux-surface](https://github.com/linux-surface/linux-surface) 7.3.x kernel. The laptop has no fingerprint reader, so this is its only biometric option.

| Feature | Status |
|---|---|
| IR camera (ST VD55G0, ACPI `SMO55F0`) | Working, 636×604 at about 60 fps through libcamera |
| IR flood emitter | Working: sensor GPIO 1 in strobe mode, exposure capped at half a frame |
| [Howdy](https://github.com/boltgolt/howdy) face unlock for `sudo` | Working, password still works as fallback |
| Howdy face unlock on the Omarchy lock screen | Working: press Space, or Enter on an empty field |
| IR flash-challenge liveness check | Working: the emitter flashes a random pattern, the face must follow it and show depth falloff |

The kernel package also carries the other Surface Laptop 7 fixes from [sl7-linux-enablement](https://github.com/richiemort79/sl7-linux-enablement), ported to 7.3: battery and AC, speakers and microphone, and the webcam.

> **Tested on one machine:** Surface Laptop 7 (Intel), Omarchy 4.6, kernel `7.3.6-arch1-1-surface`. The Surface Pro 9 and Surface Pro 11 (Intel) use the same IR sensor (`SMO55F0`) and may work too. Run `scripts/ir-emitter-test.sh` to find which GPIO drives the emitter on those. Reports welcome.

## Install

Clone the repo, then run the steps in order. Every step can be undone; see [Uninstall](#uninstall).

```bash
git clone <this repo> && cd <repo>

# 1. Kernel modules (DKMS) + initramfs, then reboot
sudo ./scripts/install-kernel-modules.sh
sudo reboot

# 2. Check the IR camera is there
cam -l                          # expect: 'vd55g0' (\_SB_.PC00.I2C3.CAM3)

# 3. Howdy with the gstreamer recorder, then enrol your face (run as yourself, not root)
./scripts/install-howdy.sh      # builds python-dlib from the AUR the first time: 10-20 min

# 4. Face unlock for sudo (password kept as fallback)
sudo ./scripts/enable-pam.sh

# 5. Face unlock on the Omarchy lock screen, with Space to trigger it
sudo ./scripts/enable-pam.sh lock
./scripts/enable-lock-space.sh

# 6. Liveness check (optional, recommended): reverts itself if your real face fails it
sudo ./scripts/enable-liveness.sh on
```

Test `sudo` in a **new** terminal (`sudo -k; sudo true`), because sudo caches your password for a few minutes in the old one. To test the lock screen, lock it, press Space and look at the laptop.

### Troubleshooting

- **No face found or frames too dark:** run `sudo ./scripts/ir-emitter-test.sh` in a dim room. Only the `gpio1` round should light your face, and a phone camera pointed at the top edge of the screen shows the emitter glowing purple.
- **Check what Howdy's detector sees:** run `python3 ./scripts/face-check.py`. It saves sample frames to `~/face-check`.
- **Driver details:** `sudo dmesg | grep vd55g0`. Dynamic debug logs the exposure cap and the exposure actually used:
  ```
  echo 'file drivers/media/i2c/vd55g0.c +p' | sudo tee /sys/kernel/debug/dynamic_debug/control
  ```

## How it works

### Hardware

From the decompiled DSDT:

- **Sensor:** `\_SB.PC00.I2C3.CAM3`, `_HID "SMO55F0"`, I2C address `0x10`, 1 MIPI lane.
- **Power/control:** an `INT3472` discrete controller (`ICL1`), 12 MHz clock. Its GPIO table:

| Pin | Type | Meaning |
|---|---|---|
| 32 | `0x0B` | power enable → `avdd` |
| 8 | `0x10` | DOVDD → `dovdd` (mainline handles this type) |
| 9 | `0x00` | reset |
| 10 | `0x0D` | "privacy LED": a visible white camera-in-use LED, **not** the IR emitter |

- **No LED driver chip:** the camera's I2C `_DSM` lists the sensor only. The IR flood emitter is driven by the sensor's own **GPIO 1** in strobe mode.

### Kernel fixes

The base is the out-of-tree `vd55g0.c` from [linux-surface/kernel PR #164](https://github.com/linux-surface/kernel/pull/164) (Surface Pro 11 Intel). On the SL7 it failed to probe with `-121` (I2C NAK). Changes (full diff in [`patches/`](patches/)):

1. **Supply `pwr2` → `dovdd`.** `pwr2` is a name from an out-of-tree INT3472 patch. Mainline registers type `0x10` as `dovdd`, so the driver got a dummy regulator and the I/O rail stayed off.
2. **Reset GPIO requested before the endpoint lookup.** The ACPI fallback path jumped past the `reset` request, so the reset line was never released.
3. **`ipu-bridge`: add `IPU_SENSOR_CONFIG("SMO55F0", 1, 300000000)`.** It can't be hot-reloaded: once the IPU graph exists, `ipu_bridge_init()` returns early. It ships in the DKMS package and loads at boot.
4. **IR emitter: GPIO 1 strobe plus a duty-cycle cap.** ACPI has no counterpart to the device-tree `st,leds` property, so on ACPI systems the driver strobes GPIO 1 by default. The emitter's overcurrent protection cuts it if exposure runs past about half a frame. Exposure is capped at `(frame_length − 64) / 2` lines, both the auto-exposure ceiling (register `0x096c`) and manual exposure, matching [linux-surface/kernel PR #169](https://github.com/linux-surface/kernel/pull/169).
   - **Dark-room result:** face brightness 46 with the emitter off, 204 with it on. Digital gain dropped from 2048 to 337.
5. **Module parameters `ir_led_gpio` (default 1) and `ir_flash_default` (default Y).** They're writable at runtime (`/sys/module/vd55g0/parameters/`) and re-read at every stream start, because `vd55g0` can't be unloaded while the IPU holds it.

The DKMS package [`dkms/surface-sl7-fixes`](dkms/surface-sl7-fixes/) builds six modules for `^7\.3\..*-surface$`: `surface_aggregator_registry`, `snd-soc-sdw-utils`, `ov02c10`, `intel-ipu7-isys`, `ipu-bridge` and `vd55g0`. Omarchy loads `surface_aggregator_registry` from the initramfs, so the installer rebuilds it with `limine-mkinitcpio`.

### Howdy

The camera is only reachable through libcamera; there's no `/dev/video*` node with usable IR frames. Howdy 3.0.2 only opens V4L2 paths.

- **Patch:** [`howdy/gstreamer-recorder.patch`](howdy/gstreamer-recorder.patch) adds a `gstreamer` recording plugin (21 lines). `device_path` becomes a GStreamer pipeline that OpenCV opens through its GStreamer backend.
- **No background bridge:** the camera and emitter only run during a face check.
- **Packaging:** [`howdy/PKGBUILD`](howdy/PKGBUILD) is the AUR `howdy` recipe with the patch added.

```ini
# /etc/howdy/config.ini (install-howdy.sh sets this)
recording_plugin = gstreamer
device_path = libcamerasrc camera-name=\\_SB_.PC00.I2C3.CAM3 ! video/x-raw,width=636,height=604 ! videoconvert ! video/x-raw,format=GRAY8 ! appsink drop=true max-buffers=1
```

The double backslash is needed: GStreamer's parser eats one.

### Omarchy

- **`sudo`:** `auth sufficient pam_howdy.so` at the top of `/etc/pam.d/sudo`.
- **Lock screen:** Omarchy's Quickshell lock plugin has a fingerprint conversation that only runs when `fprintd` reports prints. So Howdy goes into the password conversation, `/etc/pam.d/omarchy-lock-password`.
  - **Face match:** submitting anything unlocks.
  - **No match:** the typed text is checked as the password.
- **Space to unlock:** [`omarchy/lock-space-unlock.patch`](omarchy/lock-space-unlock.patch), applied to a clone of the lock plugin (`omarchy plugin clone omarchy.lock`). Space or Enter on an empty field starts the face check; a space typed after other characters still goes into the password.

### Liveness: the IR flash challenge

Howdy has no anti-spoofing of its own. The sensor driver can switch the emitter on and off **while streaming** (`FLASH_LED_MODE` on the sensor subdev, effective within 1–2 frames), so after Howdy matches a face, a check ([`liveness/irflash.py`](liveness/irflash.py), installed with the Howdy package) runs a challenge:

1. **Random pattern.** The emitter flashes an unpredictable on/off pattern over about 10 frames (about 1 s).
2. **Pattern check:** the face's brightness must follow the pattern (correlation ≥ 0.9). A replayed recording can't know the pattern.
3. **Depth check:** the face must brighten at least 1.5 times more than the background. Emitter light falls off with the square of distance, so a real face close to the camera responds far more than the room behind it; a flat picture held up does not.
4. **Exposure:** the sensor's auto-exposure is aimed darker and frozen for the challenge, so the lit face isn't clipped. Manual exposure can't be used, because libcamera's software AGC overrides it every frame.
5. **Fail-closed.** Any error, missing face or timeout denies the face login; the password still works. (Howdy itself *skips* a check that crashes, so the check catches its own errors.)

**Tested so far** (one person, one machine):

| Attack / case | Samples | Result |
|---|---|---|
| Real face: lights on/off, with and without glasses, varied distance | 45 | 45 passed. Pattern correlation 0.98–1.00, depth ratio 1.95–4.93 |
| Photo on a phone screen | 10 | Blocked: the screen looks blank in IR, no face found |
| Video on a phone screen | 5 | Blocked: same reason |
| Colour print | 10 | Blocked: the ink is transparent in IR, no face found |
| Black-and-white print | 30 | Blocked: 29 found no face; 1 false detection on blank paper, rejected by the depth check (0.79) |

**Not tested yet:** a spoof the IR camera can actually see as a face, such as a dark carbon-toner print of an infrared photo, or a mask. The depth and pattern checks are designed for those, but until they're tested, treat this as raising the bar, not closing the door.

To record your own samples (for tuning thresholds or training a model), use [`liveness/capture.py`](liveness/capture.py) and [`liveness/analyze.py`](liveness/analyze.py):

```bash
python3 liveness/capture.py real            # or print-bw, phone-photo, ...
python3 liveness/analyze.py                 # per-feature ranges + held-out classifier
```

## Caveats

- **Convenience, not high assurance, even with the liveness check.** Howdy's own documentation says it is less secure than a password and shouldn't be your only protection. Stock Howdy has no anti-spoofing at all; the IR flash challenge above adds one, but it has only been tested against attacks the IR camera can't see (phone screens, inkjet prints), not against an IR-visible fake like a carbon print or a mask. There is also none of Windows Hello's Enhanced Sign-in Security, which isolates the camera and face matching from the rest of the system. Keep it off anything critical: on a machine that needs real protection, use your password, or a security key with `omarchy setup security fido2`.
- **Failed face checks count as failed logins.** After 10 in a row on the lock screen, everything is refused for 2 minutes, password included.
- **Secure Boot:** the DKMS modules are unsigned. With Secure Boot on, sign them with an enrolled key or the kernel won't load them.
- **Kernel versions:** the package is pinned to linux-surface 7.3.x and needs porting for 7.4.
- **Lock screen updates:** the cloned lock plugin doesn't get Omarchy's future fixes to the stock one. Re-run `enable-lock-space.sh` on a fresh clone when needed.

## Uninstall

```bash
sudo ./scripts/enable-liveness.sh off                     # liveness check off
sudo ./scripts/enable-pam.sh revert                       # Howdy out of sudo + lock screen
rm -rf ~/.config/omarchy/plugins/$USER.lock && omarchy plugin enable omarchy.lock && omarchy restart shell
sudo pacman -R howdy
sudo dkms remove surface-sl7-fixes/1.2 --all && sudo limine-mkinitcpio
```

## Credits

- [richiemort79/sl7-linux-enablement](https://github.com/richiemort79/sl7-linux-enablement): Surface Laptop 7 battery, audio and webcam patches.
- [linux-surface/kernel PR #164](https://github.com/linux-surface/kernel/pull/164): the Surface Pro 11 `vd55g0` driver used as the base.
- [linux-surface/kernel PR #169](https://github.com/linux-surface/kernel/pull/169): VD55G0 support in a generic `vd55g` driver; source of the duty-cycle limit and the GPIO 1 default. It's the better long-term home for these fixes.
- [boltgolt/howdy](https://github.com/boltgolt/howdy).
- linux-surface [issue #1710](https://github.com/linux-surface/linux-surface/issues/1710): Surface Laptop 7 Intel support.

## Licence

- **Kernel code and scripts:** GPL-2.0-only, see [LICENSE](LICENSE). The kernel sources are derived from Linux and linux-surface.
- **[`howdy/`](howdy/):** the patch is offered under Howdy's MIT licence; the PKGBUILD follows the AUR package's licence.
