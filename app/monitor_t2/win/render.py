"""Pillow drawing for the Windows build: module popups and tray icons, in the same look as the Linux popups.

Pure drawing, no windowing: every function returns a PIL image, so it can be tested anywhere.
"""
import datetime
import math
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFont

from ..data import human

BLUE, RED, GREEN = (64, 133, 255), (255, 69, 59), (51, 199, 89)
ORANGE, PURPLE, TEAL, GRAY = (255, 158, 10), (176, 82, 222), (48, 176, 199), (143, 143, 148)

THEMES = {
    "dark": {"bg": (32, 32, 37), "fg": (240, 240, 245), "sub": (158, 158, 168), "track": (62, 62, 69),
             "panel": (43, 43, 49), "border": (70, 70, 78)},
    "light": {"bg": (246, 246, 248), "fg": (26, 26, 31), "sub": (115, 115, 128), "track": (222, 222, 228),
              "panel": (236, 236, 240), "border": (208, 208, 214)},
}
WIDTH = 300   # logical pixels; the image is WIDTH * scale wide
SS = 2        # supersampling factor for smooth arcs and text

DAYS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
MONTHS = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
          "noviembre", "diciembre")

_FONTS = {False: ("segoeui.ttf", "DejaVuSans.ttf", "NotoSans-Regular.ttf", "arial.ttf"),
          True: ("segoeuib.ttf", "DejaVuSans-Bold.ttf", "NotoSans-Bold.ttf", "arialbd.ttf")}


@lru_cache(maxsize=64)
def font(size, bold=False):
    for name in _FONTS[bold]:
        try:
            return ImageFont.truetype(name, max(1, round(size)))
        except OSError:
            continue
    return ImageFont.load_default(max(1, round(size)))


def mix(a, b, t):
    return tuple(round(a[i] * (1 - t) + b[i] * t) for i in range(3))


def short_rate(b):
    """Compact byte rate for the tray: '0', '12K', '1.2M', '15M'."""
    if b < 1000:
        return "0"
    if b < 1e6:
        return f"{b / 1e3:.0f}K"
    if b < 1e8:
        return f"{b / 1e6:.1f}M" if b < 1e7 else f"{b / 1e6:.0f}M"
    return f"{b / 1e9:.1f}G"


def duration(secs):
    secs = int(secs)
    return f"{secs // 3600}:{secs % 3600 // 60:02d} h"


