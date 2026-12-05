#!/usr/bin/env python3
"""pbl5_ring.py - Linux lay block .chau tu bo dem vong DDR cua FreeRTOS (buoc 3).

Chay tren board (root):
    python3 pbl5_ring.py                    # chi kiem tra, in thong ke moi giay
    python3 pbl5_ring.py -t 10 -o /root     # ghi 10 giay ra file rec_..._<ctr>.chau
    python3 pbl5_ring.py --oldest -t 5 -o . # lay tu block cu nhat con trong vong

Vong o 0x91F01000 (xem src/application/inc/audio_ring.h). Script CHI DOC vung nho.
Kiem moi block: do dai, sync 0xA55A, CRC-16/CCITT-FALSE, ctr/idx noi tiep block truoc.
"""
import argparse
import binascii
import mmap
import os
import struct
import sys
import time

RING_ADDR = 0x91F01000
RING_MAGIC = 0x474E4952
HDR_SIZE, SLOT_SIZE = 64, 160
HDR_NAMES = ("magic version n_slots slot_size write_idx boot_id source shift "
             "key_id ctr_start fs_milli_hz too_long").split()
MAP_SIZE = 0xA1000                       # >= 64 + 4096*160 = 0xA0040, lam tron len boi so trang
M32 = 0xFFFFFFFF


def crc16(data):
    """CRC-16/CCITT-FALSE. binascii.crc_hqx (viet bang C) voi init 0xFFFF cho dung thuat toan nay,
    nhanh hon vong lap Python nhieu lan - can thiet tren U54 (244 block/s)."""
    return binascii.crc_hqx(data, 0xFFFF)


def chau_header(source, shift, fs_milli, start_unix, key_id, first_ctr):
    """Header file .chau 32 byte (hop dong v1.0, big-endian)."""
    return struct.pack(">4sB3BBBBBIQII", b"CHAU", 1, 1, 0, 0, 16, 1, shift, source,
                       fs_milli, start_unix, key_id, first_ctr)


class RingReader:
    """Doc vong tu mot buffer (mmap /dev/mem tren board, hoac bytes khi thu tren PC)."""

    def __init__(self, buf, oldest=False):
        self.b = buf
        self.oldest = oldest
        self.boot_id = None
        self.e = 0                       # chi so block ke tiep can doc
        self.expect = None               # (ctr, idx) mong doi cua block ke tiep
        self.st = dict(blocks=0, bytes=0, samples=0, lapped=0, torn=0, bad=0, jumps=0, gaps=0)

    def hdr(self):
        return dict(zip(HDR_NAMES, struct.unpack_from("<12I", self.b, 0)))

    def _check(self, blk):
        """Tra (ctr, idx0, count, flags) neu block hop le, None neu hong."""
        if len(blk) < 16:
            return None
        sync, ctr, idx0, cnt, flags, _, _drop = struct.unpack_from(">HIBBBBH", blk, 0)
        end = 12 + 2 * cnt
        if sync != 0xA55A or not 1 <= cnt <= 64 or len(blk) != end + 2:
            return None
        if crc16(blk[2:end]) != struct.unpack_from(">H", blk, end)[0]:
            return None
        return ctr, idx0, cnt, flags

    def poll(self):
        """Lay moi block moi. Tra list block (bytes) hop le, theo thu tu."""
        h = self.hdr()
        if h["magic"] != RING_MAGIC:
            return []
        n = h["n_slots"]
        if h["boot_id"] != self.boot_id:               # FreeRTOS (khoi dong) lai luong
            self.boot_id = h["boot_id"]
            w = h["write_idx"]
            if not self.oldest:
                self.e = w                             # chi lay block moi tu bay gio
            else:                                      # block cu nhat con chac chan nguyen ven
                self.e = (w - (n - 64)) & M32 if w > n - 64 else 0
            self.expect = None
        out = []
        while True:
            w = self.hdr()["write_idx"]
            ahead = (w - self.e) & M32
            if ahead == 0:
                break
            if ahead > n - 8:                          # Linux cham qua, bi ghi de
                skip = ahead - (n - 64)
                self.st["lapped"] += skip
                self.e = (self.e + skip) & M32
                continue
            off = HDR_SIZE + (self.e % n) * SLOT_SIZE
            seq, ln = struct.unpack_from("<IH", self.b, off)
            if seq != ((self.e + 1) & M32) or ln > 152:
                self.st["torn"] += 1
                self.e = (self.e + 1) & M32
                continue
            blk = bytes(self.b[off + 8: off + 8 + ln])
            seq2 = struct.unpack_from("<I", self.b, off)[0]
            self.e = (self.e + 1) & M32
            if seq2 != seq:
                self.st["torn"] += 1
                continue
            info = self._check(blk)
            if info is None:
                self.st["bad"] += 1
                continue
            ctr, idx0, cnt, flags = info
            if self.expect is not None and self.expect != (ctr, idx0):
                self.st["jumps"] += 1                  # mat block sau ma hoa
            nxt = idx0 + cnt
            self.expect = ((ctr + 1) & M32, 0) if nxt >= 64 else (ctr, nxt)
            if flags & 1:
                self.st["gaps"] += 1
            self.st["blocks"] += 1
            self.st["bytes"] += len(blk)
            self.st["samples"] += cnt
            out.append(blk)
        return out


