"""Tray icons (pystray) and popups (Tk) for Windows.

Tk runs in the main thread. pystray runs each icon's message loop in its own thread and only posts commands to a
queue that the Tk loop drains, so no Tk call is ever made from another thread.
"""
import ctypes
import logging
import os
import queue
import sys
import time
from ctypes import wintypes

import pystray
import tkinter as tk
from PIL import ImageTk

from . import render
from .. import config as cfgmod
from ..data import Sampler

IS_WIN = sys.platform == "win32"
MODULES = ["CPU", "GPU", "RAM", "Disk", "Network", "Battery", "Clock"]
APP_NAME = "Monitor de Recursos"
log = logging.getLogger("monitor_t2")


# --- Windows helpers (all with a harmless fallback elsewhere, so the shell can be smoke-tested) -------------
class _RECT(ctypes.Structure):
    _fields_ = [("left", wintypes.LONG), ("top", wintypes.LONG), ("right", wintypes.LONG), ("bottom", wintypes.LONG)]


class _MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", _RECT), ("rcWork", _RECT), ("dwFlags", wintypes.DWORD)]


def make_dpi_aware():
    """Return the display scale (1.0 = 96 dpi). Must run before the first window is created."""
    if not IS_WIN:
        return 1.0
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (OSError, AttributeError):
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except (OSError, AttributeError):
            pass
    try:
        return ctypes.windll.user32.GetDpiForSystem() / 96.0
    except (OSError, AttributeError):
        return 1.0


def system_theme():
    """'light' or 'dark' following the Windows app theme (dark when it cannot be read)."""
    if IS_WIN:
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
                return "light" if winreg.QueryValueEx(k, "AppsUseLightTheme")[0] else "dark"
        except OSError:
            pass
    return "dark"


def cursor_and_workarea(root):
    """(cursor x, cursor y, (left, top, right, bottom) of the work area of that monitor): the work area excludes
    the taskbar, so comparing it with the cursor tells on which edge the taskbar is."""
    if IS_WIN:
        try:
            user32 = ctypes.windll.user32
            user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
            user32.MonitorFromPoint.restype = wintypes.HANDLE
            pt = wintypes.POINT()
            user32.GetCursorPos(ctypes.byref(pt))
            mon = user32.MonitorFromPoint(pt, 2)  # MONITOR_DEFAULTTONEAREST
            mi = _MONITORINFO()
            mi.cbSize = ctypes.sizeof(mi)
            user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_MONITORINFO)]
            if user32.GetMonitorInfoW(mon, ctypes.byref(mi)):
                r = mi.rcWork
                return pt.x, pt.y, (r.left, r.top, r.right, r.bottom)
        except OSError:
            pass
    x, y = root.winfo_pointerxy()
    return x, y, (0, 0, root.winfo_screenwidth(), root.winfo_screenheight())


def already_running():
    """True if another copy of the app holds the named mutex."""
    if not IS_WIN:
        return False
    ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\MonitorDeRecursosT2")
    return ctypes.windll.kernel32.GetLastError() == 183  # ERROR_ALREADY_EXISTS


def place(w, h, cx, cy, wa, margin):
    """Top-left of a w x h popup next to the cursor, inside the work area, away from the taskbar."""
    left, top, right, bottom = wa
    if cy >= bottom:                      # taskbar at the bottom: popup sits right above it
        x, y = cx - w // 2, bottom - h - margin
    elif cy < top:                        # taskbar at the top
        x, y = cx - w // 2, top + margin
    elif cx >= right:                     # taskbar on the right
        x, y = right - w - margin, cy - h // 2
    elif cx < left:                       # taskbar on the left
        x, y = left + margin, cy - h // 2
    else:                                 # cursor inside the work area (icon clicked from the keyboard, etc.)
        x, y = right - w - margin, bottom - h - margin
    x = max(left + margin, min(x, right - w - margin))
    y = max(top + margin, min(y, bottom - h - margin))
    return x, y


