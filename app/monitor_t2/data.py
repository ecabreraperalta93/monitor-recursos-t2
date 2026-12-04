"""Data layer: reads /proc, /sys and psutil (Linux), plus a few best-effort readers for Windows (see winsys)."""
import glob
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from collections import deque

import psutil

from . import winsys

IS_WIN = sys.platform == "win32"
ROOT = (os.environ.get("SystemDrive", "C:") + "\\") if IS_WIN else "/"
HIST = 90
FAND_SOCKET = "/run/monitor-t2/fand.sock"

IGPU_NAMES = {"3e9b": "Intel UHD Graphics 630", "3e92": "Intel UHD Graphics 630", "9bc4": "Intel UHD Graphics"}

SMC_NAMES = {
    "TC0P": "CPU proximidad", "TC0E": "CPU 0E", "TC0F": "CPU 0F", "TCXC": "CPU PECI",
    "TCMX": "CPU máximo", "TCSA": "CPU System Agent", "TCGC": "CPU gráficos",
    "TG0P": "GPU proximidad", "TG1P": "GPU 1 proximidad", "TGDD": "GPU die", "TGDE": "GPU die E",
    "TGDF": "GPU die F", "TGVF": "GPU VRM F", "TGVP": "GPU VRM",
    "TB0T": "Batería 1", "TB1T": "Batería 2", "TB2T": "Batería 3",
    "TH0a": "SSD A", "TH0b": "SSD B", "TH1a": "SSD 1A", "TH1b": "SSD 1B", "TH0F": "SSD F", "TH0X": "SSD X",
    "TM0P": "Memoria", "Tm0P": "Placa base", "TPCD": "PCH", "TW0P": "Wi-Fi",
    "Ts0P": "Reposamuñecas izq.", "Ts1P": "Reposamuñecas der.", "Ts0S": "Superficie 0", "Ts1S": "Superficie 1",
    "Ts2S": "Superficie 2", "TaLC": "Aire izquierda", "TaRC": "Aire derecha", "TA0V": "Ambiente",
    "Th1H": "Heatpipe 1", "Th2H": "Heatpipe 2", "TTLD": "Thunderbolt izq.", "TTRD": "Thunderbolt der.",
}
for _i in range(1, 9):
    SMC_NAMES[f"TC{_i}C"] = f"CPU núcleo {_i}"


def rd(path, default=None):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return default


def rd_int(path, default=None):
    v = rd(path)
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def human(n, rate=False):
    n = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024 or unit == "TB":
            s = f"{n:.0f}" if unit == "B" else f"{n:.1f}"
            return f"{s} {unit}" + ("/s" if rate else "")
        n /= 1024


SMC_POWER_KEYS = ("PSTR", "PDTR", "PCPT", "PCPC", "PCPG", "PPBR")


def key_of(label):
    """SMC key of a sensor label: 'TC1C' (applesmc) or 'CPU Core 1 ... (TC1C)' (macsmc_hwmon)."""
    m = re.search(r"\((\w{4})\)\s*$", label or "")
    return m.group(1) if m else (label or "")


def find_smc():
    """(directory, kind) of the Apple SMC sensors.

    kind 'applesmc': applesmc / applesmc_t2 (kernels up to 7.2), files under hwmon*/device/ with fan*_manual.
    kind 'macsmc': macsmc_hwmon (kernel 7.3 and later), files directly in the hwmon directory, fan*_target.
    """
    for p in glob.glob("/sys/class/hwmon/hwmon*/device/fan1_input"):
        return os.path.dirname(p), "applesmc"
    for h in sorted(glob.glob("/sys/class/hwmon/hwmon*")):
        if rd(f"{h}/name") == "macsmc_hwmon":
            return h, "macsmc"
    return None, None


def smc_dir():
    return find_smc()[0]


def supplies(kind):
    """Power-supply directories of a given type ('Battery' or 'Mains')."""
    return [d for d in sorted(glob.glob("/sys/class/power_supply/*")) if rd(f"{d}/type") == kind]


