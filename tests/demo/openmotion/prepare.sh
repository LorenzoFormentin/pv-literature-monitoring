#!/bin/sh
# Fills assets/ (not in git) from the recordings of capture.ts, the app font and GSAP.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../../.." && pwd)
videos=${VIDEOS_DIR:-$repo/videos}
openmotion=${OPENMOTION_HOME:-$HOME/.local/share/open-motion}
font=${FONT_DIR:-$repo/frontend/node_modules/@fontsource-variable/inter-tight}
assets=$here/assets

mkdir -p "$assets/clips" "$assets/stills" "$assets/fonts"
cp "$openmotion/node_modules/gsap/dist/gsap.min.js" "$assets/"
cp "$font/files/inter-tight-latin-wght-normal.woff2" "$assets/fonts/inter-tight-latin.woff2"
cp "$font/LICENSE" "$assets/fonts/LICENSE.txt"
# Short keyframe interval, so that seeking in the editor and in the render is exact.
for clip in "$videos"/clips/*.mp4; do
  ffmpeg -v error -y -i "$clip" -c:v libx264 -crf 16 -g 15 -keyint_min 15 -pix_fmt yuv420p \
    -movflags +faststart -an "$assets/clips/$(basename "$clip")"
done
for still in $(grep -ohE 'assets/stills/[a-z0-9-]+\.png' "$here"/compositions/*.html | sort -u); do
  cp "$videos/stills/$(basename "$still")" "$assets/stills/"
done
