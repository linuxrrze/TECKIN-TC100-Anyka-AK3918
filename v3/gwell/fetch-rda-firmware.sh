#!/bin/sh
# fetch-rda-firmware.sh DIR   download the RDA5995 Wi-Fi firmware into DIR/lib/firmware
#
# DIR is the folder given to build-image.py --overlay. The files are not in this repository because they came without
# a licence. They are taken from a fixed commit of OpenIPC/rda-wlan and used only if the SHA-256 matches: the same files
# the GWell camera has been tested with. Files already there and correct are kept, so a second run needs no network.
set -eu
COMMIT=71188e50a9aee05e5781ccb80cb418412237d7a8
URL=https://raw.githubusercontent.com/OpenIPC/rda-wlan/$COMMIT/rdawlan-rda5995/firmware

[ $# = 1 ] || { echo "usage: $0 DIR" >&2; exit 2; }
OUT=$1/lib/firmware
mkdir -p "$OUT"
TMP=$(mktemp "$OUT/.fetch.XXXXXX")
trap 'rm -f "$TMP"' EXIT
trap 'exit 1' HUP INT TERM

matches() { echo "$2  $1" | sha256sum -c - >/dev/null 2>&1; }

# *_p2p.bin: station mode (joins a Wi-Fi network), the default; *_ap.bin: only for the driver's access-point mode
while read -r sum name; do
	if matches "$OUT/$name" "$sum"; then echo "ok       $name"; continue; fi
	curl -fsSL --proto '=https' --retry 3 --max-time 60 -o "$TMP" "$URL/$name" || { echo "download failed: $URL/$name" >&2; exit 1; }
	matches "$TMP" "$sum" || { echo "wrong checksum, not used: $name" >&2; exit 1; }
	chmod 644 "$TMP"
	mv "$TMP" "$OUT/$name"
	echo "fetched  $name"
done <<EOF
ff88a536fc0899a38e2e4f9591dbe32da99234bae45fbf35715aafa86ab72086  rda5995_usb_code_p2p.bin
d6202ec70bc788401fbc3c5b1bc6c5782f7a2e5d16b5652334fc26f12d1621b6  rda5995_usb_code1_p2p.bin
c3d0c4545deadb554cd251f0cf3678c0276fd068c756e5627c13d35e9772732a  rda5995_usb_code2_p2p.bin
005443f7a9ef3d6151c7b56265b3ff28963b5abdc73655f6e38635615cc13aaf  rda5995_usb_data_p2p.bin
84f8265136c4cc1d4b2e84f04317df5bd2c7b1a2fc7f04c51b2127486f6e23cf  rda5995_usb_code_ap.bin
ad36f276e90b6b576baf4df903b7822c53dd9f41c95cccfc46afbde7878b1405  rda5995_usb_data_ap.bin
EOF
