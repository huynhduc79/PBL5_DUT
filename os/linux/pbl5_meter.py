#!/usr/bin/env python3
"""pbl5_meter.py - (chay tren board) do muc am thanh micro NGAY TREN LINUX, khong can LAN/laptop.

    python3 /root/pbl5/pbl5_meter.py                  # tu ra lenh ghi MIC, in muc moi 0,5 s, Ctrl+C de dung
    python3 /root/pbl5/pbl5_meter.py --shift 3        # khuech dai 2^3
    python3 /root/pbl5/pbl5_meter.py --src sine       # kiem tra cong cu bang tieng bip 1 kHz

Cach lam: lay vai block .chau moi nhat trong bo dem vong DDR, giai ma ngay tren board bang
golden model (thu muc refmodel/ dat canh script nay), roi tinh dinh / RMS / % mau = 0.
Board khong du nhanh de giai ma TOAN BO luong bang Python, nen chi lay mau 4 block (256 mau,
~16 ms am thanh) moi lan do - du de biet micro co tin hieu va to hay nho.

Neu dich vu pbl5-recorder dang ghi, script chi "nghe ke" vong DDR (khong ra lenh START/STOP).
Dung khoa thu 00..1F (key_id 0).
"""
import argparse
import math
import mmap
import os
import signal
import struct
import sys
import time
from dataclasses import replace

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from pbl5_ring import RING_ADDR, MAP_SIZE, RING_MAGIC, HDR_SIZE, SLOT_SIZE, crc16      # noqa: E402
from pbl5_recorder import Ctrl, CtrStore, CTR_STATE, CMD_START, CMD_STOP, SRC, M32, log  # noqa: E402

# Python cua anh Yocto co the THIEU vai module chuan (hashlib, hmac, json). pyfallback/ co ban
# thuan Python cua chung; them vao CUOI sys.path nen ban chuan (neu co) van duoc uu tien.
sys.path.append(os.path.join(HERE, "pyfallback"))
# Copy-Item -Recurse cua PowerShell chep LONG thu muc (refmodel/refmodel/...) neu dich da ton tai
if (not os.path.isfile(os.path.join(HERE, "refmodel", "cipher.py"))
        and os.path.isfile(os.path.join(HERE, "refmodel", "refmodel", "cipher.py"))):
    sys.path.insert(0, os.path.join(HERE, "refmodel"))
try:
    from refmodel.cipher import CipherCore                       # noqa: E402
    from refmodel.params import DEFAULT_PARAMS                   # noqa: E402
except ImportError as e:
    if not os.path.isdir(os.path.join(HERE, "refmodel")):
        sys.exit(f"Thieu thu muc refmodel/ canh script ({HERE}/refmodel). Chep tu PBL5_DUT-fpga-rtl-v1/refmodel.")
    have = sorted(os.listdir(os.path.join(HERE, "refmodel")))
    sys.exit(f"Loi nap refmodel: {e!r}\n"
             f"Trong {HERE}/refmodel dang co: {have}\n"
             f"Can co cac file: __init__.py cipher.py fisher_yates.py framing.py kdf.py lts.py params.py")

P16 = replace(DEFAULT_PARAMS, N=16)
DEV_KEY = bytes(range(32))
STATUS_ADDR = 0x91F00000
_stop = False


def on_signal(signum, frame):
    global _stop
    _stop = True


def latest_blocks(ring, k):
    """Lay toi da k block hop le moi nhat trong vong (khong lam xao tron gi)."""
    magic, _, n, _, w = struct.unpack_from("<5I", ring, 0)
    if magic != RING_MAGIC or w == 0:
        return []
    out = []
    for back in range(2, 2 + k):                # bo block moi nhat (co the dang ghi)
        if back > w or back > n - 8:
            break
        i = (w - back) & M32
        off = HDR_SIZE + (i % n) * SLOT_SIZE
        seq, ln = struct.unpack_from("<IH", ring, off)
        if seq != ((i + 1) & M32) or not 16 <= ln <= 152:
            continue
        blk = bytes(ring[off + 8: off + 8 + ln])
        cnt = blk[7]
        end = 12 + 2 * cnt
        if blk[:2] != b"\xa5\x5a" or ln != end + 2 or crc16(blk[2:end]) != struct.unpack_from(">H", blk, end)[0]:
            continue
        out.append(blk)
    return out


