"""v3/gwell/build-image.py: only the kernel and initrd areas change, the overlay and S39tc100 go in, bad input is refused."""
import importlib.util
import lzma
import os
import re
import struct
import subprocess
import sys
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(ROOT, "v3", "gwell", "build-image.py")
SLOT = 100000
spec = importlib.util.spec_from_file_location("gwell_image", TOOL)
gw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gw)


def run(tmp, env=None, kernel=b"K" * 5000):
    env = env or b"initrd=0x81000000,%d x\0sf read 0x80C00000 0x3BA000 0x1C3000; sf read 0x81000000 0x57D000 0x1ED000\0" % SLOT
    base = bytearray(b"\xa5" * (8 << 20))
    base[0x1B9008:0x1B9008 + len(env)] = env
    f = [1, 0o100755, 0, 0, 1] + [0] * 8
    cpio = gw.cpio_write([["etc/init.d/S39tc100", f, b"old"], ["bin/x", f, b"keep"]])
    data = {"base": bytes(base), "kernel": kernel, "dtb": b"D" * 100, "initrd": lzma.compress(cpio, check=lzma.CHECK_CRC32) + b"\0" * 64}
    args = [sys.executable, TOOL, "--out", str(tmp / "out"), "--overlay", str(tmp / "ov")]
    for k, v in data.items():
        (tmp / k).write_bytes(v)
        args += ["--" + k, str(tmp / k)]
    (tmp / "ov" / "lib" / "firmware").mkdir(parents=True)
    (tmp / "ov" / "lib" / "firmware" / "fw.bin").write_bytes(b"FW")
    return subprocess.run(args, capture_output=True, text=True), bytes(base)


def test_image(tmp_path):
    r, base = run(tmp_path)
    assert r.returncode == 0, r.stderr
    img = (tmp_path / "out").read_bytes()
    k, i = 0x3BA000, 0x57D000
    assert len(img) == len(base) and img[:k] == base[:k] and img[i + SLOT:] == base[i + SLOT:]
    h = struct.unpack(">7I4B32s", img[k:k + 64])
    body = img[k + 64:k + 64 + h[3]]
    assert body == b"K" * 5000 + b"D" * 100 and h[6] == zlib.crc32(body)
    assert h[1] == zlib.crc32(img[k:k + 4] + bytes(4) + img[k + 8:k + 64])
    d = lzma.LZMADecompressor()
    files = {n: (f[1], b) for n, f, b in gw.cpio_read(d.decompress(img[i:i + SLOT]))}
    with open(os.path.join(ROOT, "v3", "S39tc100-linux66"), "rb") as f:
        assert files["etc/init.d/S39tc100"] == (0o100755, f.read())
    assert files["bin/x"][1] == b"keep" and files["lib/firmware/fw.bin"][1] == b"FW" and files["lib"][0] == 0o40755


def test_refuses_other_layout(tmp_path):
    r, _ = run(tmp_path, env=b"bootcmd=run boot_normal\0")
    assert r.returncode != 0 and not (tmp_path / "out").exists()


def test_refuses_large_kernel(tmp_path):
    r, _ = run(tmp_path, kernel=b"K" * 0x1C3000)
    assert r.returncode != 0 and not (tmp_path / "out").exists()


def test_board_is_not_installable():
    for n in os.listdir(os.path.join(ROOT, "v3", "board")):
        with open(os.path.join(ROOT, "v3", "board", n)) as f:
            assert "0xa062" not in f.read()


def test_flash_writers_refuse_the_board():
    """Every script that writes the TC100's flash layout stops on this camera before it does anything."""
    for n in ("install/install66.sh", "install/update66.sh", "install/restore-stock.sh", "linux66-sd/flashw"):
        with open(os.path.join(ROOT, "v3", n)) as f:
            code = [line for line in f if line.strip() and not line.startswith("#")]
        assert code[0].startswith("grep -qs GWell /proc/device-tree/model && {") and "exit 1" in code[0], n


def test_ircut_holds_one_pin(tmp_path):
    """The filter follows the level of GPIO 80 (592); 593 is the reset button of this camera and is never driven."""
    with open(os.path.join(ROOT, "bin", "setconf")) as f:
        s = f.read()
    code = "\n".join(re.findall(r"^(?:kv|bd)\(\).*$", s, re.M)) + "\n" + re.search(r"^ircut\(\).*?^}", s, re.M | re.S).group(0)
    boot, model = tmp_path / "boot.conf", tmp_path / "model"
    profile = os.path.join(ROOT, "v3", "gwell", "gwell-h62.conf")

    def run(v, board=profile, boot_text="", model_text="GWell x"):
        boot.write_text(boot_text)
        model.write_text(model_text)
        c = code
        for a, b in (("/mnt/config/boot.conf", boot), ("/tmp/board.conf", board), ("/proc/device-tree/model", model), ("/tmp/.ircut.lock", tmp_path / "lock")):
            assert a in c
            c = c.replace(a, str(b))
        c = 'gpio_out() { echo "$1=$2"; }\nusleep() { :; }\n' + c + "\nircut %d" % v
        return subprocess.run(["sh", "-c", c], capture_output=True, text=True, timeout=20).stdout.split()

    assert run(1) == ["592=0"] and run(0) == ["592=1"]
    assert run(1, board="/none") == ["592=0"] and run(0, board="/none") == ["592=1"]
    assert run(0, boot_text="IRCUT_NIGHT_LEVEL=0\n") == ["592=0"]
    assert run(1, boot_text="IRCUT_NIGHT_LEVEL=0\n") == ["592=1"]
    assert run(0, board="/none", model_text="TC100") == ["592=0", "593=1", "593=0"]
