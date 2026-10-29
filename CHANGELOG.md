# Changelog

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