def decode_block(blk):
    ctr, idx0, cnt = struct.unpack_from(">IBB", blk, 2)
    core = CipherCore(DEV_KEY, P16, ctr0=ctr)
    core.advance(idx0)
    s = []
    for c in struct.unpack_from(f">{cnt}H", blk, 12):
        p = core.decrypt(c)
        s.append(p - 0x10000 if p & 0x8000 else p)
    return s


def level(s):
    n = len(s)
    mean = sum(s) / n
    rms = math.sqrt(sum((x - mean) ** 2 for x in s) / n)
    peak = max(abs(x) for x in s)
    db = 20 * math.log10(rms / 32768) if rms > 0 else -999.0
    zeros = 100.0 * sum(1 for x in s if x == 0) / n
    bar = "#" * max(0, min(40, int((db + 90) / 2))) if db > -999 else ""
    return peak, rms, db, zeros, bar


def main():
    ap = argparse.ArgumentParser(description="Do muc am thanh micro ngay tren board")
    ap.add_argument("--src", choices=SRC, default="mic")
    ap.add_argument("--shift", type=int, default=0)
    ap.add_argument("--interval", type=float, default=0.5, help="giay giua 2 lan do")
    ap.add_argument("--blocks", type=int, default=4, help="so block giai ma moi lan do (64 mau/block)")
    ap.add_argument("--duration", type=float, default=0, help="tu dung sau N giay (0 = den khi Ctrl+C)")
    a = ap.parse_args()

    signal.signal(signal.SIGINT, on_signal)
    signal.signal(signal.SIGTERM, on_signal)

    fd = os.open("/dev/mem", os.O_RDWR | os.O_SYNC)
    ctrl = Ctrl(fd)
    st = ctrl.ack()
    if st["state"] == 2:
        sys.exit("FreeRTOS tu kiem FAIL (xem COM36).")
    own = st["state"] != 1                       # 1 = dang ghi (vd dich vu pbl5-recorder) -> chi nghe ke
    if own:
        os.makedirs(os.path.dirname(CTR_STATE), exist_ok=True)
        store = CtrStore(CTR_STATE)
        ctr = store.reserve_new((st["last_ctr"] + 1) & M32)
        st = ctrl.command(CMD_START, src=SRC[a.src], shift=a.shift, ctr=ctr, key_id=0)
        if st["rc"] != 0:
            sys.exit(f"FreeRTOS tu choi START, rc={st['rc']}")
        log(f"Bat ghi {a.src.upper()} SHIFT {a.shift}, ctr 0x{ctr:08x}. Noi vao micro... (Ctrl+C de dung)")
    else:
        log("FreeRTOS dang ghi (dich vu pbl5-recorder?) -> chi do ke, khong doi cau hinh")

    ring = mmap.mmap(fd, MAP_SIZE, mmap.MAP_SHARED, mmap.PROT_READ, offset=RING_ADDR)
    stat = mmap.mmap(fd, mmap.PAGESIZE, mmap.MAP_SHARED, mmap.PROT_READ, offset=STATUS_ADDR)
    time.sleep(0.4)                               # cho vai block dau
    t0 = time.time()
    print("   t   |  dinh   RMS    dBFS  mau=0 | clip  I2S | muc")
    try:
        while not _stop:
            t1 = time.time()
            blks = latest_blocks(ring, a.blocks)
            fpga_status = struct.unpack_from("<I", stat, 0x5C)[0]
            clip = struct.unpack_from("<I", stat, 0xF4)[0]
            if not blks:
                print(f"{t1 - t0:6.1f} | (chua co block - FreeRTOS co dang ghi khong? xem COM36)")
            else:
                s = []
                for b in blks:
                    s += decode_block(b)
                peak, rms, db, zeros, bar = level(s)
                i2s = 1 if fpga_status & (1 << 6) else 0
                print(f"{t1 - t0:6.1f} | {peak:6d} {rms:7.1f} {db:6.1f} {zeros:5.1f}% | {clip:5d}  {i2s}  | {bar}",
                      flush=True)
            if a.duration and time.time() - t0 >= a.duration:
                break
            time.sleep(max(0.0, a.interval - (time.time() - t1)))
    finally:
        if own:
            try:
                st = ctrl.command(CMD_STOP)
                log(f"STOP: ctr cuoi 0x{st['last_ctr']:08x}")
            except Exception as e:
                log(f"Loi khi STOP: {e}")


if __name__ == "__main__":
    main()