class Page:
    """A popup being laid out top to bottom in logical pixels (WIDTH wide)."""

    PAD = 14

    def __init__(self, theme="dark", scale=1.0):
        self.t = THEMES.get(theme, THEMES["dark"])
        self.s, self.k = scale, scale * SS
        self.img = Image.new("RGB", (round(WIDTH * self.k), round(1500 * self.k)), self.t["bg"])
        self.d = ImageDraw.Draw(self.img)
        self.y = self.PAD

    # --- primitives -------------------------------------------------------
    def text(self, x, y, s, size, color=None, bold=False, h="l", v="t"):
        anchor = {"l": "l", "c": "m", "r": "r"}[h] + {"t": "a", "m": "m"}[v]
        self.d.text((x * self.k, y * self.k), s, font=font(size * self.k, bold), fill=color or self.t["fg"],
                    anchor=anchor)

    def rect(self, x, y, w, h, fill, r=0):
        box = (x * self.k, y * self.k, (x + w) * self.k, (y + h) * self.k)
        self.d.rounded_rectangle(box, radius=r * self.k, fill=fill) if r else self.d.rectangle(box, fill=fill)

    def arc(self, cx, cy, r, a0, a1, color, width):
        k = self.k
        self.d.arc((round((cx - r) * k), round((cy - r) * k), round((cx + r) * k), round((cy + r) * k)),
                   a0, a1, fill=color, width=max(1, round(width * k)))

    # --- blocks (each advances self.y) -------------------------------------
    def header(self, title, sub=None):
        self.text(self.PAD, self.y, title, 15, bold=True)
        if sub:
            self.text(WIDTH - self.PAD, self.y + 2, sub, 11, self.t["sub"], h="r")
        self.y += 26

    def section(self, title):
        self.y += 8
        self.text(self.PAD, self.y, title.upper(), 9, self.t["sub"], bold=True)
        self.y += 18

    def ring(self, cx, cy, r, frac, color, width, value, caption, size):
        frac = max(0.0, min(1.0, frac))
        self.arc(cx, cy, r, 135, 405, self.t["track"], width)
        if frac > 0.004:
            self.arc(cx, cy, r, 135, 135 + 270 * frac, color, width)
        self.text(cx, cy, value, size, bold=True, h="c", v="m")
        self.text(cx, cy + r + 9, caption, 9, self.t["sub"], h="c", v="m")

    def rings(self, items):
        """Up to three gauges: (frac, color, value, caption); the middle one is the large one."""
        mid = items[len(items) // 2] if len(items) == 3 else items[0]
        pos = {3: (48, WIDTH / 2, WIDTH - 48), 2: (WIDTH / 2 - 52, WIDTH / 2 + 52), 1: (WIDTH / 2,)}[len(items)]
        for x, (frac, color, value, cap) in zip(pos, items):
            big = (frac, color, value, cap) == mid
            self.ring(x, self.y + (44 if big else 46), 38 if big else 28, frac, color, 8 if big else 6, value, cap,
                      20 if big else 13)
        self.y += 100

    def chart(self, series, maxv=None, h=64, stacked=False):
        x0, x1 = self.PAD, WIDTH - self.PAD
        top = self.y
        self.rect(x0, top, x1 - x0, h, self.t["panel"], 8)
        if maxv is None:
            maxv = max([max(v) for v, _ in series if len(v)] + [1.0]) * 1.15
        n = max((len(v) for v, _ in series), default=0)
        if n > 1:
            cum = [0.0] * n
            layers = []
            for vals, color in series:
                vals = list(vals)
                prev = list(cum)
                if stacked:
                    cum = [c + v for c, v in zip(cum, vals)]
                    lay = cum
                else:
                    lay = vals
                layers.append((color, list(lay), prev if stacked else [0.0] * n))
            for color, lay, base in (reversed(layers) if stacked else layers):
                pts = [(round((x0 + 4 + (x1 - x0 - 8) * i / (n - 1)) * self.k),
                        round((top + h - 4 - (h - 8) * min(1.0, v / maxv)) * self.k)) for i, v in enumerate(lay)]
                floor = round((top + h - 4) * self.k)
                self.d.polygon(pts + [(pts[-1][0], floor), (pts[0][0], floor)], fill=mix(self.t["panel"], color, .38))
                self.d.line(pts, fill=color, width=max(1, round(1.6 * self.k)), joint="curve")
        self.y += h + 4

    def kv(self, rows):
        for row in rows:
            label, value = row[0], row[1]
            color = row[2] if len(row) > 2 else None
            x = self.PAD
            if color:
                r = 3.5
                self.d.ellipse(((x) * self.k, (self.y + 11 - r) * self.k, (x + 2 * r) * self.k, (self.y + 11 + r) * self.k),
                               fill=color)
                x += 14
            self.text(x, self.y + 11, label, 12, mix(self.t["fg"], self.t["bg"], .22), v="m")
            self.text(WIDTH - self.PAD, self.y + 11, str(value), 12, bold=True, h="r", v="m")
            self.y += 22

    def toplist(self, rows):
        for name, value in rows:
            self.text(self.PAD, self.y + 10, (name or "?")[:26], 12, v="m")
            self.text(WIDTH - self.PAD, self.y + 10, value, 12, self.t["sub"], h="r", v="m")
            self.y += 20

    def note(self, s, color=None):
        self.text(WIDTH / 2, self.y + 20, s, 13, color or self.t["sub"], h="c", v="m")
        self.y += 44

    def finish(self):
        h = round((self.y + self.PAD) * self.k)
        img = self.img.crop((0, 0, self.img.width, h)).resize((round(WIDTH * self.s), round(h / SS)),
                                                               Image.LANCZOS)
        ImageDraw.Draw(img).rectangle((0, 0, img.width - 1, img.height - 1), outline=self.t["border"])
        return img


# --- module pages ----------------------------------------------------------------------------------------
def cpu_page(p, s, h, temp):
    p.header("CPU")
    t = s.get("cpu_temp")
    rings = [(s["cpu"] / 100, BLUE, f"{s['cpu']:.0f}%", "Uso total")]
    if t:
        rings.insert(0, ((t or 0) / 110.0, ORANGE if t > 80 else GREEN, temp(t), "Temperatura"))
        rings.append((s["load"][0] / s["ncpu"], PURPLE, f"{s['load'][0]:.2f}", "Carga"))
    p.rings(rings if len(rings) == 3 else [rings[0]])
    p.section("Historial")
    p.chart([(h["cpu_sys"], RED), (h["cpu_user"], BLUE)], 100, stacked=True)
    p.section("Detalles")
    up = int(s["uptime"])
    p.kv([("Sistema", f"{s['cpu_sys']:.1f}%", RED), ("Usuario", f"{s['cpu_user']:.1f}%", BLUE),
          ("Inactivo", f"{s['cpu_idle']:.1f}%", GRAY),
          ("Frecuencia", f"{s['freq'] / 1000:.2f} GHz" if s["freq"] else "–"),
          ("Núcleos", f"{s['phys']} físicos / {s['ncpu']} lógicos"),
          ("Tiempo activo", f"{up // 86400}d {up % 86400 // 3600}h {up % 3600 // 60}m")])
    p.section("Procesos principales")
    p.toplist([(n, f"{v:.1f}%") for n, v in s["top_cpu"]])


def gpu_page(p, s, h, temp):
    p.header("GPU")
    g = s.get("gpu")
    if not g:
        p.note("GPU no detectada")
        return
    rings = [(g["usage"] / 100, GREEN, f"{g['usage']:.0f}%", "Utilización")]
    p.rings(rings)
    p.section("Historial")
    p.chart([(h["gpu"], GREEN)], 100)
    p.section("Detalles")
    vram = "–"
    if g.get("vram_used") is not None:
        vram = human(g["vram_used"]) + (f" / {human(g['vram_total'])}" if g.get("vram_total") else "")
    p.kv([("Modelo", g["name"][:30]), ("Utilización", f"{g['usage']:.0f}%", GREEN), ("Memoria de vídeo", vram),
          ("Frecuencia", f"{g['clock']:.0f} MHz" if g.get("clock") else "–"),
          ("Consumo", f"{g['power']:.1f} W" if g.get("power") else "–")])


def ram_page(p, s, h, temp):
    p.header("RAM")
    vm, sw = s["vm"], s["sw"]
    used = vm.total - vm.available
    p.rings([(used / vm.total, BLUE, f"{100 * used / vm.total:.0f}%", "Usada")])
    p.section("Historial")
    p.chart([(h["ram"], BLUE)], 100)
    p.section("Detalles")
    p.kv([("Usada", human(used), BLUE), ("Disponible", human(vm.available), GRAY), ("Total", human(vm.total)),
          ("Archivo de paginación", f"{human(sw.used)} / {human(sw.total)}" if sw.total else "–")])
    p.section("Procesos principales")
    p.toplist([(n, human(v)) for n, v in s["top_mem"]])


def disk_page(p, s, h, temp):
    p.header("Disco")
    d = s["disk"]
    p.rings([(d.percent / 100, TEAL, f"{d.percent:.0f}%", "Usado")])
    p.section("Almacenamiento")
    p.kv([("Dispositivo", s["disk_name"]), ("Usado", human(d.used), TEAL), ("Libre", human(d.free), GRAY),
          ("Total", human(d.total))])
    p.section("Actividad")
    p.chart([(h["disk_r"], BLUE), (h["disk_w"], RED)])
    p.kv([("Lectura", human(s["disk_r"], True), BLUE), ("Escritura", human(s["disk_w"], True), RED)])


def network_page(p, s, h, temp):
    p.header("Red", s.get("iface") or None)
    p.section("Actividad")
    p.chart([(h["down"], BLUE), (h["up"], RED)])
    p.kv([("Bajada", human(s["down"], True), BLUE), ("Subida", human(s["up"], True), RED)])
    p.section("Detalles")
    p.kv([("Interfaz", s.get("iface") or "–"), ("IP local", s.get("ip") or "–"),
          ("Recibido (sesión)", human(s["net_total"][0])), ("Enviado (sesión)", human(s["net_total"][1]))])


def battery_page(p, s, h, temp):
    p.header("Batería")
    b = s.get("battery")
    if not b:
        p.note("Sin batería")
        return
    col = GREEN if b["percent"] > 20 or b["charging"] else RED
    x, y, bw, bh = WIDTH / 2 - 56, p.y + 8, 100, 50
    p.rect(x, y, bw, bh, p.t["track"], 10)
    p.rect(x + 4, y + 4, max(1, (bw - 8) * b["percent"] / 100), bh - 8, col, 7)
    p.rect(x + bw + 2, y + 16, 7, 18, p.t["track"], 3)
    p.text(x + bw / 2, y + bh / 2, f"{b['percent']:.0f}%", 20, (13, 13, 13) if b["percent"] > 45 else p.t["fg"],
           bold=True, h="c", v="m")
    p.y += 78
    p.section("Detalles")
    secs = b["secs"]
    left = duration(secs) if secs else ("Cargada" if b["full_state"] else "Cargando" if b["charging"] else
                                        "Conectada" if b["ac"] else "–")
    rows = [("Fuente", "Corriente alterna" if b["ac"] else "Batería"), ("Tiempo restante", left)]
    if b["watts"]:
        rows += [("Potencia", f"{b['watts']:.2f} W")]
    if b["volt"]:
        rows += [("Voltaje", f"{b['volt']:.2f} V"), ("Corriente", f"{b['amps'] * 1000:.0f} mA")]
    rows += [("Salud", f"{b['health']:.0f}%" if b["health"] else (b.get("health_text") or "–")),
             ("Ciclos", str(b["cycles"]) if b["cycles"] is not None else "–")]
    p.kv(rows)


def clock_page(p, s, h, temp):
    now = datetime.datetime.now()
    p.header("Reloj")
    p.text(WIDTH / 2, p.y + 30, now.strftime("%H:%M:%S"), 40, bold=True, h="c", v="m")
    p.text(WIDTH / 2, p.y + 70, f"{DAYS[now.weekday()].capitalize()}, {now.day} de {MONTHS[now.month - 1]} de {now.year}",
           13, p.t["sub"], h="c", v="m")
    p.y += 96


PAGES = {"CPU": cpu_page, "GPU": gpu_page, "RAM": ram_page, "Disk": disk_page, "Network": network_page,
         "Battery": battery_page, "Clock": clock_page}
TITLES = {"CPU": "CPU", "GPU": "GPU", "RAM": "Memoria", "Disk": "Disco", "Network": "Red", "Battery": "Batería",
          "Clock": "Reloj"}


def page(name, snap, hist, theme="dark", scale=1.0, temp=lambda c: f"{c:.0f}°C"):
    """Popup image of one module."""
    p = Page(theme, scale)
    PAGES[name](p, snap, hist, temp)
    return p.finish()


# --- tray icons ------------------------------------------------------------------------------------------
def tray_spec(name, s):
    """(text, fraction, color) shown in the tray icon of a module."""
    if name == "CPU":
        return f"{s['cpu']:.0f}", s["cpu"] / 100, BLUE
    if name == "GPU":
        g = s.get("gpu")
        u = g["usage"] if g else 0
        return (f"{u:.0f}" if g else "–"), u / 100, GREEN
    if name == "RAM":
        vm = s["vm"]
        used = 100.0 * (vm.total - vm.available) / vm.total
        return f"{used:.0f}", used / 100, BLUE
    if name == "Disk":
        return f"{s['disk'].percent:.0f}", s["disk"].percent / 100, TEAL
    if name == "Network":
        return short_rate(s["down"]), min(1.0, s["down"] / 12.5e6), BLUE
    if name == "Battery":
        b = s.get("battery")
        if not b:
            return "–", 0.0, GREEN
        return f"{b['percent']:.0f}", b["percent"] / 100, GREEN if b["percent"] > 20 or b["charging"] else RED
    if name == "Clock":
        return datetime.datetime.now().strftime("%H:%M"), 0.0, GRAY
    return "?", 0.0, GRAY


def tray_icon(name, s, size=64):
    """Square RGBA icon: dark rounded tile, colored gauge ring, value in the middle (readable on any taskbar)."""
    text, frac, color = tray_spec(name, s)
    big = size * 4
    img = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, big - 1, big - 1), radius=big * 0.22, fill=(32, 32, 37, 255))
    m = big * 0.12
    box = (m, m, big - m, big - m)
    w = round(big * 0.10)
    d.arc(box, 135, 405, fill=(70, 70, 78, 255), width=w)
    if frac > 0.004:
        d.arc(box, 135, 135 + 270 * max(0.0, min(1.0, frac)), fill=color + (255,), width=w)
    fs = big * (0.40 if len(text) <= 2 else 0.27 if len(text) == 3 else 0.23)
    d.text((big / 2, big / 2), text, font=font(fs, True), fill=(245, 245, 248, 255), anchor="mm")
    return img.resize((size, size), Image.LANCZOS)
