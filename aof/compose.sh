#!/bin/bash
# Turns the recorded views of one run into annotated videos and an attack/defence composite.
#
#   aof/compose.sh <run> [speed]
#
# In runs/<run>/final/:
#   <view>-annotated.mp4          every recorded view with its call-outs (attack views: attack events; SIEM views:
#                                 detections; mission control: both)
#   attack-vs-defence-2x2.mp4     3840x2160: the agent's session and exploration graph on the left, the SIEM's attack
#                                 time line and web/WAF dashboard on the right, same clock
#   mission-control-timelapse.mp4 only when the run is longer than ten minutes (or a speed is given)
# The raw views in runs/<run>/video/ stay as they are: same first frame, one frame a second, real time.
{
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
RUN=${1:?usage: aof/compose.sh <run> [speed]}
SPEED=${2:-}
DIR="$ROOT/runs/$RUN"; V="$DIR/video"; O="$DIR/final"
[ -f "$V/monitor.mp4" ] || { echo "no recording in $V" >&2; exit 1; }
mkdir -p "$O"
python3 "$ROOT/aof/events.py" --run "$DIR"
E="$DIR/events.json"
note() { # view, extra annotate arguments
  local view=$1; shift
  [ -f "$V/$view.mp4" ] || return 0
  python3 "$ROOT/aof/annotate.py" --video "$V/$view.mp4" --events "$E" --out "$O/$view-annotated.mp4" "$@"
}
note monitor --lift 100
note artex-sessions --sides attack,shell,info --lift 60
note artex-graph --sides attack,shell,info
for view in siem-timeline siem-web siem-overview siem-endpoint; do note "$view" --sides defence,shell; done

# Top left is the agent's live conversation; AOF_TOPLEFT=monitor puts mission control there instead.
TL=${AOF_TOPLEFT:-artex-sessions}
if [ -f "$O/$TL-annotated.mp4" ] && [ -f "$O/siem-timeline-annotated.mp4" ] && [ -f "$O/artex-graph-annotated.mp4" ] && [ -f "$O/siem-web-annotated.mp4" ]; then
  ffmpeg -loglevel error -y -i "$O/$TL-annotated.mp4" -i "$O/siem-timeline-annotated.mp4" \
    -i "$O/artex-graph-annotated.mp4" -i "$O/siem-web-annotated.mp4" \
    -filter_complex "xstack=inputs=4:layout=0_0|w0_0|0_h0|w0_h0:shortest=1,format=yuv420p[out]" -map "[out]" \
    -c:v libx264 -preset veryfast -crf 23 -movflags +faststart "$O/attack-vs-defence-2x2.mp4"
  echo "$O/attack-vs-defence-2x2.mp4"
fi

LENGTH=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$V/monitor.mp4" | cut -d. -f1)
if [ -z "$SPEED" ] && [ "$LENGTH" -gt 600 ]; then SPEED=$(( (LENGTH + 299) / 300 )); fi
if [ -n "$SPEED" ] && [ "$SPEED" != 1 ]; then
  python3 "$ROOT/aof/annotate.py" --video "$V/monitor.mp4" --events "$E" --out "$O/mission-control-timelapse.mp4" --lift 100 --speed "$SPEED" --hold 4
fi
ls -la "$O" | awk 'NR>1 {printf "%10.1f MB  %s\n", $5/1048576, $9}'
exit 0
}
