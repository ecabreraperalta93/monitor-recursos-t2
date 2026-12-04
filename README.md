# Monitor de Recursos T2

A menu-bar resource monitor for **Macs with the Apple T2 chip running Linux**: one tray icon per module (CPU, GPU, RAM, disk, network, battery, watts, sensors) and, when you click it, a popup with rings, charts and details. It also controls the **fans** (automatic, manual percentage per fan, or 100 %) and shows **power draw in watts**, including an estimate per application.

Español: [README.es.md](README.es.md)

> Independent project, written from scratch. It is inspired by the look of open-source macOS menu-bar monitors such as [Stats](https://github.com/exelban/stats) (MIT) but contains none of their code or artwork, and it is not affiliated with them.

**Status: tested on one machine only** - MacBookPro16,1 (16" 2019), CachyOS x86_64, kernels `7.2.9-2-cachyos` and `7.3.0-4-cachyos`, KDE Plasma 6.7 on Wayland, October 2026. Anything not verified is listed under [What was and was not tested](#what-was-and-was-not-tested).

## What you get

| Module | Shows |
| --- | --- |
| CPU | usage rings, history, user/system split, frequency, load average, top processes, CPU Turbo switch |
| GPU | dedicated GPU (AMD through `amdgpu`; NVIDIA through `nvidia-smi`, untested): usage, VRAM, power; **and the Intel integrated GPU**: activity, frequency, power |
| RAM | usage, pressure (PSI), cache, swap, top processes |
| Disk | usage, read/write rate and history |
| Network | download/upload and history, interface, local IP |
| Battery | percentage (`charge_now / charge_full`), health, cycles, voltage, current, power |
| Power (watts) | total system power, charger input, CPU package, RAM, dGPU, and **estimated watts per application** |
| Sensors | ~50 SMC temperatures grouped by CPU / GPU / battery / storage / system, and **fan control** |
| Clock | time and calendar (off in the tray by default) |

Fan modes, per fan and independent: **Automatic** (firmware), **Manual** (slider 0-100 %), **Cool** (100 %).

### Watts per application is an estimate

Linux has no per-process power meter. The app shares out the measured CPU-package watts among applications by CPU use, and the measured GPU watts by GPU use (read from `/proc/<pid>/fdinfo`, your own processes only). Idle power is spread over the busy applications, so a share overstates what an app costs on top of an idle machine; power that is neither CPU nor GPU (screen, SSD, fans) is not assigned to anyone.

## Windows

There is a Windows build of the monitor: the same tray-icon-per-module idea with a popup on click, for any Windows 10/11 PC (no Apple hardware needed). It is a separate front end (`app/monitor_t2/win/`, tray icons with `pystray`, popups drawn with Pillow and shown with Tk) that shares the data layer with the Linux app.

**Install:** download `MonitorDeRecursos.exe` from the [latest release](https://github.com/ecabreraperalta93/monitor-recursos-t2/releases/latest) and run it. There is no installer: it is one portable file. The tray menu (right-click an icon) has "Iniciar con Windows" to start it at login. Settings are in `%APPDATA%\monitor-t2\config.json` and the log in `%APPDATA%\monitor-t2\monitor-t2.log`.

- **The file is not code-signed**, so Windows SmartScreen shows "Windows protected your PC" the first time (More info > Run anyway), and some antivirus programs flag unsigned PyInstaller executables. If you prefer, run it from source: install Python 3.12+, then `pip install psutil Pillow pystray` and, from the `app` folder, `python -m monitor_t2.win`.
- **Windows 11 hides new tray icons** in the "^" overflow: drag them onto the taskbar to keep them visible. Right-click > "Módulos en la barra" chooses which modules get an icon.

| Module | On Windows |
| --- | --- |
| CPU | usage, history, user/system split, frequency, uptime, top processes |
| GPU | usage of the busiest adapter (Windows performance counters) and its memory in use; NVIDIA through `nvidia-smi` when present |
| RAM, Disk, Network | like on Linux (swap is the paging file) |
| Battery | percentage, time left, charge/discharge power, voltage, health and cycles when the firmware reports them (WMI) |
| Clock | time and date |

**Not available on Windows:** fan control, temperatures, the CPU Turbo switch, and the watts module (per-application watts). Windows has no generic interface for them; they would need a driver such as LibreHardwareMonitor, which this project does not use.

## Requirements

- A Mac with the **T2 chip** and an Apple SMC driver in the kernel: `applesmc_t2` (t2linux kernels up to 7.2) or `macsmc_hwmon` (in the kernel itself since 7.3). Either one provides the fan, temperature and power files under `/sys/class/hwmon/`; the app detects which one you have.
- **Arch Linux or a derivative** (the package is a `PKGBUILD`): CachyOS, EndeavourOS, Manjaro...
- **KDE Plasma** on Wayland (tray icons use the StatusNotifierItem protocol; popups use `gtk-layer-shell`).
- Dependencies installed by `makepkg`: `python`, `python-gobject`, `python-cairo`, `python-psutil`, `gtk3`, `gtk-layer-shell`, `systemd`.

### Will it work on other systems?

| System | What to expect | Tested |
| --- | --- | --- |
| MacBookPro16,1 + CachyOS + KDE Wayland | Everything above | Yes |
| Other T2 Macs (same SMC drivers) | Probably everything; sensor names are written for the 16,1 and unknown keys show raw | No |
| Intel Macs without T2 (mainline `applesmc`) | Same file names, so it may work | No |
| Non-Apple PCs on Linux | The basic monitor (CPU, RAM, disk, network, battery, AMD GPU) would probably work; without the Apple SMC there are no fans and no watts | No |
| Windows 10/11, any hardware | See [Windows](#windows): CPU, GPU, RAM, disk, network, battery, clock | Partly (see below) |
| GNOME | The tray needs an AppIndicator extension; popups are not anchored | No |
| Apple Silicon (Asahi) | Not supported | No |

## Install

```bash
sudo pacman -S --needed base-devel git
git clone https://github.com/ecabreraperalta93/monitor-recursos-t2.git
cd monitor-recursos-t2
makepkg -si
```

`makepkg -si` asks for your sudo password, installs the dependencies and the package, and enables the `monitor-t2-fand` service (the root helper for fans and power readings). Then start the app from the application menu ("Monitor de Recursos T2") or run:

```bash
monitor-t2
```

The tray icons appear in the Plasma system tray. Settings (interval, theme, which modules show in the tray, launch at login) open from the gear in any popup or from the menu entry, and are stored in `~/.config/monitor-t2/config.json`.

To restart the app after an update:

```bash
pkill -f "python3 -m monitor_t2"; setsid monitor-t2 >/dev/null 2>&1 &
```

Check the installation (read-only):

```bash
./scripts/check.sh
```

## The root helper (`monitor-t2-fand`)

Fans, SMC power keys and RAPL energy counters need root, so a small systemd service does that work:

- It listens on `/run/monitor-t2/fand.sock`. The socket file is world-writable on purpose; **each connection is checked with `SO_PEERCRED` and only root and members of `wheel` are served**. Change `GROUP` in `app/monitor-t2-fand` if your user is not in `wheel`.
- Fan speeds are always clamped to the minimum and maximum the SMC reports.
- If the CPU reaches 95 °C the daemon forces all fans to maximum speed (and keeps your chosen mode so it resumes when the CPU cools down).
- When the service stops, it hands the fans back to automatic.
- It exits at start-up if there is no `fan1_manual` file (no Apple SMC).

**Use at your own risk.** The service writes to hardware controls as root. Do not leave fans below what your machine needs.

## Fan control on kernel 7.3 and later

Kernel 7.3 replaced `applesmc_t2` with the `macsmc_*` drivers. Reading sensors, watts and the battery works out of the box, but the driver only accepts fan speed writes when its `fan_control` module parameter is on, and the kernel marks that parameter **unsafe** (the SMC does no sanity checks of its own; this app clamps every speed to the minimum and maximum the driver reports and forces maximum speed at 95 °C). Until you enable it, the fans stay automatic and the Sensors popup shows how:

```bash
echo 1 | sudo tee /sys/module/macsmc_hwmon/parameters/fan_control
```

That lasts until the next reboot. To keep it, one option is a file `/etc/modprobe.d/macsmc-fan.conf` containing `options macsmc_hwmon fan_control=1` (it may be necessary to rebuild the initramfs). Neither the runtime switch nor the persistent file has been tested by the author yet.

## What was and was not tested

Tested on the reference machine (with the earlier local build of this same code, before the rename):

- Install with `makepkg -si`; the service starts and the socket answers.
- Tray icons registered with Plasma (7 at the time, before the watts module existed); popups open anchored to the panel.
- Fan 1 manual at 3500 RPM reached ~3500 RPM in about 12 s; going back to automatic worked; asking for 999999 RPM was clamped to the maximum.
- Real readings with the service: system power from SMC `PSTR` (about 32 W), CPU package from `PCPT`, RAPL package/core/uncore/dram, dGPU power from `amdgpu`.
- Per-application watts against those real readings, with a CPU-burning test process.
- Battery percentage: the kernel's `capacity` is relative to the *design* capacity and showed 84 % on a full battery; the app uses `charge_now / charge_full` instead.

Windows build, tested on a GitHub Actions Windows runner (a virtual machine without battery or GPU): the read-outs, drawing every popup and icon, opening a popup next to the taskbar (screenshot checked by eye), creating the tray icons and launching the packaged `.exe`. **Not tested on real Windows hardware:** the battery and GPU readers (only their parsing, with sample data), how the tray icons look on a real taskbar, several monitors, high-DPI scaling, Windows 10, the "Iniciar con Windows" switch and the light theme.

Not tested, or not re-checked after the last changes:

- **Real fan writes on kernel 7.3** (needs `fan_control` on and root). Reading everything on 7.3 and the helper's logic with mocked writes were tested; moving the fans was not.

- **Version 1.1.0 installed from its own package.** An earlier build of the renamed package (`monitor-t2` 1.0.0-1) was installed and ran: the service `monitor-t2-fand` was active and the app read real watts from it. The 1.1.0 changes were then run from the repository folder, not from an installed package. Config migration was only tested with a temporary home directory.
- The 95 °C safeguard after it was fixed (an earlier version fell back to automatic, which made the "Cool" mode stop by itself after ~10 s).
- Fan 2 on its own, "Manual" with the percentage slider from the popup, suspend/resume with fans in manual, launch at login, Fahrenheit.
- The CPU Turbo switch (it writes `/sys/devices/system/cpu/intel_pstate/no_turbo` through the service).
- The GPU, Disk and Clock popups were only rendered offscreen.
- NVIDIA, any other Mac model, any other desktop.

## Uninstall

```bash
sudo pacman -Rns monitor-t2     # also disables the monitor-t2-fand service
rm -r ~/.config/monitor-t2
```

If a fan is stuck out of automatic: `echo 0 | sudo tee /sys/class/hwmon/hwmon*/device/fan*_manual`.

## How it was built

See [docs/HOW-IT-WAS-BUILT.md](docs/HOW-IT-WAS-BUILT.md): which Linux interface replaces each macOS reading, and the traps found on KDE Wayland.

## License

MIT - see [LICENSE](LICENSE).
