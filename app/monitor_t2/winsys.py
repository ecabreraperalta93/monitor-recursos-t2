"""Windows-only readers, best effort: battery details and GPU load/memory through WMI.

One persistent PowerShell process prints a JSON line every few seconds (a new PowerShell per sample would cost
more CPU than the monitor itself). Everything here returns None when a value is not available, and the module is
importable on any system: nothing runs until `battery()` or `gpu()` is called on Windows.
"""
import atexit
import json
import re
import subprocess
import sys
import threading

import psutil

IS_WIN = sys.platform == "win32"
NO_WINDOW = 0x08000000 if IS_WIN else 0  # CREATE_NO_WINDOW: no console flash from a windowed app

VIRTUAL_IFACE = ("vethernet", "vmware", "virtualbox", "vboxnet", "loopback", "bluetooth", "isatap", "teredo",
                 "wsl", "hyper-v", "docker", "tailscale", "zerotier", "npcap")

SCRIPT = r"""
$ErrorActionPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$names = @(Get-CimInstance Win32_VideoController | ForEach-Object { $_.Name })
$i = 0
while ($true) {
  $o = @{ names = $names }
  $o.eng = @(Get-CimInstance Win32_PerfFormattedData_GPUPerformanceCounters_GPUEngine |
             ForEach-Object { @{ n = $_.Name; u = $_.UtilizationPercentage } })
  $o.mem = @(Get-CimInstance Win32_PerfFormattedData_GPUPerformanceCounters_GPUAdapterMemory |
             ForEach-Object { @{ n = $_.Name; d = $_.DedicatedUsage; s = $_.SharedUsage } })
  if ($i % 3 -eq 0) {
    $s = Get-CimInstance -Namespace root\wmi -ClassName BatteryStatus | Select-Object -First 1
    $f = Get-CimInstance -Namespace root\wmi -ClassName BatteryFullChargedCapacity | Select-Object -First 1
    $d = Get-CimInstance -Namespace root\wmi -ClassName BatteryStaticData | Select-Object -First 1
    $c = Get-CimInstance -Namespace root\wmi -ClassName BatteryCycleCount | Select-Object -First 1
    $o.bat = @{ charging = $s.Charging; discharging = $s.Discharging; online = $s.PowerOnline
                crate = $s.ChargeRate; drate = $s.DischargeRate; volt = $s.Voltage
                full = $f.FullChargedCapacity; design = $d.DesignedCapacity; cycles = $c.CycleCount }
  }
  $i++
  [Console]::Out.WriteLine(($o | ConvertTo-Json -Compress -Depth 4))
  Start-Sleep -Seconds 3
}
"""

_lock = threading.Lock()
_state = {"proc": None, "last": {}, "bat": None}


def virtual_iface(name):
    n = name.lower()
    return any(v in n for v in VIRTUAL_IFACE)


def _reader(proc):
    for line in proc.stdout:
        try:
            d = json.loads(line)
        except ValueError:
            continue
        with _lock:
            if d.get("bat") is not None:
                _state["bat"] = d["bat"]
            _state["last"] = d


def _start():
    if _state["proc"] is not None or not IS_WIN:
        return
    try:
        proc = subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", SCRIPT],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, text=True,
            encoding="utf-8", errors="replace", creationflags=NO_WINDOW)
    except OSError:
        _state["proc"] = False
        return
    _state["proc"] = proc
    atexit.register(proc.kill)
    threading.Thread(target=_reader, args=(proc,), daemon=True).start()


def _poll():
    _start()
    with _lock:
        return _state["last"], _state["bat"]


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def gpu_from(last):
    """GPU summary from one JSON line: busiest adapter (by luid), its busiest engine type, memory in use."""
    groups, mem = {}, {}
    for e in last.get("eng") or []:
        m = re.search(r"luid_(0x\w+_0x\w+).*engtype_(\w+)", e.get("n", ""))
        u = _num(e.get("u"))
        if m and u is not None:
            by = groups.setdefault(m.group(1), {})
            by[m.group(2)] = by.get(m.group(2), 0.0) + u
    for e in last.get("mem") or []:
        m = re.search(r"luid_(0x\w+_0x\w+)", e.get("n", ""))
        if m:
            d, s = _num(e.get("d")) or 0, _num(e.get("s")) or 0
            mem[m.group(1)] = mem.get(m.group(1), 0) + d + s
    if not groups:
        return None
    luid, by = max(groups.items(), key=lambda kv: max(kv[1].values()))
    names = [n for n in last.get("names") or [] if n]
    return {"name": " + ".join(names) if names else "GPU", "usage": max(0.0, min(100.0, max(by.values()))),
            "vram_used": mem.get(luid), "vram_total": None, "pdev": None, "clock": None, "power": None}


def gpu():
    last, _ = _poll()
    return gpu_from(last) if last else None


def battery_from(b, psb):
    """Battery dict (same keys as the Linux reader) from psutil's battery and the WMI fields (may be None)."""
    if psb is None:
        return None
    wmi = b or {}
    plugged = bool(psb.power_plugged)
    charging = bool(wmi.get("charging")) if wmi else plugged and psb.percent < 99
    discharging = bool(wmi.get("discharging")) if wmi else not plugged
    rate = _num(wmi.get("crate")) if charging else _num(wmi.get("drate"))
    watts = abs(rate) / 1000.0 if rate else 0.0  # mW -> W
    volt = (_num(wmi.get("volt")) or 0) / 1000.0
    full, design = _num(wmi.get("full")), _num(wmi.get("design"))
    full_state = plugged and not charging and psb.percent >= 95
    status = "Charging" if charging else "Discharging" if discharging else "Full" if full_state else "Not charging"
    return {
        "percent": float(psb.percent), "ac": plugged, "status": status, "full_state": full_state,
        "charging": charging, "secs": psb.secsleft if psb.secsleft and psb.secsleft > 0 else None,
        "health_text": None, "health": 100.0 * full / design if full and design else None,
        "cycles": _num(wmi.get("cycles")) or None, "volt": volt, "amps": watts / volt if volt else 0.0,
        "watts": watts, "temp": None, "full": full, "design": design,
    }


def battery():
    psb = psutil.sensors_battery()
    if psb is None:
        return None
    _, bat = _poll()
    return battery_from(bat, psb)
