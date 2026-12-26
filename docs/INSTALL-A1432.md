# Installing Omarchy Debian (`armhf`) on iPad mini 1 Wi-Fi (`A1432` / `p105`)

> **Warning:** This is experimental low-level firmware/OS installation on a 2012 Apple A5 tablet. Because you confirmed this is a tinkering device and you are okay wiping iOS, we will maximize available storage — while noting **how the 32-bit A5 NAND layout actually works** so nothing surprises you.

---

## 0. Host Prerequisites

You need a **Linux or macOS host computer** plugged directly into your `A1432` via:
- **USB-A to Lightning cable** (or a **third-party** USB-C to Lightning cable — Apple's own USB-C to Lightning cable does **not** work reliably for DFU/checkm8).
- **One of two DFU entry methods:**
  1. **Raspberry Pi Pico** flashed with `checkm8-a5` (recommended by Orchard for repeatable cold boots; `orchard devices` shows `pwned checkm8`).
  2. **kDFU** from a jailbroken iOS install (EverPwnage on iOS 7–9.3.6 + `kloader` into a patched unencrypted iBSS).
- **Orchard CLI** installed on your host computer:
  ```bash
  curl -fsSL https://github.com/OrchardLinux/tools/releases/latest/download/install.sh | sh
  orchard doctor
  ```

---

## 1. Check Your `A1432`'s NAND Flash Chip First (Crucial!)

Apple shipped **multiple different NAND packages** inside the `A1432`. Put your iPad into DFU mode (pwned with Pico or kDFU) and run Orchard's non-destructive RAM hardware probe:

```bash
orchard run hardware-check
orchard shell
```

Inside the shell, check `dmesg | grep -i -E 'applesftl|ppn|nand'`. Your result tells you which install mode works:

| Storage / NAND Variant | Internal Linux Install | What to Do |
|---|---|---|
| **64 GB** | **Writable (`applesftl0`)** | Full internal install beside minimal iOS. |
| **16 GB SanDisk** (1056 blocks/die) | **Writable (`applesftl0`)** | Full internal install beside minimal iOS. |
| **16 GB Hynix** (1064 blocks/die) | **Read-only** | Cannot write to internal NAND yet; boot via USB live disk (`orchard launch --disk`). |
| **32 GB** / newer **16 GB** (2088 blocks/CAU) | **Unsupported PPN geometry** | Internal flash not probed yet; boot via USB live disk (`orchard launch --disk`). |

---

## 2. Maximize Free Storage & Grab Touch Calibration (`mtcal.bin`)

### Why you can't completely delete the LwVM table on A5
Unlike 64-bit iPads (A7+, which use GPT and support `orchard`'s `remove-ios` wipe), **32-bit Apple A5/A6 devices use Apple's LwVM partition table** inside iOS's flash translation layer. Orchard keeps the LwVM container intact and installs Linux (`boot` 512 MiB + `root`) into **free space on the LwVM disk** (or splits free space cleanly during `orchard install`).

To give Omarchy Debian **the maximum possible room** since you don't care about iOS data:
1. Perform a **clean DFU restore** (or downgrade to **iOS 8.4.1** using Legacy iOS Kit — also useful if you want to test untethered Project Cascadia later) and **do not sign in, restore backups, or install apps**. A fresh iOS install leaves almost the entire flash free for `omarchy-debian` (our rootfs needs ~2–4 GB minimum rather than Omarchy A's ~6.5 GB).
2. *(Recommended for crisp touch accuracy)* While iOS is still jailbroken/accessible, extract your panel's per-unit touch calibration file (`mtcal.bin`) using:
   ```bash
   orchard mixin
   ```
   The `apple-z2` driver boots without `mtcal.bin` (with a warning), but supplying it produces accurate touch tracking.

---

## 3. Install `omarchy-debian` (`v0.1.0`)

Copy the built `out/releases/v0.1.0/` directory from this VM (or download the published GitHub release archive) onto your Linux/macOS host computer, then put the iPad in pwned DFU / kDFU mode and run:

```bash
# Point Orchard directly at the local release bundle:
orchard install --release /path/to/out/releases/v0.1.0
```

During installation, Orchard will:
1. Download the `apple-armv7` kernel (`linux-orchard-apple-armv7` `.deb`), `m1n1-armv7.macho`, and device tree (`s5l8942x-p105.dtb`) from Orchard's signed `debian-armhf` repo.
2. Fetch/prepare required Apple firmware from your device's IPSW (Wi-Fi, Bluetooth, Z2 touch, `sgx543.fw`, and `sgx543-p105/gl-event.pds`).
3. Create the Linux boot and root partitions, write `root.blocks.zst`, expand ext4 to fill the partition, install the kernel `.deb` via `dpkg -i`, set the password for user `tablet`, and import your host's SSH public key.

### Fallback if your A1432 has a Read-Only Hynix or Unsupported 32 GB NAND
If `hardware-check` showed your NAND cannot be written, you can still run `omarchy-debian` over USB live-disk (NBD):
```bash
# Create an ext4 image from rootfs.tar.gz on your host and boot tethered:
orchard launch --disk /path/to/omarchy-debian.img
```

---

## 4. First Boot & Verification

Every cold start on Orchard A5 is tethered (connect USB cable, enter pwned DFU / kDFU):

```bash
orchard launch
```

`greetd` will automatically log user `tablet` into VT 1 and run `/usr/libexec/omarchy-session`.

### Verify GPU Acceleration (PowerVR SGX543MP2)
Over SSH (`ssh tablet@172.16.42.1`) or inside `foot` terminal on the iPad:
```bash
journalctl -t omarchy-session --no-pager
omarchy-sysinfo
```
- Expected success line: `GPU enabled: GPU-PROBE PASS renderer=PowerVR SGX543MP2 ...` (runs `labwc` with `WLR_RENDERER=gles2` using `/opt/orchard-mesa`).
- If `gl-event.pds` firmware is missing or the probe fails, it automatically falls back to `WLR_RENDERER=pixman` (software rendering) and logs the exact reason.

### Verify Hardware Subsystems
- **USB Gadget Link:** Host gets `172.16.42.2`, iPad is `172.16.42.1` (key-only SSH: `ssh tablet@172.16.42.1`).
- **Wi-Fi:** Tap `WIFI` / `OFFLINE` in Waybar, or run `omarchy-wifi` / `iwctl station wlan0 connect "SSID"`.
  - *Known A5 quirk:* On ~1 in 8 boots an HSIC timing race can omit `wlan0`; rebind the EHCI controller or reboot if missing.
- **Bluetooth:** Open `OMARCHY > Bluetooth` (or `sudo orchard-pair` from Orchard's kernel package for Bluetooth keyboards).
- **Audio & Buttons:** `orchard-buttons` handles Power (screen off/wake) and hardware Volume keys; speakers run through PipeWire/WirePlumber.
- **Updates:** Once connected to Wi-Fi:
  ```bash
  sudo apt update && sudo apt upgrade
  ```
  This keeps both Debian 13 `armhf` packages and Orchard's `linux-orchard-apple-armv7` kernel up to date without overwriting `/opt/orchard-mesa`.

---

## 5. Desktop Shortcuts & AI Agents

| Action | Shortcut / Touch |
|---|---|
| Omarchy Menu | `Super + Space`, **Home button**, or tap **`OMARCHY`** |
| Toggle On-Screen Keyboard | `Super + K` or tap **`KBD`** |
| Terminal (`foot`) | `Super + Return` |
| Theme Switcher (6 themes) | `Super + T` or `OMARCHY > Themes` |
| AI Agent TUI (`omarchy-agent`) | `Super + A` or `OMARCHY > AI Agents` |
| File Manager (`lf`) | `Super + E` |
| Browser (`dillo`) | `Super + B` |
| System Monitor (`btop`) | `Super + Shift + T` |
| Snap Window (Half Screen) | `Super + Shift + Arrows` |
| Switch Workspace 1–4 | `Super + 1..4` |
| Maximize / Close | `Super + F` / `Super + W` |

### Configuring `omarchy-agent`
Edit `~/.config/omarchy/agents.json` on the iPad:
- **Cloud APIs** (`openai`, `anthropic`, `gemini`, `openrouter`): export the corresponding env var (`OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY`) in `~/.bashrc` or launch via `ANTHROPIC_API_KEY=... omarchy-agent anthropic`.
- **Local Ollama on your LAN:** edit `ollama-local`'s `endpoint` to `http://<your-pc-ip>:11434/api/chat`.
- **Remote CLI Agents over SSH** (`claude`, `codex`, `agy` — which do not publish 32-bit `armhf` binaries): update `remote-devbox`'s `host` and `command`, then launch `omarchy-agent remote-devbox`.
