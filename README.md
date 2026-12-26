# Omarchy Debian (`armhf`) for iPad mini 1 (`A1432` / `p105`)

An opinionated, lightweight, **32-bit Debian 13 ("Trixie", `armhf`)** distribution modeled after [Omarchy](https://omarchy.org/) and built to conform to [Orchard Linux](https://github.com/OrchardLinux/orchard)'s v2 distribution contract for the **Apple iPad mini 1st generation Wi-Fi (`A1432` / `iPad2,5` / `p105`, Apple A5 `S5L8942X`, 512 MB RAM, PowerVR SGX543MP2 GPU)**.

> **Hardware note:** Because this project builds on an existing remote VM without your iPad plugged in, builds produced here are **schema- and ELF-verified release candidates**, not yet tested on physical hardware. See [`docs/INSTALL-A1432.md`](docs/INSTALL-A1432.md) for the exact bring-up and install flow.

## Architecture

| Layer | Choice | Why |
|---|---|---|
| Base OS | **Debian 13 "Trixie" (`armhf`)** | Official 32-bit ARM hard-float support through 2028 (LTS 2030), `systemd`, `dpkg`/`apt`. |
| Kernel & Bootloader | **Orchard `apple-armv7`** (Linux 7.4 + `m1n1-armv7`) | Installed by `orchard install` from Orchard's signed `debian-armhf` APT repo; updates via `apt upgrade`. |
| GPU Stack | **`OrchardLinux/mesa` SGX543** in `/opt/orchard-mesa` | Cross-compiled `sgx,softpipe` Gallium driver + `gpu-probe`. Isolated in `/opt/orchard-mesa` so `apt upgrade` cannot overwrite it. Falls back cleanly to `pixman` software rendering if the probe fails. |
| Compositor & Shell | **`labwc` + `waybar` + `fuzzel` + `wvkbd` + `foot` + `mako`** | Hyprland requires OpenGL ES 3.x; PowerVR SGX543MP2 supports GLES 2.0. Stock Debian `labwc` runs natively with hardware acceleration and low idle RAM. |
| Display Manager | **`greetd`** (autologin `tablet` on VT 1) | Registers `display-manager.service` so Orchard's console `orchard-keyboard` stands down automatically. |
| 512 MB RAM Survival | `zram` (`lz4`, `2× RAM`), `earlyoom`, `MemoryLow=160M`, `OOMScoreAdjust=0` | Ported from Omarchy A's A5/512 MB tuning so heavy apps get killed before `labwc`, `waybar`, PipeWire, or D-Bus. |
| NAND Tuning | `applesftl[0-9]` udev rules | `scheduler=none`, `512 KiB` read-ahead, bounded dirty writeback (`16M` / `64M`). |
| Omarchy UX | **6 Live Themes** + **`omarchy-menu`** + **`omarchy-agent`** | Unified theming across `labwc`, `waybar`, `fuzzel`, `foot`, `mako`, `nvim`, `btop`, and `tmux`; zero-dependency Python streaming AI TUI + SSH remote-agent launcher. |

## Repository Layout

```text
orchard.toml                Orchard distribution manifest (name = "omarchy-debian")
snapshot.py                 Subprocess wrapper for Orchard producers (no `import orchard`)
boot/                       OSPL boot splash & m1n1 logo generator
mesa/                       Docker armhf cross-compiler for OrchardLinux/mesa (SGX543) + gpu-probe
base/                       Debian 13 trixie armhf mmdebstrap recipe & pinned Containerfile
build_base.py               Builds base.tar.gz (native mmdebstrap or container)
overlay/                    Orchard contract units, 512 MB RAM/NAND tuning, omarchy-* tools, themes & dotfiles
build.py                    Merges base + Mesa + overlay, builds ext4 block image & v2 manifests
tools/build.py              Entry point invoked by `orchard build`
audit.py                    Verifies ELF32/ARM purity, Orchard contract, packages & manifests
tests/                      Unit tests (artwork, themes, labwc XML, agent API, shell syntax, import guard)
docs/INSTALL-A1432.md       Step-by-step installation guide for iPad mini 1 (A1432)
```

## Included `omarchy-*` Tools

- `omarchy-menu` (`Super+Space`, Home button, or `OMARCHY` bar button): Master `fuzzel` launcher for apps, agents, themes, Wi-Fi, Bluetooth, display, updates, and power.
- `omarchy-theme-set [name]` (`Super+T`): Live-switches `tokyo-night`, `catppuccin-mocha`, `gruvbox-dark`, `nord`, `kanagawa`, and `obsidian-mono` across every configured app.
- `omarchy-agent [profile]` (`Super+A`): Zero-dependency Python 3 streaming TUI supporting OpenAI, Anthropic, Gemini, OpenRouter, local Ollama, and SSH remote agents (configure `~/.config/omarchy/agents.json`).
- `omarchy-wifi` / `omarchy-bluetooth`: Touch-friendly `fuzzel` wrappers around `iwctl` and `bluetoothctl`.
- `omarchy-display` / `omarchy-autorotate`: Brightness (`brightnessctl`), manual 0/90/180/270° rotation, auto-rotate lock toggle, and `monitor-sensor` listener.
- `omarchy-kbd [toggle|show|hide]` (`Super+K` or `KBD` bar button): On-screen keyboard toggle via `wvkbd`.
- `omarchy-sysinfo`: Compact hardware, renderer, memory, zram, battery, and network card.

## Building Locally

```bash
# Install Orchard snapshot & validator venv (once)
git clone --depth 1 https://github.com/OrchardLinux/orchard.git .orchard
python3 -m venv .venv
.venv/bin/python -m pip install -e './.orchard[validate]'

# Build, assemble, and audit the full armv7 (armhf) release with Mesa SGX543
.venv/bin/python tools/build.py --platform apple-armv7 --version v0.1.0 --output out/releases/v0.1.0

# Run tests
.venv/bin/python -m unittest discover -s tests -v
```

Pass `--without-mesa-sgx` to `tools/build.py` to skip Mesa cross-compilation and ship software `pixman` rendering only.

## Installation

See [`docs/INSTALL-A1432.md`](docs/INSTALL-A1432.md).

## Credits & License

Built on the open-source hardware bring-up of [Orchard Linux](https://github.com/OrchardLinux/orchard) (and its `OrchardLinux/debian` template & `OrchardLinux/mesa` SGX543 fork), [Project Cascadia](https://github.com/rzxvx/Project-Cascadia), and upstream Debian 13 "Trixie". `gpu-probe.c` is MIT-licensed from `OrchardLinux/packages`. Debian is a registered trademark of Software in the Public Interest, Inc.; this is an independent community project.
