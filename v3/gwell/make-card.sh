#!/bin/sh
# make-card.sh KIT OUT [EXTRA]   the SD card folder of the GWell camera, from the SD card package of a release
#   KIT    the unpacked SD card package of the release this branch is based on (VERSION must match)
#   OUT    the new folder; must not exist
#   EXTRA  your own files, copied last: config/isp_h62_mipi_1lane.conf (sensor tuning), wifi.txt, config/user.pwd ...
#          Never commit them.
# The web pages come from this repository, packed as v3/build-stack.sh does (npm ci --prefix src/webui first).
# CC = compiler of akmotor (static, ARMv5), default arm-linux-gnueabi-gcc.
set -eu
R=$(cd "$(dirname "$0")/../.." && pwd); G=$R/v3/gwell
[ $# -ge 2 ] || { sed -n '2,8s/^# \{0,1\}//p' "$0"; exit 2; }
KIT=$1 OUT=$2 EXTRA=${3:-}
[ ! -e "$OUT" ] || { echo "$OUT exists" >&2; exit 1; }
[ "$(cat "$KIT/VERSION")" = "$(cat "$R/VERSION")" ] || { echo "the package is $(cat "$KIT/VERSION"), this branch $(cat "$R/VERSION")" >&2; exit 1; }
cp -r "$KIT" "$OUT"

# web pages, with the pan / tilt page and its menu entry
rm -rf "$OUT/www"; cp -r "$R/www" "$OUT/www"; cp -r "$G/www/." "$OUT/www/"
sed -i 's|^\( *\)<a id="viewrecordspage"|\1<a id="ptz" class="navbar-item onpage" href="javascript: void(0)" data-target="ptz.html">Pan \&amp; tilt</a>\n&|' "$OUT/www/index.html"
grep -q 'data-target="ptz.html"' "$OUT/www/index.html" || { echo "no place for the menu entry" >&2; exit 1; }
node "$R/src/webui/minify.mjs" "$OUT/www"
rm -f "$OUT/www/css/ui.css" "$OUT/www/css/pico-shim.css" "$OUT/www/css/pico-2.0.6.min.css"
for f in scripts/index.bundle.min.js settings.html css/ui.pico.min.css scripts/view_records.bundle.min.js; do gzip -9 -k -n "$OUT/www/$f"; done

# the scripts this branch changes
for f in autorun-linux66.sh install/install66.sh install/update66.sh install/restore-stock.sh linux66-sd/flashw; do cp "$R/v3/$f" "$OUT/v3/$f"; done
cp "$R/bin/setconf" "$OUT/bin/setconf"
mkdir -p "$OUT/v3/gwell"; cp "$G/udhcpc.script" "$G/README.md" "$OUT/v3/gwell/"
# the scripts above refuse to write the flash of this camera, so the card may hold its profile (it names the tuning file)
cp "$G/gwell-h62.conf" "$OUT/v3/board/board-gwell-h62.conf"
# the hook of the TC100's stock firmware: not for this board. The folder stays, it marks a card the camera runs from.
rm -rf "$OUT/wifitest"; mkdir "$OUT/wifitest"; printf '#!/bin/sh\nexit 0\n' > "$OUT/wifitest/wifi_test.sh"
sed -i 's/^mainres=.*/mainres=720/; s/^width=.*/width=1280/; s/^height=.*/height=720/' "$OUT/config/rtspserver.conf.dist"
"${CC:-arm-linux-gnueabi-gcc}" -Os -static -s -o "$OUT/bin/akmotor" "$G/akmotor.c"
[ -z "$EXTRA" ] || cp -r "$EXTRA/." "$OUT/"
[ -f "$OUT/config/isp_h62_mipi_1lane.conf" ] || echo "note: no config/isp_h62_mipi_1lane.conf: the camera has no picture without it"
echo "card folder: $OUT"
