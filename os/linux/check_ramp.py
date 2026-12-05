#!/usr/bin/env python3
"""check_ramp.py - (chay tren PC) giai ma file .chau ghi tu nguon RAMP va kiem mau lien tiep.

    python D:\\PBL5\\CKi\\linux\\check_ramp.py rec_20261125_150000_00001234.chau

Dung khoa thu 00 01 .. 1F (key_id 0) va bo giai ma tham chieu tools/decode_chau.py
trong repo PBL5_DUT. RAMP dung thi ban ro giai ra phai tang deu 1 moi mau (quay vong 16 bit).
"""
import os
import struct
import sys

REPO = os.environ.get("PBL5_DUT", r"D:\PBL5\CKi\PBL5_DUT-fpga-rtl-v1")
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, "tools"))
from decode_chau import decode_chau          # noqa: E402

DEV_KEY = bytes(range(32))


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    path = sys.argv[1]
    data = open(path, "rb").read()
    src, key_id, first_ctr = data[11], struct.unpack(">I", data[24:28])[0], struct.unpack(">I", data[28:32])[0]
    print(f"{path}: {len(data)} byte, nguon={src} (1 = RAMP), key_id={key_id}, first_ctr=0x{first_ctr:08x}")
    key = DEV_KEY
    if len(sys.argv) > 2:                                   # check_ramp.py file.chau key.hex
        key = bytes.fromhex("".join(open(sys.argv[2], encoding="utf-8-sig").read().split()))
    elif key_id != 0:
        print(f"CANH BAO: file ma bang key_id={key_id} - them duong dan key.hex lam tham so thu 2")
    fs, s = decode_chau(data, key)
    u = [x & 0xFFFF for x in s]
    bad = [i for i in range(1, len(u)) if (u[i] - u[i - 1]) & 0xFFFF != 1]
    print(f"Giai ma {len(s)} mau ({len(s) / fs:.2f} s @ {fs:g} Hz). Mau dau: {u[:6]} ... cuoi: {u[-3:]}")
    if bad:
        print(f"SAI: {len(bad)} cho khong lien tiep, dau tien tai mau {bad[0]}: {u[bad[0] - 2:bad[0] + 3]}")
        sys.exit(1)
    print("KHOP: moi mau tang dung 1 -> FPGA ma hoa, FreeRTOS dong block, vong DDR, Linux ghi file deu dung.")


if __name__ == "__main__":
    main()
