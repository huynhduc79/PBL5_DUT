"""
Va script khoi dong U-Boot (boot.scr.uimg / boot.scr) tren phan vung 1 (FAT "boot") cua the SD
de Linux KHONG dung vung nho cua FreeRTOS va KHONG dung hart 1.

Them vao truoc lenh "bootm go":
    fdt resize 4096
    fdt mknode /reserved-memory freertos@91800000
    fdt set /reserved-memory/freertos@91800000 reg <0x0 0x91800000 0x0 0x800000>
    fdt set /reserved-memory/freertos@91800000 no-map
    fdt set /cpus/cpu@1 status disabled

Cach dung (cam the SD vao laptop, phan vung "boot" hien thanh o dia, vd E:):
    python patch_bootscr.py E:\\             # chay thu, chi in noi dung
    python patch_bootscr.py E:\\ --write     # sao luu file cu (.bak) roi ghi file moi
    python patch_bootscr.py E:\\ --restore   # tra lai file .bak
"""
import argparse
import os
import shutil
import struct
import sys
import time
import zlib

MAGIC = 0x27051956
IH_TYPE_SCRIPT = 6
MARK = "freertos@91800000"
PATCH = f"""
# --- AMP: chua vung nho FreeRTOS (U54_1) va tat hart 1 cho Linux ---
fdt resize 4096
fdt mknode /reserved-memory {MARK}
fdt set /reserved-memory/{MARK} reg <0x0 0x91800000 0x0 0x800000>
fdt set /reserved-memory/{MARK} no-map
fdt set /cpus/cpu@1 status disabled
# --- het phan AMP ---
"""
HDR = ">IIIIIIIBBBB32s"  # magic hcrc time size load ep dcrc os arch type comp name


def parse(blob):
    if len(blob) < 64:
        sys.exit("LOI: file qua ngan, khong phai uImage.")
    f = list(struct.unpack(HDR, blob[:64]))
    if f[0] != MAGIC:
        sys.exit("LOI: sai magic, khong phai legacy uImage (mkimage -T script).")
    if f[9] != IH_TYPE_SCRIPT:
        sys.exit(f"LOI: uImage khong phai loai script (type={f[9]}).")
    data = blob[64:64 + f[3]]
    if zlib.crc32(data) & 0xFFFFFFFF != f[6]:
        sys.exit("LOI: CRC du lieu khong khop, file da hong.")
    # Bang do dai: cac so BE32, ket thuc bang 0; script la anh dau tien
    n = struct.unpack(">I", data[0:4])[0]
    if struct.unpack(">I", data[4:8])[0] != 0:
        sys.exit("LOI: script co nhieu anh con, khong ho tro.")
    return f, data[8:8 + n].decode("utf-8", "replace")


def build(fields, text):
    body = text.encode()
    data = struct.pack(">II", len(body), 0) + body
    f = list(fields)
    f[1] = 0
    f[2] = int(time.time())
    f[3] = len(data)
    f[6] = zlib.crc32(data) & 0xFFFFFFFF
    hdr = struct.pack(HDR, *f)
    f[1] = zlib.crc32(hdr) & 0xFFFFFFFF
    return struct.pack(HDR, *f) + data


def find_script(root):
    for name in ("boot.scr.uimg", "boot.scr"):
        p = os.path.join(root, name)
        if os.path.isfile(p):
            return p
    sys.exit(f"LOI: khong thay boot.scr.uimg / boot.scr trong {root}. "
             "Kiem tra lai o dia cua phan vung 'boot' (co file fitImage).")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("root", help="O dia phan vung boot cua the SD, vd E:\\")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--restore", action="store_true")
    a = ap.parse_args()

    path = find_script(a.root)
    bak = path + ".bak"
    if a.restore:
        if not os.path.isfile(bak):
            sys.exit(f"LOI: khong co {bak}")
        shutil.copyfile(bak, path)
        print(f"Da tra lai {path} tu {bak}")
        return

    fields, text = parse(open(path, "rb").read())
    print(f"File: {path}\n----- script hien tai -----\n{text.rstrip()}\n---------------------------")
    if MARK in text:
        print("Script DA duoc va tu truoc. Khong lam gi.")
        return

    lines = text.splitlines(keepends=True)
    idx = next((i for i, l in enumerate(lines) if l.strip().startswith("bootm go")), None)
    if idx is None:
        sys.exit("LOI: khong tim thay dong 'bootm go' de chen. Gui noi dung script cho Claude.")
    new_text = "".join(lines[:idx]) + PATCH + "".join(lines[idx:])
    out = build(fields, new_text)

    # Tu kiem tra: doc lai uImage vua tao
    _, check = parse(out)
    assert check == new_text

    print("----- script moi -----\n" + new_text.rstrip() + "\n----------------------")
    if not a.write:
        print("CHAY THU xong, chua ghi. Them --write de ghi that.")
        return
    if not os.path.isfile(bak):
        shutil.copyfile(path, bak)
        print(f"Da sao luu file cu -> {bak}")
    with open(path, "wb") as fo:
        fo.write(out)
        fo.flush()
        os.fsync(fo.fileno())
    print(f"DA GHI {path}. Eject the SD roi cam lai vao board.")


if __name__ == "__main__":
    main()
