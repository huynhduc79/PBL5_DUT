#!/usr/bin/env python3
"""analyze_chau.py - (chay tren PC) giai ma .chau va chan doan tin hieu micro.

    python D:\\PBL5\\CKi\\linux\\analyze_chau.py D:\\PBL5\\CKi\\captures\\mic\\rec_....chau

In: bien do lon nhat, RMS, ty le mau = 0, bit nao luon 0 / luon 1, va ket luan.
Dung khoa thu 00 01 .. 1F (key_id 0).
"""
import math
import os
import struct
import sys

REPO = os.environ.get("PBL5_DUT", r"D:\PBL5\CKi\PBL5_DUT-fpga-rtl-v1")
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, "tools"))
from decode_chau import decode_chau          # noqa: E402


def analyze(path):
    data = open(path, "rb").read()
    src, shift = data[11], data[10]
    fs, s = decode_chau(data, bytes(range(32)))
    n = len(s)
    if n == 0:
        print(f"{path}: khong co mau")
        return
    u = [x & 0xFFFF for x in s]
    or_all = and_all = 0
    and_all = 0xFFFF
    for x in u:
        or_all |= x
        and_all &= x
    zeros = sum(1 for x in s if x == 0)
    minus1 = sum(1 for x in s if x == -1)
    peak = max(abs(x) for x in s)
    mean = sum(s) / n
    rms = math.sqrt(sum((x - mean) ** 2 for x in s) / n)
    dbfs = 20 * math.log10(rms / 32768) if rms > 0 else float("-inf")
    # bien do theo tung 0,5 s de thay luc noi / luc im
    win = int(fs // 2)
    seg = [max(abs(x) for x in s[i:i + win]) for i in range(0, n - win + 1, win)]

    print(f"\n{os.path.basename(path)}  nguon={['MIC', 'RAMP', 'SINE'][src] if src < 3 else src} SHIFT={shift}")
    print(f"  {n} mau ({n / fs:.1f} s)  dinh={peak}  RMS={rms:.1f} ({dbfs:.1f} dBFS)  trung binh={mean:.1f}")
    print(f"  mau = 0: {100 * zeros / n:.1f} %   mau = -1: {100 * minus1 / n:.1f} %")
    print(f"  bit luon 0: {(~or_all) & 0xFFFF:016b}   bit luon 1: {and_all:016b}")
    print(f"  dinh moi 0,5 s: {seg[:24]}")

    if zeros == n:
        print("  => TAT CA = 0: duong SD luon thap. Kiem: VDD micro (chan 1), GND, SD -> chan 38,\n"
              "     va L/R PHAI noi GND (L/R de ho / noi 3,3 V thi micro phat o kenh PHAI, FPGA doc kenh TRAI).")
    elif minus1 + zeros == n:
        print("  => Chi co 0 / -1: SD gan nhu dung yen, micro khong phat. Kiem nguon va SCK/WS (chan 12 / 35).")
    elif peak < 64:
        print(f"  => Co tin hieu nhung RAT NHO (dinh {peak}). Micro chay; tang --shift (2..4) hoac noi gan hon.")
    elif rms < 30 and peak < 2000:
        print("  => Co tin hieu, hoi nho. Thu --shift 2 hoac 3.")
    else:
        print("  => Tin hieu binh thuong. Neu van khong nghe ro: tang am luong / --shift, hoac kiem loa.")


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    for p in sys.argv[1:]:
        analyze(p)


if __name__ == "__main__":
    main()
