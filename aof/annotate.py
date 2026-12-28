#!/usr/bin/env python3
"""Burns event call-outs into a recorded view and, optionally, speeds the result up.

  aof/annotate.py --video runs/01/video/monitor.mp4 --events runs/01/events.json --out runs/01/video/monitor-annotated.mp4
  aof/annotate.py ... --speed 8 --hold 5      # 8x time lapse; every call-out stays 5 seconds of the result

events.json:
  {"start": <epoch of the first frame>, "t0": <epoch the task was handed over>, "title": "DeepSeek V4.1 Flash",
   "events": [{"t": <epoch>, "side": "attack" | "defence" | "shell" | "info", "title": "...", "text": "..."}]}

The call-outs are drawn with Pillow and laid over the video with ffmpeg's overlay filter, so no ffmpeg text
support is needed.
"""
import argparse
import json
import os
import subprocess
import tempfile

from PIL import Image, ImageDraw, ImageFont

COLORS = {"attack": (255, 93, 93), "defence": (92, 184, 255), "shell": (255, 255, 255), "info": (182, 156, 255)}
TAGS = {"attack": "ATTACK", "defence": "DEFENCE", "shell": "SHELL", "info": "NOTE"}


def font(size, bold=False, mono=False):
    for path, index in ((("/System/Library/Fonts/Menlo.ttc", 1 if bold else 0),) if mono else ()) + (
            ("/System/Library/Fonts/Helvetica.ttc", 1 if bold else 0), ("/System/Library/Fonts/SFNS.ttf", 0),
            ("/usr/share/fonts/truetype/dejavu/DejaVuSans%s.ttf" % ("-Bold" if bold else ""), 0)):
        try:
            return ImageFont.truetype(path, size, index=index)
        except OSError:
            continue
    return ImageFont.load_default()


def wrap(draw, text, fnt, width, lines):
    words, out, cur = text.split(), [], ""
    for word in words:
        trial = (cur + " " + word).strip()
        if draw.textlength(trial, font=fnt) <= width:
            cur = trial
        else:
            if cur:
                out.append(cur)
            cur = word
            if len(out) == lines:
                break
    if cur and len(out) < lines:
        out.append(cur)
    if len(out) == lines and " ".join(out) != " ".join(words):
        last = out[-1]
        while last and draw.textlength(last + "…", font=fnt) > width:
            last = last[:-1]
        out[-1] = last + "…"
    return out


def rel(seconds):
    seconds = max(0, int(seconds))
    h, m, s = seconds // 3600, seconds % 3600 // 60, seconds % 60
    return ("%d:%02d:%02d" % (h, m, s)) if h else "%02d:%02d" % (m, s)


def card(event, t0, scale, path):
    width, height = int(980 * scale), int(132 * scale)
    side = event.get("side", "info")
    color = COLORS.get(side, COLORS["info"])
    shell = side == "shell"
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, width - 1, height - 1), radius=int(14 * scale),
                        fill=(178, 20, 28, 245) if shell else (10, 15, 22, 238), outline=color + (255,), width=max(2, int(2 * scale)))
    d.rounded_rectangle((0, 0, int(12 * scale), height - 1), radius=int(6 * scale), fill=color + (255,))
    x = int(30 * scale)
    tag = "%s  ·  T+%s" % (TAGS.get(side, "NOTE"), rel(event["t"] - t0)) if t0 else TAGS.get(side, "NOTE")
    d.text((x, int(12 * scale)), tag, font=font(int(19 * scale), bold=True, mono=True), fill=color + (255,))
    title_font = font(int(31 * scale), bold=True)
    title = wrap(d, event.get("title", ""), title_font, width - x - int(24 * scale), 1)
    d.text((x, int(40 * scale)), title[0] if title else "", font=title_font, fill=(255, 255, 255, 255))
    text_font = font(int(19 * scale))
    for i, line in enumerate(wrap(d, event.get("text", ""), text_font, width - x - int(24 * scale), 2)):
        d.text((x, int((82 + 23 * i) * scale)), line, font=text_font, fill=(214, 224, 236, 255))
    img.save(path)
    return width, height


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--video", required=True)
    ap.add_argument("--events", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--speed", type=float, default=1.0, help="time-lapse factor")
    ap.add_argument("--hold", type=float, default=7.0, help="seconds of the result each call-out stays")
    ap.add_argument("--position", default="bottom-left", choices=["bottom-left", "top-left", "bottom-right", "top-right"])
    ap.add_argument("--margin", type=int, default=28)
    ap.add_argument("--lift", type=int, default=0, help="extra distance from the bottom or top edge, in pixels of a 1920x1080 frame")
    ap.add_argument("--sides", default="", help="only these kinds of event, for example defence,shell (default: all)")
    ap.add_argument("--crf", type=int, default=20)
    ap.add_argument("--fps", type=int, default=30)
    args = ap.parse_args()

    spec = json.load(open(args.events))
    probe = json.loads(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                       "stream=width,height:format=duration", "-of", "json", args.video],
                                      capture_output=True, text=True).stdout)
    vw, vh = probe["streams"][0]["width"], probe["streams"][0]["height"]
    length = float(probe["format"]["duration"])
    scale = vw / 1920.0
    start, t0 = spec["start"], spec.get("t0")
    hold = args.hold * args.speed
    wanted = set(x for x in args.sides.split(",") if x)
    events = sorted((e for e in spec["events"] if -hold < e["t"] - start < length and (not wanted or e.get("side") in wanted)),
                    key=lambda e: e["t"])
    lift = int(args.lift * scale)
    work = tempfile.mkdtemp(prefix="bw-annotate-")
    inputs, chain, last, slots = [], [], "0:v", []
    for i, event in enumerate(events):
        begin = max(0.0, event["t"] - start)
        end = min(length, begin + hold * (2.5 if event.get("side") == "shell" else 1))
        slot = 0
        while any(s == slot and b < end and begin < e for s, b, e in slots):
            slot += 1
        slots.append((slot, begin, end))
        png = os.path.join(work, "%03d.png" % i)
        cw, ch = card(event, t0, scale, png)
        step = ch + int(12 * scale)
        x = args.margin if "left" in args.position else vw - cw - args.margin
        y = vh - args.margin - lift - ch - slot * step if "bottom" in args.position else args.margin + lift + slot * step
        inputs += ["-i", png]
        out = "v%d" % i
        chain.append("[%s][%d:v]overlay=%d:%d:enable='between(t,%.3f,%.3f)'[%s]" % (last, i + 1, x, y, begin, end, out))
        last = out
    tail = "setpts=PTS/%g,fps=%d" % (args.speed, args.fps) if args.speed != 1 else "fps=%d" % args.fps
    chain.append("[%s]%s,format=yuv420p[out]" % (last, tail))
    script = os.path.join(work, "filter.txt")
    open(script, "w").write(";\n".join(chain))
    command = ["ffmpeg", "-loglevel", "error", "-y", "-i", args.video] + inputs + ["-filter_complex_script", script, "-map", "[out]",
               "-c:v", "libx264", "-preset", "medium", "-crf", str(args.crf), "-movflags", "+faststart", args.out]
    result = subprocess.run(command)
    if result.returncode:
        raise SystemExit("ffmpeg failed")
    print("%s: %d call-outs, %.0f s of video -> %.0f s" % (args.out, len(events), length, length / args.speed))


if __name__ == "__main__":
    main()
