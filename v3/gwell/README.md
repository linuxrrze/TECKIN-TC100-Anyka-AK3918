# GWell / Yoosee PTZ camera (AK3918EV300_JW_F37_V10)

A pan / tilt camera with the same SoC as the TECKIN TC100 this firmware is made for, but other parts around it.

**How to recognise it:** the tested camera has a "Marlboze" sticker; its package only says "WIFI CAMERA" and "AUTOMATED
TRACKING". Neither names the board, and cameras sold under the same name may hold other parts: compare the board name,
the sensor and the Wi-Fi chip below.

The vendor's support address is support@gwell.cc (GWell). It is for the original firmware and app only: please do not
write there about this firmware.

**Status (2026-12-23):** release 3.5.0 runs on the camera with Linux 6.18.67, the kernel in the flash and the system
on the SD card. Video, web interface, Wi-Fi, SD card, pan / tilt and speaker work. Tested on one camera; runs of
several days are not tested yet.

## Hardware

| Part | This board | TC100, for comparison |
|---|---|---|
| Board | `AK3918EV300_JW_F37_V10` (name in the vendor's kernel source) | YZ01-V1.0.0 |
| SoC | Anyka AK3918EV300, ARM926EJ-S | same |
| RAM | 64 MB; Linux gets 30 MB (`mem=30M`), the video buffers are above | 64 MB |
| Flash | Fudan FM25Q64, 8 MiB SPI NOR (JEDEC `a14017`) | XM25QH64A and others, 8 MiB |
| Boot loader | U-Boot 2013.10.0-AK_V3.0.08 (Jan 07 2020) | AK_V3.0.05 |
| Sensor | SOI JX-H62 (id `0xa062`), MIPI 1 lane, 360 Mbps, 1280x720. The "F37" of the board name is misleading | JX-F23, MIPI 2 lanes, 1080p |
| Wi-Fi | RDA5995 on USB (`1e04:8888`), 802.11b/g/n | RTL8188FU (`0bda:f179`) |
| SD card | 1 data line, FAT32 | |
| Pan / tilt | two 4-phase stepper motors, no limit switches | none |
| Sound | speaker with an amplifier; microphone not tested | speaker, microphone |
| Serial console | 115200 8N1, 3.3 V | |

### GPIO

| GPIO | Use | Confirmed on the camera |
|---|---|---|
| 0 | Wi-Fi power, high = on | yes |
| 7, 8, 9, 68 | pan motor (`/dev/ak-motor1`) | yes; the vendor source names it tilt |
| 65, 66, 67, 6 | tilt motor (`/dev/ak-motor0`) | yes; the vendor source names it pan |
| 27 / 28 | I2C clock / data of the sensor | yes |
| 41 | speaker amplifier, low = on | yes |
| 42 | SD card power, low = on | yes |
| 49 | sensor reset | yes |
| 5 | system LED, high = on | no, vendor source |
| 69 | infrared LEDs, high = on | no: no glow seen, stock configuration |
| 80 | IR-cut filter, one pin that holds its level, low = day | it clicks; the direction is from the vendor source |
| 81 | reset button, input, pressed = low. On the TC100 an IR-cut pin: never drive it here | no, stock configuration |
| 82 | SD card detect; the kernel does not use it | no, vendor source |
| 84 | PIR motion sensor, input | no, vendor source |

A GPIO works only when its pad is switched to GPIO in the SoC's shared-pin registers, which the kernel's GPIO driver
does not do. The motor driver does it for its eight pins, `v3/autorun-linux66.sh` for GPIO 69.

### Flash layout

| Offset | Size | Content |
|---|---|---|
| `0x000000` | `0x038000` | U-Boot and its partition table |
| `0x038000` | `0x180000` | stock kernel |
| `0x1B8000` | `0x001000` | MAC address |
| `0x1B9000` | `0x001000` | U-Boot environment |
| `0x1BA000` | `0x200000` | stock system (A and B) |
| `0x3BA000` | `0x1C3000` | **this kernel** (uImage with the device tree) |
| `0x57D000` | `0x1ED000` | **this initramfs** |
| `0x76A000` | `0x096000` | rest of the stock flash |

**The web update and the flash install do not work on this board**, because this is not the TC100's layout. The
device tree marks every partition read-only, the scripts that write the flash refuse this camera, and there is on
purpose no profile in `v3/board/`. Flash it with an external programmer and keep a full dump.

### Known limits

- 720p at most, and no 3D noise reduction: the video memory is too small for its reference picture.
- Automatic day / night: not tested. Its brightness limits were measured on the TC100's sensor.
- Infrared LEDs: not confirmed that the camera has any. PIR sensor and microphone: not tested.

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
the board profile `gwell-h62.conf`.

On this camera (`GWell` in the device tree's model) `install66.sh`, `update66.sh`, `restore-stock.sh` and `flashw`
write nothing.
