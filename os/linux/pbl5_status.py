#!/usr/bin/env python3
"""pbl5_status.py - Linux doc trang thai FreeRTOS (U54_1) va khoi FPGA audio_crypt.

Chay tren board (root):
    python3 pbl5_status.py          # in 1 lan
    python3 pbl5_status.py -w       # in moi giay, Ctrl+C de thoat

Chi DOC. Khong doc OUT_DATA (0x40000540): moi lan doc o do la rut mat 1 mau.
Bang trang thai do FreeRTOS ghi o 0x91F00000 (xem src/application/inc/audio_shm.h).
"""
import mmap
import os
import struct
import sys
import time

FPGA_BASE, FPGA_VERSION_OFF = 0x40000000, 0x560
SHM_BASE, SHM_MAGIC = 0x91F00000, 0x35424C50

FIELDS = ("magic step seq version selftest_rc reg_out01 reg_out2 golden_bad seconds "
          "words_per_s blocks_per_s n_words n_blocks n_bytes n_gaps n_seq_err n_crc_bad "
          "n_invalid ctr32 fifo_max drop_cnt sample_cnt cycles_max fpga_status first_len").split()
FMT = "<4IiIII" + "I" * 17          # 25 truong 32 bit (selftest_rc co dau)


def map_page(fd, addr):
    return mmap.mmap(fd, mmap.PAGESIZE, mmap.MAP_SHARED, mmap.PROT_READ, offset=addr)


def show(fpga, shm):
    ver = struct.unpack_from("<I", fpga, FPGA_VERSION_OFF)[0]
    print(f"FPGA VERSION @0x40000560 = 0x{ver:08x} -> "
          f"{'OK (bitstream ma hoa)' if ver == 0x00020100 else 'SAI (chua nap bitstream ma hoa?)'}")

    s = dict(zip(FIELDS, struct.unpack_from(FMT, shm, 0)))
    if s["magic"] != SHM_MAGIC:
        print(f"FreeRTOS: chua thay bang trang thai (magic = 0x{s['magic']:08x}). "
              "FreeRTOS chua chay buoc 2, hoac sai payload.")
        return
    reg = f"{s['reg_out01'] >> 16:04x} {s['reg_out01'] & 0xFFFF:04x} {s['reg_out2']:04x}"
    print(f"FreeRTOS buoc {s['step']}  seq={s['seq']}  tu kiem rc={s['selftest_rc']} "
          f"({'PASS' if s['selftest_rc'] == 0 else 'FAIL'})  REG={reg} (mong doi b44a 646d f72c)")
    ok = (s["golden_bad"] == 0 and s["n_gaps"] == 0 and s["n_seq_err"] == 0 and s["n_crc_bad"] == 0)
    print(f"  t={s['seconds']}s  mau/s={s['words_per_s']} (mong doi ~15625)  block/s={s['blocks_per_s']} (~244)")
    print(f"  tong: mau={s['n_words']} block={s['n_blocks']} byte={s['n_bytes']}  ctr=0x{s['ctr32']:08x}")
    print(f"  golden_sai={s['golden_bad']} gap={s['n_gaps']} seq_err={s['n_seq_err']} "
          f"crc_bad={s['n_crc_bad']} invalid={s['n_invalid']}  -> {'OK' if ok else 'CO LOI'}")
    print(f"  FPGA: fifo_max={s['fifo_max']} DROP_CNT={s['drop_cnt']} SAMPLE_CNT={s['sample_cnt']} "
          f"CYCLES_MAX={s['cycles_max']} STATUS=0x{s['fpga_status']:03x}")
    n = s["first_len"]
    if 0 < n <= 144:
        blk = bytes(shm[100:100 + n])
        print(f"  block dau ({n} B): {blk[:12].hex(' ')} | C: {blk[12:28].hex(' ')} ... crc {blk[-2:].hex()}")


def main():
    watch = "-w" in sys.argv
    fd = os.open("/dev/mem", os.O_RDONLY | os.O_SYNC)
    fpga, shm = map_page(fd, FPGA_BASE), map_page(fd, SHM_BASE)
    try:
        while True:
            show(fpga, shm)
            if not watch:
                break
            print("-" * 60)
            time.sleep(1)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
