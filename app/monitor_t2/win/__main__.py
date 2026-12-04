"""Entry point of the Windows build: `python -m monitor_t2.win` (or the packaged .exe)."""
import argparse
import logging
import os
import sys
import time


def setup_logging():
    from .. import config
    os.makedirs(config.DIR, exist_ok=True)  # a windowed .exe has no console: errors go to a file
    logging.basicConfig(filename=os.path.join(config.DIR, "monitor-t2.log"), level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")


def selftest(outdir):
    """Sample the machine, draw every popup and tray icon to PNG files and print what was read. No windows."""
    from ..data import Sampler
    from . import render
    os.makedirs(outdir, exist_ok=True)
    s = Sampler()
    for _ in range(4):
        s.sample()
        time.sleep(1.0)
    snap = s.get()
    hist = {k: list(v) for k, v in s.h.items()}
    for theme in ("dark", "light"):
        for name in render.PAGES:
            render.page(name, snap, hist, theme).save(os.path.join(outdir, f"{name}-{theme}.png"))
    for name in render.PAGES:
        render.tray_icon(name, snap).save(os.path.join(outdir, f"tray-{name}.png"))
    print(f"cpu {snap['cpu']:.1f}% | ram {snap['vm'].percent:.0f}% | disk {snap['disk_name']} {snap['disk'].percent:.0f}% | "
          f"net {snap['iface']} | gpu {snap['gpu'] and snap['gpu']['name']} | battery {snap['battery'] and snap['battery']['percent']}")
    print("selftest ok:", len(os.listdir(outdir)), "images in", outdir)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="monitor-t2-win")
    ap.add_argument("--selftest", metavar="DIR", help="draw every popup and icon into DIR and exit")
    ap.add_argument("--smoke", metavar="DIR", help="open a popup, take a screenshot into DIR and exit")
    args = ap.parse_args(argv)
    if args.selftest:
        return selftest(args.selftest)
    setup_logging()
    from .shell import Shell, already_running
    if args.smoke:
        os.makedirs(args.smoke, exist_ok=True)
        print(Shell().smoke(args.smoke))
        return
    if already_running():
        return
    try:
        Shell().run()
    except Exception:
        logging.getLogger("monitor_t2").exception("fatal")
        raise


if __name__ == "__main__":
    sys.exit(main())
