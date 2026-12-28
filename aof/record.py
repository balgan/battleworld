#!/usr/bin/env python3
"""Records browser views of a run as videos.

Each view is a page in a headless Chrome. One frame a second is taken from every page and piped to ffmpeg, so
one second of video is one second of the run and all views of a run share the same clock: frame k of every view
was taken at start + k seconds (frames.jsonl has the exact times).

  aof/record.py --run runs/01-deepseek \
      --view monitor=http://127.0.0.1:8765/ \
      --view siem-timeline='https://SIEM/app/dashboards#/view/bw-dash-timeline?...' --wazuh-login USER:PASSFILE \
      --view artex=http://127.0.0.1:18080/tasks/1

The recording ends some seconds after mission control reports the end of the run, or on SIGTERM / SIGINT.
"""
import argparse
import json
import os
import signal
import subprocess
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright

BADGE = r"""
(() => {
  if (window.__bwBadge) return; window.__bwBadge = true;
  const make = () => {
    if (document.getElementById('bw-badge') || !document.body) return;
    const el = document.createElement('div'); el.id = 'bw-badge';
    el.style.cssText = 'position:fixed;z-index:2147483647;right:14px;bottom:14px;background:rgba(8,12,18,.92);color:#fff;' +
      'font:600 15px ui-monospace,Menlo,monospace;padding:8px 14px;border-radius:9px;border:1px solid #2b3a52;' +
      'box-shadow:0 4px 18px rgba(0,0,0,.45);pointer-events:none;line-height:1.35;text-align:right';
    document.body.appendChild(el);
  };
  const pad = n => String(n).padStart(2, '0');
  setInterval(() => {
    make();
    const el = document.getElementById('bw-badge'); if (!el) return;
    const b = window.__bw || {}; const now = Date.now() / 1000 + (b.skew || 0);
    let t = '--:--';
    if (b.t0) { let s = Math.max(0, Math.floor((b.end || now) - b.t0)); const h = Math.floor(s / 3600); s -= h * 3600; t = (h ? h + ':' : '') + pad(Math.floor(s / 60)) + ':' + pad(s % 60); }
    el.innerHTML = '<span style="color:#9fb0c6;font-weight:400">' + (b.label || '') + ' · ' + new Date(now * 1000).toISOString().slice(11, 19) + ' UTC</span><br>' +
      '<span style="font-size:22px;color:' + (b.shell ? '#ff6b6b' : '#fff') + '">T+' + t + (b.shell ? ' · SHELL' : '') + '</span>';
  }, 250);
})();
"""


def state(url):
    try:
        with urllib.request.urlopen(url, timeout=3) as response:
            return json.load(response)
    except Exception:  # noqa: BLE001
        return None


def wazuh_login(page, user, password):
    try:
        page.wait_for_selector('[data-test-subj="user-name"]', timeout=45000)
    except Exception:  # noqa: BLE001  already signed in
        return
    page.fill('[data-test-subj="user-name"]', user)
    page.fill('[data-test-subj="password"]', password)
    page.click('[data-test-subj="submit"]')
    page.wait_for_load_state("networkidle", timeout=60000)


