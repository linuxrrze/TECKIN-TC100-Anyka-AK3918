#!/usr/bin/env python3
"""Build the flash image of the GWell AK3918EV300_JW_F37_V10 camera.

build-image.py --base DUMP.bin --kernel zImage --dtb board.dtb --initrd c66rd.gz
               [--overlay DIR] --out IMAGE.bin

--base     8 MiB image of THIS camera whose U-Boot environment already loads the
           kernel from 0x3BA000 and the initramfs from 0x57D000 (checked)
--initrd   tc100test/c66rd.gz of a release; S39tc100 is replaced by this
           repository's v3/S39tc100-linux66
--overlay  files added to the initramfs: lib/firmware/rda5995_usb_*.bin, and
           etc/user.pwd if you want a login without a card. Never commit them.

Only the kernel and initrd areas change. The image holds the data of your camera
(MAC address, settings): do not publish it.
"""
import argparse
import lzma
import os
import struct
import sys
import time
import zlib

KOFF, KMAX = 0x3BA000, 0x1C3000
ROFF, RMAX = 0x57D000, 0x1ED000
FLASH = 8 << 20
LOAD = 0x80008000
S39 = "etc/init.d/S39tc100"
HERE = os.path.dirname(os.path.abspath(__file__))


def read(path):
    with open(path, "rb") as f:
        return f.read()


def pad4(n):
    return -n & 3


def uimage(data):
    head = struct.pack(">7I4B32s", 0x27051956, 0, int(time.time()), len(data), LOAD, LOAD,
                       zlib.crc32(data), 5, 2, 2, 0, b"Linux-6.18-gwell")
    return head[:4] + struct.pack(">I", zlib.crc32(head)) + head[8:] + data


def cpio_read(d):
    """newc archive -> list of [name, 13 header fields, data]"""
    out, o = [], 0
    while True:
        if d[o:o + 6] != b"070701":
            sys.exit("bad cpio magic at %#x" % o)
        f = [int(d[o + 6 + 8 * i:o + 14 + 8 * i], 16) for i in range(13)]
        name = d[o + 110:o + 109 + f[11]].decode()
        start = o + 110 + f[11] + pad4(110 + f[11])
        if name == "TRAILER!!!":
            return out
        out.append([name, f, d[start:start + f[6]]])
        o = start + f[6] + pad4(f[6])


def cpio_write(entries):
    out = bytearray()
    for name, f, data in entries + [["TRAILER!!!", [0, 0, 0, 0, 1] + [0] * 8, b""]]:
        f = list(f)
        f[6], f[11] = len(data), len(name) + 1
        out += b"070701" + b"".join(b"%08X" % x for x in f) + name.encode() + b"\0"
        out += b"\0" * pad4(len(out))
        out += data + b"\0" * pad4(len(data))
    return bytes(out)


def build_initrd(packed, overlay):
    entries = cpio_read(lzma.LZMADecompressor(lzma.FORMAT_XZ).decompress(packed))
    index = {e[0]: e for e in entries}
    if S39 not in index:
        sys.exit("no %s in the initramfs" % S39)
    index[S39][2] = read(os.path.join(HERE, "..", "S39tc100-linux66"))
    ino = max(e[1][0] for e in entries)

    def put(name, mode, data):
        nonlocal ino
        if name in index:
            index[name][2] = data
            return
        ino += 1
        e = [name, [ino, mode, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0], data]
        entries.append(e)
        index[name] = e

    for root, dirs, files in os.walk(overlay or os.devnull):
        dirs.sort()
        for n in sorted(files):
            path = os.path.join(root, n)
            rel = os.path.relpath(path, overlay)
            parts = rel.split("/")
            for i in range(1, len(parts)):
                if "/".join(parts[:i]) not in index:
                    put("/".join(parts[:i]), 0o40755, b"")
            put(rel, 0o100600 if rel == "etc/user.pwd" else 0o100644, read(path))
    # CRC32 and a 1 MiB dictionary: what the kernel's decoder handles in 64 MB
    return lzma.compress(cpio_write(entries), lzma.FORMAT_XZ, lzma.CHECK_CRC32,
                         filters=[{"id": lzma.FILTER_LZMA2, "preset": 9 | lzma.PRESET_EXTREME,
                                   "dict_size": 1 << 20}])


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for a in ("base", "kernel", "dtb", "initrd", "out"):
        p.add_argument("--" + a, required=True)
    p.add_argument("--overlay")
    a = p.parse_args()

    img = bytearray(read(a.base))
    if len(img) != FLASH:
        sys.exit("the base image is not 8 MiB")
    boot = bytes(img[:0x1BA000])
    i = boot.find(b"initrd=0x81000000,")
    if i < 0 or b"0x3BA000 0x1C3000" not in boot or b"0x57D000 0x1ED000" not in boot:
        sys.exit("the U-Boot environment of the base image does not boot this layout")
    slot = int(boot[i + 18:i + 30].split()[0])      # the size the kernel is told

    kernel = uimage(read(a.kernel) + read(a.dtb))
    initrd = build_initrd(read(a.initrd), a.overlay)
    for what, size, limit in (("kernel", len(kernel), KMAX), ("initramfs", len(initrd), min(slot, RMAX))):
        print("%-9s %7d of %7d bytes" % (what, size, limit))
        if size > limit:
            sys.exit("the %s is too large" % what)
    img[KOFF:KOFF + KMAX] = kernel.ljust(KMAX, b"\xff")
    img[ROFF:ROFF + slot] = initrd.ljust(slot, b"\0")
    with open(a.out, "wb") as f:
        f.write(img)
    print("wrote", a.out)


if __name__ == "__main__":
    main()
