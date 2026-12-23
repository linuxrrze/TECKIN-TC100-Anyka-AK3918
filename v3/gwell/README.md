# GWell / Yoosee PTZ camera (AK3918EV300_JW_F37_V10)

A camera sold under the TC100 name, with other parts than the TECKIN TC100 this firmware is made for.
**Work in progress.** Linux 6.18.67 boots on the camera from flash: SD card, sensor, motors, speaker, Wi-Fi firmware and
the services start. Long runs are not tested yet. The SD card still held release 3.4.0.

| | This board |
|---|---|
| Sensor | SOI JX-H62 (id `0xa062`), MIPI 1 lane, 360 Mbps, 1280x720 (the "F37" of the board name is misleading) |
| Wi-Fi | RDA5995, USB `1e04:8888` |
| Flash | Fudan FM25Q64, 8 MiB (JEDEC `a14017`) |
| RAM | 64 MB; started with `mem=30M`, video pools above |
| Pan / tilt | two stepper motors, no limit switches |
| SD card | 1 bit; power switch on GPIO 42, low = on |

**The web update and the flash install do not work on this board.** Its flash layout is not the TC100's.
The device tree marks every partition read-only, and there is on purpose no profile in `v3/board/`, so the
installer refuses the camera. Flash it with an external programmer and keep a full dump.

## Kernel

`patches/kernel-6.18/series-gwell/` is applied after `patches/kernel-6.18/series/`; the TC100 build does not
use it. From the root of a Linux tree at `LINUX618_TAG` (`.github/ci-pins.sh`), with `REPO` = this repository:

    git am $REPO/patches/kernel-6.18/series/*.patch $REPO/patches/kernel-6.18/series-gwell/*.patch
    cp $REPO/patches/kernel-6.18/defconfig-gwell .config
    make ARCH=arm CROSS_COMPILE=arm-linux-gnueabi- olddefconfig zImage anyka/ak3918ev300-gwell.dtb

Two of the patches may matter to the TC100 as well: 0001 (finite SD data timeout) and 0003 (encoder clock and
reset are bit 20 in the vendor source, not 18).

## Image

`build-image.py` puts the kernel and the initramfs of a release (`tc100test/c66rd.gz`, with the
`S39tc100-linux66` of this repository) into a dump of the camera. The dump's U-Boot environment must already
load them from `0x3BA000` and `0x57D000`; the script checks it.

The RDA5995 firmware (`rda5995_usb_*.bin`) is not in this repository because it came without a licence.
`fetch-rda-firmware.sh` downloads it from a fixed commit of
[OpenIPC/rda-wlan](https://github.com/OpenIPC/rda-wlan) and checks the SHA-256 of each file:

    v3/gwell/fetch-rda-firmware.sh ../overlay
    v3/gwell/build-image.py --overlay ../overlay --base DUMP.bin --kernel zImage \
        --dtb ak3918ev300-gwell.dtb --initrd c66rd.gz --out IMAGE.bin

Keep that folder outside the repository. The result holds the data of your camera: do not publish it.

## Card

The system runs from the SD card. `make-card.sh` makes its folder from the SD card package of the release:

    npm ci --prefix src/webui
    v3/gwell/make-card.sh tc100-3.5.0-sd ../card ../card-extra

`../card-extra` holds your own files: `config/isp_h62_mipi_1lane.conf` (the sensor tuning of the stock firmware),
`wifi.txt`, `config/user.pwd`. The package gets the pages of this branch, the pan / tilt page (`akmotor.c`,
`www/ptz.html`, `www/cgi-bin/motor.cgi`; English only), `mainres=720` (the sensor gives no more than 1280x720) and
the board profile `gwell-h62.conf`. The IR-cut and LED pins are not confirmed; GPIO 81, one of the two IR-cut pins
of the TC100, is a reset line in the stock kernel's table.

On this camera (`GWell` in the device tree's model) `install66.sh`, `update66.sh`, `restore-stock.sh` and `flashw`
write nothing.