def category(key):
    if key.startswith("TC"):
        return "CPU"
    if key.startswith("TG"):
        return "GPU"
    if key.startswith("TB"):
        return "Batería"
    if key.startswith("TH"):
        return "Almacenamiento"
    return "Sistema"


def turbo_state():
    """True if CPU turbo is on, False if off, None if it can't be controlled (not intel_pstate)."""
    try:
        with open("/sys/devices/system/cpu/intel_pstate/no_turbo") as f:
            v = f.read().strip()
    except OSError:
        return None
    return {"0": True, "1": False}.get(v)


def fand(request, timeout=1.5):
    """Send a request to the privileged fan daemon. Returns dict or None."""
    if IS_WIN or not hasattr(socket, "AF_UNIX"):
        return None
    try:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(timeout)
        s.connect(FAND_SOCKET)
        s.sendall((json.dumps(request) + "\n").encode())
        buf = b""
        while not buf.endswith(b"\n"):
            chunk = s.recv(4096)
            if not chunk:
                break
            buf += chunk
        s.close()
        return json.loads(buf.decode())
    except (OSError, ValueError):
        return None


class Sampler:
    def __init__(self):
        self.lock = threading.Lock()
        self.snap = {}
        self.h = {k: deque([0.0] * HIST, maxlen=HIST) for k in (
            "cpu", "cpu_user", "cpu_sys", "gpu", "igpu", "ram", "down", "up", "disk_r", "disk_w", "cpu_temp", "power")}
        self.smc, self.kind = find_smc()
        self._net = psutil.net_io_counters()
        self._dio = psutil.disk_io_counters()
        self._t = time.time()
        self._net_total = [0, 0]
        self._tick = 0
        self._procs = {}
        self.detail = False       # set by the UI while the Power popup is open (per-app GPU scan costs ~0.1 s)
        self._gpu_prev = (0.0, {})
        self._rc6_prev = None
        psutil.cpu_percent(None)
        self.running = True

    # --- readers -------------------------------------------------------
    def _smc_temps(self):
        out = []
        if not self.smc:
            return out
        for i in range(1, 80):
            lab = rd(f"{self.smc}/temp{i}_label")
            if lab is None:
                if not os.path.exists(f"{self.smc}/temp{i}_input"):
                    break
                continue
            v = rd_int(f"{self.smc}/temp{i}_input")
            if v is None or v <= 1000:
                continue
            key = key_of(lab)
            if key != lab:  # macsmc_hwmon labels are descriptions: keep them as names for keys we do not translate
                SMC_NAMES.setdefault(key, re.sub(r"\s*\(\w{4}\)\s*$", "", lab))
            out.append((key, v / 1000.0))
        return out

    def _smc_power(self):
        """SMC power readings (W) by key. macsmc_hwmon exposes them to everybody; applesmc needs the root helper."""
        out = {}
        if self.kind != "macsmc":
            return out
        for f in glob.glob(f"{self.smc}/power*_label"):
            key = key_of(rd(f))
            if key in SMC_POWER_KEYS:
                v = rd_int(f.replace("_label", "_input"))
                if v is not None and 0 <= v < 400e6:
                    out[key] = round(v / 1e6, 2)
        return out

    @staticmethod
    def _ac():
        """(online, input watts) of the charger."""
        for d in supplies("Mains"):
            pw = rd_int(f"{d}/power_now")
            if pw is None:
                v, c = rd_int(f"{d}/voltage_now"), rd_int(f"{d}/current_now")
                pw = v * c / 1e6 if v is not None and c is not None else None
            return rd(f"{d}/online") == "1", (pw / 1e6 if pw is not None else None)
        b = psutil.sensors_battery()
        return bool(b and b.power_plugged), None

    def _fans(self):
        out = []
        if not self.smc:
            return out
        for i in range(1, 6):
            if not os.path.exists(f"{self.smc}/fan{i}_input"):
                break
            out.append({
                "id": i,
                "name": ("Izquierdo", "Derecho")[i - 1] if i <= 2 else f"Ventilador {i}",
                "rpm": rd_int(f"{self.smc}/fan{i}_input", 0),
                "min": rd_int(f"{self.smc}/fan{i}_min", 0),
                "max": rd_int(f"{self.smc}/fan{i}_max", 0),
                "manual": rd_int(f"{self.smc}/fan{i}_manual", 0) == 1,
                "target": rd_int(f"{self.smc}/fan{i}_output", 0),
            })
        return out

    def _gpu(self):
        if IS_WIN:
            return self._nvidia() or winsys.gpu()
        for card in sorted(glob.glob("/sys/class/drm/card[0-9]/device")):
            busy = rd(f"{card}/gpu_busy_percent")
            if busy is not None:
                vt, vu = rd_int(f"{card}/mem_info_vram_total"), rd_int(f"{card}/mem_info_vram_used")
                name = rd(f"{card}/product_name") or "AMD Radeon"
                slot = next((l.split("=", 1)[1] for l in (rd(f"{card}/uevent") or "").splitlines()
                             if l.startswith("PCI_SLOT_NAME=")), None)
                return {"name": name, "usage": float(busy), "vram_used": vu, "vram_total": vt, "pdev": slot,
                        "clock": (rd_int(glob.glob(f"{card}/hwmon/hwmon*/freq1_input")[0], 0) / 1e6)
                        if glob.glob(f"{card}/hwmon/hwmon*/freq1_input") else None,
                        "power": (rd_int(glob.glob(f"{card}/hwmon/hwmon*/power1_average")[0], 0) / 1e6)
                        if glob.glob(f"{card}/hwmon/hwmon*/power1_average") else None}
        return self._nvidia()

    @staticmethod
    def _nvidia():
        if shutil.which("nvidia-smi"):
            try:
                o = subprocess.run(["nvidia-smi", "--query-gpu=name,utilization.gpu,memory.used,memory.total",
                                    "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=2,
                                   creationflags=winsys.NO_WINDOW).stdout
                n, u, mu, mt = [x.strip() for x in o.splitlines()[0].split(",")]
                return {"name": n, "usage": float(u), "vram_used": int(mu) << 20, "vram_total": int(mt) << 20,
                        "clock": None, "power": None}
            except Exception:
                pass
        return None

    def _igpu(self, now):
        """Intel integrated GPU (i915/xe). It has no gpu_busy_percent, so activity is the share of time the GT
        was NOT in the RC6 power-saving state; frequency is the real (actual) one."""
        if IS_WIN:
            return None
        for card in sorted(glob.glob("/sys/class/drm/card[0-9]")):
            drv = os.path.basename(os.path.realpath(f"{card}/device/driver"))
            if drv not in ("i915", "xe"):
                continue
            rc6 = rd_int(f"{card}/gt/gt0/rc6_residency_ms")
            usage, prev = None, self._rc6_prev
            if rc6 is not None:
                if prev and now > prev[0] and rc6 >= prev[1]:
                    usage = max(0.0, min(100.0, 100.0 * (1 - (rc6 - prev[1]) / 1000.0 / (now - prev[0]))))
                self._rc6_prev = (now, rc6)
            dev = (rd(f"{card}/device/device") or "").lower().replace("0x", "")
            slot = next((l.split("=", 1)[1] for l in (rd(f"{card}/device/uevent") or "").splitlines()
                         if l.startswith("PCI_SLOT_NAME=")), None)
            return {"name": IGPU_NAMES.get(dev, "Intel Graphics"), "usage": usage, "pdev": slot,
                    "clock": rd_int(f"{card}/gt_act_freq_mhz"), "clock_max": rd_int(f"{card}/gt_max_freq_mhz"),
                    "power": None}
        return None

    def _battery(self):
        if IS_WIN:
            return winsys.battery()
        base = next(iter(supplies("Battery")), None) or next(iter(glob.glob("/sys/class/power_supply/BAT*")), None)
        if not base:
            return None
        cap = rd_int(f"{base}/capacity", 0)
        now_c = rd_int(f"{base}/energy_now") or rd_int(f"{base}/charge_now")
        full = rd_int(f"{base}/energy_full") or rd_int(f"{base}/charge_full")
        design = rd_int(f"{base}/energy_full_design") or rd_int(f"{base}/charge_full_design")
        volt = rd_int(f"{base}/voltage_now", 0) / 1e6
        cur = rd_int(f"{base}/current_now", 0) / 1e6
        pw = rd_int(f"{base}/power_now")
        watts = pw / 1e6 if pw is not None else abs(volt * cur)
        b = psutil.sensors_battery()
        ac, _ac_w = self._ac()
        status = rd(f"{base}/status", "")
        tte, ttf = rd_int(f"{base}/time_to_empty_now", 0) or 0, rd_int(f"{base}/time_to_full_now", 0) or 0
        secs = tte if status == "Discharging" and tte > 0 else ttf if status == "Charging" and ttf > 0 else None
        # `capacity` is relative to the design capacity; use charge_now / charge_full like KDE and UPower
        pct = 100.0 * now_c / full if now_c and full else cap
        if status == "Full":
            pct = 100.0
        return {
            "percent": max(0.0, min(pct, 100.0)), "ac": ac, "status": status, "full_state": status == "Full" or (status == "Not charging" and ac),
            "charging": status == "Charging",
            "secs": secs or (b.secsleft if b and b.secsleft > 0 else None),
            "health_text": rd(f"{base}/health"),
            "health": 100.0 * full / design if full and design else None,
            "cycles": rd_int(f"{base}/cycle_count"), "volt": volt, "amps": abs(cur), "watts": watts,
            "temp": (rd_int(f"{base}/temp", 0) / 10.0) if rd(f"{base}/temp") else None,
            "full": full, "design": design,
        }

    def _active_iface(self):
        stats = psutil.net_if_stats()
        best, bestv = None, -1
        pern = psutil.net_io_counters(pernic=True)
        for n, st in stats.items():
            if n == "lo" or not st.isup or n.startswith(("docker", "veth", "br-", "virbr")) or (
                    IS_WIN and winsys.virtual_iface(n)):
                continue
            v = pern[n].bytes_recv + pern[n].bytes_sent if n in pern else 0
            if v > bestv:
                best, bestv = n, v
        return best

    # --- main sample -----------------------------------------------------
    def sample(self):
        now = time.time()
        dt = max(now - self._t, 1e-3)
        self._t = now
        self._tick += 1
        cpu_t = psutil.cpu_times_percent(None)
        cpu = 100.0 - cpu_t.idle
        per = psutil.cpu_percent(None, percpu=True)
        freq = psutil.cpu_freq()
        vm, sw = psutil.virtual_memory(), psutil.swap_memory()
        net, dio = psutil.net_io_counters(), psutil.disk_io_counters()
        down, up = (net.bytes_recv - self._net.bytes_recv) / dt, (net.bytes_sent - self._net.bytes_sent) / dt
        dr = (dio.read_bytes - self._dio.read_bytes) / dt if dio else 0
        dw = (dio.write_bytes - self._dio.write_bytes) / dt if dio else 0
        self._net_total[0] += max(0, net.bytes_recv - self._net.bytes_recv)
        self._net_total[1] += max(0, net.bytes_sent - self._net.bytes_sent)
        self._net, self._dio = net, dio

        temps = self._smc_temps()
        td = dict(temps)
        cores = [td[k] for k in (f"TC{i}C" for i in range(1, 9)) if k in td]
        cpu_temp = sum(cores) / len(cores) if cores else td.get("TC0P")
        if cpu_temp is None:
            for h in glob.glob("/sys/class/hwmon/hwmon*"):
                if rd(f"{h}/name") == "coretemp":
                    cpu_temp = (rd_int(f"{h}/temp1_input", 0) or 0) / 1000.0

        procs_cpu, procs_mem = [], []
        for p in psutil.process_iter(["pid", "name", "cpu_percent", "memory_info"]):
            try:
                i = p.info
                if IS_WIN and (i["pid"] == 0 or not i["name"]):  # "System Idle Process" reports idle time as CPU use
                    continue
                procs_cpu.append((i["name"], i["cpu_percent"] or 0.0))
                procs_mem.append((i["name"], i["memory_info"].rss if i["memory_info"] else 0))
            except psutil.Error:
                pass
        cpu_groups = {}
        for n, v in procs_cpu:
            cpu_groups[n] = cpu_groups.get(n, 0.0) + v
        procs_cpu.sort(key=lambda x: -x[1])
        procs_mem.sort(key=lambda x: -x[1])
        ncpu = psutil.cpu_count() or 1

        iface = self._active_iface()
        ip = None
        if iface:
            for a in psutil.net_if_addrs().get(iface, []):
                if a.family == socket.AF_INET:
                    ip = a.address
        gpu = self._gpu()
        bat = self._battery()
        power = self._power(gpu, bat, fand({"cmd": "power"}, timeout=0.8), self._smc_power(), self._ac()[1])
        igpu = self._igpu(now)
        if igpu:
            igpu["power"] = power.get("cpu_igpu")
        power["apps"] = self._apps(power, gpu, cpu_groups, ncpu, now)
        disk = psutil.disk_usage(ROOT)
        part = next((p for p in psutil.disk_partitions() if p.mountpoint == ROOT), None)

        snap = {
            "cpu": cpu, "cpu_user": cpu_t.user + getattr(cpu_t, "nice", 0.0),
            "cpu_sys": cpu_t.system + sum(getattr(cpu_t, a, 0.0) for a in ("irq", "softirq", "interrupt", "dpc")),
            "cpu_idle": cpu_t.idle, "per": per, "freq": freq.current if freq else None, "ncpu": ncpu,
            "phys": psutil.cpu_count(logical=False), "load": psutil.getloadavg(), "cpu_temp": cpu_temp,
            "uptime": now - psutil.boot_time(),
            "top_cpu": [(n, v / ncpu) for n, v in procs_cpu[:5]], "top_mem": procs_mem[:5],
            "vm": vm, "sw": sw, "psi": self._psi(),
            "gpu": gpu, "igpu": igpu, "gpu_temp": td.get("TG0P"),
            "disk": disk, "disk_name": (part.device if part else ROOT), "disk_r": dr, "disk_w": dw,
            "down": down, "up": up, "net_total": tuple(self._net_total), "iface": iface, "ip": ip,
            "battery": bat, "power": power, "temps": temps, "fans": self._fans(), "turbo": turbo_state(),
        }
        for k, v in (("cpu", cpu), ("cpu_user", snap["cpu_user"]), ("cpu_sys", snap["cpu_sys"]),
                     ("gpu", gpu["usage"] if gpu else 0), ("igpu", (igpu or {}).get("usage") or 0), ("ram", vm.percent), ("down", down), ("up", up),
                     ("disk_r", dr), ("disk_w", dw), ("cpu_temp", cpu_temp or 0),
                     ("power", power["system"] or 0)):
            self.h[k].append(v)
        with self.lock:
            self.snap = snap
        return snap

    @staticmethod
    def _power(gpu, bat, d, direct=None, ac_w=None):
        """Watts per source. Values missing on this machine stay None (the UI shows a dash).

        SMC keys (PSTR, PDTR, ...) and RAPL counters need root, so they come from the monitor-t2-fand daemon;
        the dGPU (amdgpu hwmon) and the battery (voltage x current) are read directly.
        """
        d = d if d and d.get("ok") else {}
        smc, rapl = dict(d.get("smc", {})), d.get("rapl", {})
        smc.update(direct or {})  # readings that need no root (macsmc_hwmon) win over the helper's
        batt_w = None
        if bat:
            batt_w = bat["watts"] if bat["charging"] else -bat["watts"] if bat["status"] == "Discharging" else 0.0
        system = smc.get("PSTR")
        src = "SMC (PSTR)" if system is not None else None
        if system is None and batt_w is not None and batt_w < 0:  # running on battery: its draw is the system power
            system, src = -batt_w, "batería"
        return {
            "daemon": bool(d), "system": system, "system_src": src, "dc_in": smc.get("PDTR", ac_w),
            "cpu_pkg": smc.get("PCPT", rapl.get("package")), "cpu_cores": smc.get("PCPC", rapl.get("core")),
            "cpu_igpu": smc.get("PCPG", rapl.get("uncore")), "dram": rapl.get("dram"),
            "gpu": gpu.get("power") if gpu else None,
            "battery": batt_w, "smc_keys": d.get("smc_keys_found", []), "smc": smc, "rapl": rapl,
        }

    def _gpu_procs(self, now):
        """Busy fraction per (GPU pci address, process name) from /proc/<pid>/fdinfo (own processes only)."""
        cur, names = {}, {}
        if IS_WIN:
            return {}
        for pid in os.listdir("/proc"):
            if not pid.isdigit():
                continue
            try:
                fds = os.listdir(f"/proc/{pid}/fdinfo")
            except OSError:
                continue
            for fd in fds:
                try:
                    txt = rd(f"/proc/{pid}/fdinfo/{fd}")
                except OSError:
                    continue
                if not txt or "drm-driver" not in txt:
                    continue
                info = {}
                for line in txt.splitlines():
                    k, _, v = line.partition(":")
                    info[k.strip()] = v.strip()
                ns = 0
                for k, v in info.items():
                    if k.startswith("drm-engine-") and not k.startswith("drm-engine-capacity"):
                        try:
                            ns += int(v.split()[0])
                        except (ValueError, IndexError):
                            pass
                key = (pid, info.get("drm-client-id", fd), info.get("drm-pdev", ""))
                cur[key] = ns
                if pid not in names:
                    names[pid] = rd(f"/proc/{pid}/comm") or pid
        pt, prev = self._gpu_prev
        self._gpu_prev = (now, cur)
        out = {}
        if pt and now > pt:
            for key, ns in cur.items():
                if key in prev and ns >= prev[key]:
                    busy = (ns - prev[key]) / 1e9 / (now - pt)
                    d = out.setdefault(key[2], {})
                    d[names[key[0]]] = d.get(names[key[0]], 0.0) + busy
        return out

    def _apps(self, power, gpu, cpu_groups, ncpu, now):
        """Estimated watts per application name: the whole CPU-package power is shared out by CPU use, the GPU
        power by GPU use.

        Linux has no per-process power meter, so these are shares of the measured watts (idle power is spread
        over the busy applications, so a share overstates what an app costs on top of an idle machine). Power
        that is neither CPU nor GPU (screen, SSD, fans) is not assigned to anyone.
        """
        pkg = power["cpu_pkg"]
        apps = {}
        total = sum(cpu_groups.values())
        if pkg is not None and total > 0:
            for n, v in cpu_groups.items():
                w = pkg * v / total
                if w >= 0.01:
                    apps[n] = [w, 0.0]
        if self.detail:
            dpdev = gpu.get("pdev") if gpu else None
            for pdev, per in self._gpu_procs(now).items():
                tot = sum(per.values())
                if tot <= 0:
                    continue
                if pdev == dpdev and gpu and gpu.get("power") is not None:
                    gw = gpu["power"] * gpu["usage"] / 100.0
                elif pdev != dpdev and power["cpu_igpu"] is not None:
                    gw = power["cpu_igpu"] * min(1.0, tot)
                else:
                    continue
                for n, b in per.items():
                    apps.setdefault(n, [0.0, 0.0])[1] += gw * b / tot
        rows = [{"name": n, "w": c + g, "cpu": c, "gpu": g} for n, (c, g) in apps.items() if c + g >= 0.05]
        rows.sort(key=lambda r: -r["w"])
        return {"rows": rows[:12], "has_cpu": pkg is not None, "gpu_scanned": self.detail}

    @staticmethod
    def _psi():
        txt = rd("/proc/pressure/memory")
        if txt:
            for line in txt.splitlines():
                if line.startswith("some"):
                    for part in line.split():
                        if part.startswith("avg10="):
                            return float(part[6:])
        return 0.0

    def get(self):
        with self.lock:
            return self.snap

    def start(self, interval_fn):
        def loop():
            while self.running:
                try:
                    self.sample()
                except Exception as e:  # keep sampling alive
                    print("sample error:", e)
                time.sleep(max(0.5, interval_fn()))
        threading.Thread(target=loop, daemon=True).start()