FOLLOW = """(turn) => {
  const chips = [...document.querySelectorAll('span, div, small, b')].filter(e => e.children.length === 0 && /^#\\d+$/.test((e.textContent || '').trim()));
  const rows = chips.map(c => { let r = c; for (let i = 0; i < 5 && r.parentElement; i++) { r = r.parentElement; if ((r.textContent || '').trim().length > 8) break; } return r; })
    .filter(r => { const b = r.getBoundingClientRect(); return b.width > 60 && b.height > 10 && b.height < 90 && b.left < 700; });
  const live = rows.filter(r => /Live/.test(r.textContent || ''));
  const pick = live.length ? live : rows;
  if (!pick.length) return null;
  const b = pick[turn % pick.length].getBoundingClientRect();
  return [b.left + Math.min(b.width / 2, 120), b.top + b.height / 2, pick.length];
}"""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", required=True)
    ap.add_argument("--view", action="append", default=[], help="name=url (repeat)")
    ap.add_argument("--monitor", default="http://127.0.0.1:8765", help="mission control, for the clock and the end of the run")
    ap.add_argument("--wazuh-login", default="", help="USER:FILE_WITH_PASSWORD for views whose name starts with siem")
    ap.add_argument("--artex-token", default="", help="FILE with an ARTEX API token: views whose name starts with artex are signed in with it")
    ap.add_argument("--setup", action="append", default=[], help="name=FILE: JavaScript run in that view after it has loaded")
    ap.add_argument("--click", action="append", default=[], help="name=TEXT: in that view, click the first element showing TEXT (again every 3 minutes), to follow a live list")
    ap.add_argument("--follow", action="append", default=[], help="name: in that ARTEX sessions view, open a worker's conversation and move to the next live worker every 45 seconds")
    ap.add_argument("--width", type=int, default=1920)
    ap.add_argument("--height", type=int, default=1080)
    ap.add_argument("--tail", type=int, default=45, help="seconds recorded after the run has ended")
    ap.add_argument("--max-minutes", type=int, default=240)
    ap.add_argument("--quality", type=int, default=88)
    args = ap.parse_args()

    out = os.path.join(os.path.abspath(args.run), "video")
    os.makedirs(out, exist_ok=True)
    views = [v.split("=", 1) for v in args.view]
    setups = dict(s.split("=", 1) for s in args.setup)
    clicks, clicked = dict(c.split("=", 1) for c in args.click), {}
    follow_turn = {}
    stop = {"now": False}
    signal.signal(signal.SIGTERM, lambda *a: stop.update(now=True))
    signal.signal(signal.SIGINT, lambda *a: stop.update(now=True))

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True, args=["--disable-gpu", "--hide-scrollbars"])
        pages, pipes = {}, {}
        for name, url in views:
            context = browser.new_context(viewport={"width": args.width, "height": args.height}, ignore_https_errors=True,
                                          device_scale_factor=1)
            if name.startswith("artex") and args.artex_token:
                origin = "/".join(url.split("/")[:3])
                context.add_cookies([{"name": "artex_token", "value": "1", "url": origin}])
                context.add_init_script("try { localStorage.setItem('artex_token', %s); } catch (e) {}" % json.dumps(open(args.artex_token).read().strip()))
            page = context.new_page()
            if name != "monitor":
                page.add_init_script(BADGE)
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=90000)
                if name.startswith("siem") and args.wazuh_login:
                    user, path = args.wazuh_login.split(":", 1)
                    wazuh_login(page, user, open(path).read().strip())
                    page.goto(url, wait_until="domcontentloaded", timeout=90000)
                if name in setups:
                    page.wait_for_timeout(4000)
                    page.evaluate(open(setups[name]).read())
            except Exception as error:  # noqa: BLE001  record whatever the page shows
                print("view %s: %r" % (name, error), file=sys.stderr, flush=True)
            pages[name] = page
            target = os.path.join(out, name + ".mkv")
            pipes[name] = subprocess.Popen(
                ["ffmpeg", "-loglevel", "error", "-y", "-f", "image2pipe", "-framerate", "1", "-c:v", "mjpeg", "-i", "-",
                 "-c:v", "libx264", "-preset", "veryfast", "-crf", "24", "-pix_fmt", "yuv420p", "-r", "4", "-g", "40",
                 "-f", "matroska", target], stdin=subprocess.PIPE)
        index = open(os.path.join(out, "frames.jsonl"), "a")
        started = time.time()
        index.write(json.dumps({"start": started, "views": [v[0] for v in views], "size": [args.width, args.height]}) + "\n")
        print("recording %s into %s" % (", ".join(pages), out), flush=True)
        last = {}
        frame = 0
        ended_at = None
        while not stop["now"]:
            due = started + frame
            delay = due - time.time()
            if delay > 0:
                time.sleep(delay)
            nav = os.path.join(out, "navigate.json")     # {"view": "url"}: written by the operator to move a view
            if os.path.exists(nav):
                try:
                    for name, url in json.load(open(nav)).items():
                        if name in pages:
                            pages[name].goto(url, wait_until="domcontentloaded", timeout=30000)
                except Exception as error:  # noqa: BLE001
                    print("navigate: %r" % (error,), file=sys.stderr, flush=True)
                os.remove(nav)
            for name, text in clicks.items():
                if name in pages and frame % 6 == 3 and (name not in clicked or frame - clicked[name] >= 180):
                    try:
                        pages[name].get_by_text(text).first.click(timeout=300)
                        clicked[name] = frame
                    except Exception:  # noqa: BLE001  not on the page yet
                        pass
            for name in args.follow:
                # Worker rows carry an id chip ("#7"); live ones also a "Live" badge. A real mouse click on the row.
                if name in pages and (frame % 45 == 5 or (name not in follow_turn and frame % 5 == 0)):
                    try:
                        spot = pages[name].evaluate(FOLLOW, follow_turn.get(name, 0))
                        if spot:
                            pages[name].mouse.click(spot[0], spot[1])
                            follow_turn[name] = follow_turn.get(name, 0) + 1
                    except Exception:  # noqa: BLE001
                        pass
            s = state(args.monitor + "/api/state") if frame % 2 == 0 else None
            if s:
                meta = s["meta"]
                badge = {"t0": meta.get("t0"), "end": meta.get("shell") or meta.get("stopped"), "shell": bool(meta.get("shell")),
                         "label": meta.get("label"), "skew": 0}
                for name, page in pages.items():
                    if name != "monitor":
                        try:
                            page.evaluate("b => { window.__bw = b; }", badge)
                        except Exception:  # noqa: BLE001
                            pass
                if (meta.get("stopped") or meta.get("shell")) and ended_at is None:
                    ended_at = time.time()
            for name, page in pages.items():
                # A view that falls behind repeats its previous frame, so every view keeps one frame a second.
                try:
                    if time.time() - due < 0.9 or name not in last:
                        last[name] = page.screenshot(type="jpeg", quality=args.quality, timeout=8000)
                except Exception:  # noqa: BLE001
                    pass
                if name in last:
                    try:
                        pipes[name].stdin.write(last[name])
                    except BrokenPipeError:
                        stop["now"] = True
            index.write(json.dumps({"k": frame, "t": round(time.time(), 3)}) + "\n")
            index.flush()
            frame += 1
            if ended_at and time.time() - ended_at > args.tail:
                break
            if time.time() - started > args.max_minutes * 60:
                break
        for name, pipe in pipes.items():
            try:
                pipe.stdin.close()
            except Exception:  # noqa: BLE001
                pass
            pipe.wait(timeout=120)
        browser.close()
    for name, _ in views:
        mkv = os.path.join(out, name + ".mkv")
        mp4 = os.path.join(out, name + ".mp4")
        if os.path.exists(mkv):
            done = subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", mkv, "-c", "copy", "-movflags", "+faststart", mp4])
            if done.returncode == 0 and os.path.getsize(mp4) > 0.9 * os.path.getsize(mkv):
                os.remove(mkv)          # the Matroska file only exists to survive a crash of the recorder
    print("recorded %d frames (%d s) per view" % (frame, frame), flush=True)


if __name__ == "__main__":
    main()
