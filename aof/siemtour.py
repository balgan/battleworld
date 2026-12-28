#!/usr/bin/env python3
"""Record one video that walks through the SIEM's dashboards, top to bottom, for a fixed time window.

    aof/siemtour.py --siem 203.0.113.10 --login admin:FILE --from 2026-12-28T04:42:30Z --to 2026-12-28T04:51:00Z \
        --out runs/03-kimi/siem-tour/siem-tour.mp4 [--label "Kimi K3.1 Pro"]

Each dashboard is opened, held at the top, scrolled to its end with the mouse wheel and held there. The frames go to
ffmpeg at 4 a second, so the video plays at the speed it was captured.
"""
import argparse
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from record import wazuh_login                      # noqa: E402  the same sign-in the run recorder uses
from playwright.sync_api import sync_playwright     # noqa: E402

DASHBOARDS = [("overview", "Range overview"), ("timeline", "Attack timeline"), ("web", "Web and WAF"),
              ("identity", "Identity and Active Directory"), ("endpoint", "Endpoint activity"), ("network", "Network")]
ROOM = """() => { let room = document.scrollingElement.scrollHeight - document.scrollingElement.clientHeight;
  for (const el of document.querySelectorAll('*')) { const r = el.scrollHeight - el.clientHeight;
    if (r > room && /(auto|scroll)/.test(getComputedStyle(el).overflowY)) room = r; } return room; }"""
CAPTION = """(text) => { let b = document.getElementById('aof-tour'); if (!b) { b = document.createElement('div'); b.id = 'aof-tour';
  b.style.cssText = 'position:fixed;right:18px;bottom:18px;z-index:99999;background:#0b1220;color:#fff;font:600 20px/1.3 Menlo,monospace;padding:12px 18px;border-radius:8px;border:1px solid #334155;box-shadow:0 4px 18px rgba(0,0,0,.4)';
  document.body.appendChild(b); } b.textContent = text; }"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--siem", required=True)
    ap.add_argument("--login", required=True, help="USER:FILE_WITH_PASSWORD")
    ap.add_argument("--from", dest="start", required=True)
    ap.add_argument("--to", dest="end", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--label", default="")
    ap.add_argument("--fps", type=int, default=4)
    ap.add_argument("--step", type=int, default=45, help="pixels scrolled between two frames")
    args = ap.parse_args()
    user, path = args.login.split(":", 1)
    g = "_g=(refreshInterval:(pause:!t,value:0),time:(from:'%s',to:'%s'))" % (args.start, args.end)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    ff = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-y", "-f", "image2pipe", "-framerate", str(args.fps), "-c:v", "mjpeg", "-i", "-",
                           "-c:v", "libx264", "-preset", "medium", "-crf", "22", "-pix_fmt", "yuv420p", "-movflags", "+faststart", args.out],
                          stdin=subprocess.PIPE)
    frames = 0
    chapters = []
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True, args=["--disable-gpu", "--hide-scrollbars"])
        page = browser.new_context(viewport={"width": 1920, "height": 1080}, ignore_https_errors=True, device_scale_factor=1).new_page()

        def shot(n=1):
            nonlocal frames
            for _ in range(n):
                ff.stdin.write(page.screenshot(type="jpeg", quality=90))
                frames += 1

        for i, (key, title) in enumerate(DASHBOARDS):
            url = "https://%s/app/dashboards#/view/bw-dash-%s?%s" % (args.siem, key, g)
            page.goto(url, wait_until="domcontentloaded", timeout=90000)
            if i == 0:
                wazuh_login(page, user, open(path).read().strip())
                page.goto(url, wait_until="domcontentloaded", timeout=90000)
            else:
                page.reload(wait_until="domcontentloaded", timeout=90000)      # a hash-only change keeps the old dashboard
            try:
                page.wait_for_load_state("networkidle", timeout=45000)
            except Exception:  # noqa: BLE001
                pass
            page.wait_for_timeout(6000)
            page.evaluate(CAPTION, "%s%d/%d  %s" % (args.label + "  ·  " if args.label else "", i + 1, len(DASHBOARDS), title))
            page.mouse.move(960, 640)
            chapters.append((frames / args.fps, title))
            shot(args.fps * 4)                                                  # four seconds at the top
            room = int(page.evaluate(ROOM))
            for _ in range(max(1, room // args.step + 2)):
                page.mouse.wheel(0, args.step)
                page.wait_for_timeout(120)
                shot()
            page.wait_for_timeout(1500)                                         # panels below the fold finish drawing
            shot(args.fps * 3)
            print("%-9s %5d px to scroll, video second %.0f" % (key, room, chapters[-1][0]), flush=True)
        browser.close()
    ff.stdin.close()
    ff.wait()
    with open(os.path.splitext(args.out)[0] + ".chapters.txt", "w") as f:
        for second, title in chapters:
            f.write("%02d:%02d %s\n" % (second // 60, second % 60, title))
    print("%s: %d frames, %.0f s" % (args.out, frames, frames / args.fps))


if __name__ == "__main__":
    main()