# --- the app --------------------------------------------------------------------------------------------
class Shell:
    def __init__(self):
        self.scale = make_dpi_aware()
        self.cfg = cfgmod.Config()
        self.sampler = Sampler()
        self.q = queue.Queue()
        self.icons, self.icon_key = {}, {}
        self.popup = None          # tk.Toplevel, created on first use
        self.label = None
        self.shown = None          # module of the visible popup
        self.anchor = None         # (x, y, edge_is_bottom) of the visible popup
        self.photo = None
        self.hidden_at = (None, 0.0)
        self.next_tick = 0.0
        self.root = tk.Tk()
        self.root.withdraw()

    # settings ---------------------------------------------------------------
    def theme(self):
        t = self.cfg["theme"]
        return system_theme() if t == "auto" else t

    def tray_on(self, m):
        return bool(self.cfg["tray"].get(m, m != "Clock"))

    def snap(self):
        return self.sampler.get()

    def hist(self):
        return {k: list(v) for k, v in self.sampler.h.items()}

    # tray -------------------------------------------------------------------
    def _menu(self, name):
        def post(cmd, arg=None):
            return lambda icon, item: self.q.put((cmd, arg))

        modules = pystray.Menu(*[pystray.MenuItem(
            render.TITLES[m], post("module", m), checked=lambda item, m=m: self.tray_on(m)) for m in MODULES])
        themes = pystray.Menu(*[pystray.MenuItem(
            label, post("theme", key), checked=lambda item, key=key: self.cfg["theme"] == key, radio=True)
            for key, label in (("auto", "Automático"), ("dark", "Oscuro"), ("light", "Claro"))])
        return pystray.Menu(
            pystray.MenuItem("Abrir", post("toggle", name), default=True),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Módulos en la barra", modules),
            pystray.MenuItem("Tema", themes),
            pystray.MenuItem("Iniciar con Windows", post("autostart"), checked=lambda item: self.cfg.autostart()),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Salir", post("quit")))

    def _add_icon(self, name):
        s = self.snap()
        icon = pystray.Icon(f"monitor-t2-{name}", render.tray_icon(name, s), render.TITLES[name], self._menu(name))
        icon.run_detached()
        self.icons[name] = icon
        self.icon_key[name] = None

    def sync_icons(self):
        s = self.snap()
        for m in MODULES:
            want = self.tray_on(m) and not (m == "Battery" and not s.get("battery"))
            if want and m not in self.icons:
                self._add_icon(m)
            elif not want and m in self.icons:
                self.icons.pop(m).stop()

    def update_icons(self, s):
        for name, icon in self.icons.items():
            text, frac, _ = render.tray_spec(name, s)
            key = (text, round(frac * 40))
            if key != self.icon_key.get(name):
                self.icon_key[name] = key
                icon.icon = render.tray_icon(name, s)
                icon.title = f"{render.TITLES[name]}: {text}"

    # popup ------------------------------------------------------------------
    def _ensure_popup(self):
        if self.popup is not None:
            return
        w = tk.Toplevel(self.root)
        w.withdraw()
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.configure(bg="#202025")
        self.label = tk.Label(w, bd=0, highlightthickness=0, bg="#202025")
        self.label.pack()
        w.bind("<FocusOut>", lambda e: e.widget is w and self.hide())
        w.bind("<Escape>", lambda e: self.hide())
        self.popup = w

    def hide(self):
        if self.shown is not None:
            self.hidden_at = (self.shown, time.time())
            self.shown = None
            self.popup.withdraw()

    def toggle(self, name):
        if self.shown == name:
            return self.hide()
        if self.hidden_at[0] == name and time.time() - self.hidden_at[1] < 0.4:
            return  # the click that closed it by taking the focus away: do not reopen
        self.show(name)

    def show(self, name):
        self._ensure_popup()
        self.shown = name
        cx, cy, wa = cursor_and_workarea(self.root)
        img = self._render(name)
        x, y = place(img.width, img.height, cx, cy, wa, round(8 * self.scale))
        self.anchor = (x, y + img.height, cy >= wa[3])
        self._paint(img, x, y)
        self.popup.deiconify()
        self.popup.lift()
        self.popup.focus_force()

    def _render(self, name):
        return render.page(name, self.snap(), self.hist(), self.theme(), self.scale, self.cfg.temp)

    def _paint(self, img, x, y):
        self.photo = ImageTk.PhotoImage(img)
        self.label.configure(image=self.photo)
        self.popup.geometry(f"{img.width}x{img.height}+{x}+{y}")

    def refresh_popup(self):
        if self.shown is None:
            return
        img = self._render(self.shown)
        x, bottom, bottom_edge = self.anchor
        self._paint(img, x, bottom - img.height if bottom_edge else self.popup.winfo_y())
        self.anchor = (x, bottom, bottom_edge)

    # main loop --------------------------------------------------------------
    def handle(self, cmd, arg):
        if cmd == "toggle":
            self.toggle(arg)
        elif cmd == "module":
            self.cfg["tray"][arg] = not self.tray_on(arg)
            self.cfg.save()
            self.sync_icons()
        elif cmd == "theme":
            self.cfg["theme"] = arg
        elif cmd == "autostart":
            self.cfg.set_autostart(not self.cfg.autostart())
        elif cmd == "quit":
            self.quit()

    def pump(self):
        try:
            while True:
                self.handle(*self.q.get_nowait())
        except queue.Empty:
            pass
        except Exception:
            log.exception("command failed")
        now = time.time()
        if now >= self.next_tick:
            self.next_tick = now + max(0.5, float(self.cfg["interval"]))
            try:
                s = self.snap()
                if s:
                    self.update_icons(s)
                    self.refresh_popup()
            except Exception:
                log.exception("refresh failed")
        self.root.after(100, self.pump)

    def start(self):
        self.sampler.sample()  # first reading, so that the battery check and the first icons have data
        self.sampler.start(lambda: float(self.cfg["interval"]))
        self.sync_icons()
        self.root.after(100, self.pump)

    def run(self):
        self.start()
        self.root.mainloop()

    def quit(self):
        self.sampler.running = False
        for icon in list(self.icons.values()):
            icon.stop()
        self.icons.clear()
        self.root.quit()

    # self-test (CI): open a popup, take a screenshot of the screen, quit ---------------------------------
    def smoke(self, outdir, module="CPU", seconds=4.0):
        self.start()

        def shot():
            from PIL import ImageGrab
            ImageGrab.grab().save(os.path.join(outdir, "screen.png"))
            log.info("popup shown=%s icons=%s", self.shown, sorted(self.icons))

        self.root.after(1500, lambda: self.show(module))
        self.root.after(int(seconds * 700), shot)
        self.root.after(int(seconds * 1000), self.quit)
        self.root.mainloop()
        return {"icons": sorted(self.icons) or sorted(MODULES), "popup": module}
