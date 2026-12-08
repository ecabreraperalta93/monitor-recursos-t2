# Changelog

## 1.5.0 - 2026-12-08 - Two GPU bars in the tray

### Changed
- On machines with two GPUs, the Linux GPU tray icon now has two bars: integrated (blue) on top, dedicated (green) below. The number is still the higher of the two. With only an integrated GPU the bar is blue.
- The Windows build is unchanged apart from the version.

## 1.4.0 - 2026-12-04 - Windows

### Added
- **Windows build** (`MonitorDeRecursos.exe`, one portable file attached to the release): one tray icon per module (CPU, GPU, RAM, disk, network, battery, clock) and a popup on click, drawn like the Linux popups. Right-click menu: modules in the bar, theme, start with Windows. See the README.
- GitHub Actions workflow that, on a Windows runner, runs a self-test, opens a popup and takes a screenshot, builds the `.exe` with PyInstaller, launches it, and attaches it to the release when a `v*` tag is pushed.

### Changed
- The data layer (`data.py`) now runs on Windows: Windows has no `os.getloadavg`, `socket.AF_UNIX` or `nice`/`irq` CPU times, the root disk is the system drive, the "System Idle Process" is skipped, and virtual network adapters are ignored. Linux behaviour is unchanged.
- New `monitor_t2/winsys.py`: battery details and GPU load/memory through WMI, from one persistent PowerShell process.

### Not available on Windows
Fan control, temperatures, CPU Turbo and the watts module (no generic Windows interface; see the README).

### Tested / not tested
- Tested on a GitHub Actions Windows runner (no battery, no GPU): reads, drawing, popup placement, tray icon creation, the packaged `.exe`. The Linux app was checked on the reference machine.
- **Not tested on real Windows hardware:** the battery and GPU readers (parsing only), the look of the tray icons on a real taskbar, several monitors, high DPI, Windows 10, start with Windows.

## 1.3.0 - 2026-10-30 - Integrated GPU

### Added
- **Intel integrated GPU in the GPU popup**, in its own section below the dedicated one: activity ring, history chart, model, frequency (actual and maximum) and power. On Macs with two GPUs you now see both. The tray icon shows the busier of the two.
- Intel (`i915`/`xe`) exposes no `gpu_busy_percent`, so "activity" is the share of time the GPU was **not** in the RC6 power-saving state. It tells you whether the GPU is awake and working, not how full its engines are; the popup says so.

### Tested / not tested
- Tested on the reference machine (UHD Graphics 630 + Radeon RX 5500M, kernel 7.3.0-4): readings and the popup rendered offscreen and running live.
- Not tested: other Intel generations, the `xe` driver, machines without a dedicated GPU.

## 1.2.0 - 2026-10-29 - Kernel 7.3 support

Linux kernel 7.3 replaced the `applesmc_t2` driver with the in-tree `macsmc_*` drivers. The files the app and its
helper read changed, so after the kernel update the helper did not start (its start condition looked for
`fan1_manual`), CPU Turbo, watts and fans stopped working, and the battery disappeared (it is no longer `BAT0`).

### Fixed
- **Both drivers are supported now.** `applesmc` / `applesmc_t2` (kernel up to 7.2) and `macsmc_hwmon` (7.3 and later) are detected automatically.
- **Battery:** any power supply of type `Battery` is used (it is `macsmc-battery` on 7.3), the charger comes from the `Mains` supply, and the state "Not charging" on AC counts as fully charged. The health shows the driver's text ("Good") when there is no design capacity to compute a percentage.
- **Temperatures, fans and watts** are read from `macsmc_hwmon`. On 7.3 the SMC power readings (system total, CPU package/cores/graphics, battery) need no root; the charger input comes from the `macsmc-ac` supply.
- **The helper service always starts** (its start condition was removed): CPU Turbo and RAPL watts do not need the SMC.

### Changed
- **Fan control on kernel 7.3** writes `fan*_target` (a speed between min and max = manual, 0 = give it back to the firmware). The kernel driver only accepts this when its `fan_control` module parameter is on; the Sensors popup shows how to enable it when it is off. It is marked unsafe by the kernel (see the README).

### Tested / not tested
- Tested on the live kernel 7.3.0-4: sensor, fan, battery and watts readings, and the helper's logic with the file writes mocked.
- **Not tested:** real fan writes with `fan_control` on (needs root and the kernel parameter), and the helper running as a service on 7.3.

## 1.1.0 - 2026-10-18 - Power consumption

Everything in this release is about watts.

### Added
- **"Consumo" (watts) module** with its own tray icon (`WATT`, total system watts) and popup.
- Popup with the **applications first**: name, proportional bar and estimated watts for the top 12, then totals (system, charger input, CPU package, RAM, dedicated GPU) and a history chart.
- **Watts per application (estimate).** The whole CPU-package power is shared among applications by their share of CPU time; the dedicated/integrated GPU power by per-process GPU engine time read from `/proc/<pid>/fdinfo` (your own processes, scanned only while the popup is open). Linux has no per-process power meter, so these are shares, and idle power is spread over the busy applications.
- The root helper now reads **SMC power keys** (`PSTR` system total, `PDTR` charger input, `PCPT`/`PCPC`/`PCPG` CPU package/cores/graphics, `PPBR`) and **RAPL** energy counters (package, core, uncore, DRAM) and serves them through the new `power` command.
- If the helper is not running the popup says so and falls back to GPU and battery watts.

### Fixed
- The Power popup was 834 px wide instead of 300 because its wrapped explanation text had no maximum width, which pushed the watts column off the right edge of the screen. Wrapped labels are now limited (also in Sensors).
- The app itself used about 60 % of a CPU core: building the tray icon `GLib.Variant` from 16 KB of pixels took ~100 ms and Plasma asks for it several times per second. It is now built from the raw bytes (~0.05 ms, identical value) and unchanged icons are not redrawn. Measured on the reference machine: ~62 % to ~6.5 % of one core.
- A first version of the per-application split left almost every application below the display threshold at idle; the split was reworked.

### Not verified
- The 95 degC safeguard after its earlier fix, fan 2 on its own, the Turbo switch, the GPU/Disk/Clock popups on screen, and anything on other hardware. See the README.

## 1.0.0 - 2026-10-18 - First release

CPU, GPU, RAM, disk, network, battery, sensors and clock modules; tray icon per module; popups; fan control (automatic, manual percentage per fan, 100 %) through a root helper; battery percentage computed as `charge_now / charge_full`.