def main():
    ap = argparse.ArgumentParser(description="Doc block .chau tu bo dem vong cua FreeRTOS")
    ap.add_argument("-t", "--time", type=float, default=0, help="so giay chay (0 = den khi Ctrl+C)")
    ap.add_argument("-o", "--outdir", help="thu muc ghi file .chau (bo trong = chi kiem tra)")
    ap.add_argument("--oldest", action="store_true", help="bat dau tu block cu nhat con trong vong")
    a = ap.parse_args()

    fd = os.open("/dev/mem", os.O_RDONLY | os.O_SYNC)
    buf = mmap.mmap(fd, MAP_SIZE, mmap.MAP_SHARED, mmap.PROT_READ, offset=RING_ADDR)
    rr = RingReader(buf, oldest=a.oldest)

    h = rr.hdr()
    if h["magic"] != RING_MAGIC:
        print(f"Chua thay bo dem vong (magic 0x{h['magic']:08x}). FreeRTOS buoc 3 chua chay?")
    else:
        print(f"Vong: {h['n_slots']} o x {h['slot_size']} B, write_idx={h['write_idx']}, "
              f"nguon={h['source']} key_id={h['key_id']} ctr_start=0x{h['ctr_start']:08x}")

    f, path = None, None
    t0 = t_last = time.time()
    last = dict(rr.st)
    try:
        while True:
            blocks = rr.poll()
            if blocks and a.outdir and f is None:
                h = rr.hdr()
                first_ctr = struct.unpack_from(">I", blocks[0], 2)[0]
                name = time.strftime("rec_%Y%m%d_%H%M%S_", time.localtime()) + f"{first_ctr:08x}.chau"
                path = os.path.join(a.outdir, name)
                f = open(path, "wb")
                f.write(chau_header(h["source"], h["shift"], h["fs_milli_hz"], int(time.time()),
                                    h["key_id"], first_ctr))
            if f:
                for blk in blocks:
                    f.write(blk)
            now = time.time()
            if now - t_last >= 1.0:
                s = rr.st
                print(f"t={now - t0:5.1f}s block/s={s['blocks'] - last['blocks']:4d} "
                      f"mau/s={s['samples'] - last['samples']:6d} | tong block={s['blocks']} "
                      f"byte={s['bytes']} | lapped={s['lapped']} torn={s['torn']} "
                      f"crc_bad={s['bad']} jump={s['jumps']} gap={s['gaps']}")
                sys.stdout.flush()
                last, t_last = dict(s), now
            if a.time and now - t0 >= a.time:
                break
            time.sleep(0.05)
    except KeyboardInterrupt:
        pass
    if f:
        f.flush()
        os.fsync(f.fileno())
        f.close()
        print(f"Da ghi {path} ({os.path.getsize(path)} byte)")
    ok = all(rr.st[k] == 0 for k in ("lapped", "torn", "bad", "jumps"))
    print("KET QUA:", "OK" if ok and rr.st["blocks"] else "CO LOI / KHONG CO BLOCK", rr.st)


if __name__ == "__main__":
    main()
