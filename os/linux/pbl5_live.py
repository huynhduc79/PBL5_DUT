#!/usr/bin/env python3
"""pbl5_live.py - (chay tren board) gui luong ma hoa truc tiep sang laptop de nghe ngay.

Laptop chay TRUOC:   python D:\\PBL5\\CKi\\linux\\live_player.py
Board chay sau:      python3 /root/pbl5/pbl5_live.py --src mic --to 192.168.137.1

Lam gi:
  1. Dat truoc khoi ctr (dung chung /var/lib/pbl5/ctr_reserved voi pbl5_recorder.py).
  2. Ket noi TCP toi laptop, gui header .chau 32 byte.
  3. Gui lenh START cho FreeRTOS, lay block tu bo dem vong DDR, gui nguyen van qua TCP.
  4. Ctrl+C hoac laptop dong ket noi -> gui STOP.

Du lieu tren duong truyen la BAN MA (.chau). Laptop giai ma bang khoa thu 00..1F.
Khong chay cung luc voi dich vu pbl5-recorder (ca hai deu ra lenh cho FreeRTOS).
"""
import argparse
import mmap
import os
import signal
import socket
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pbl5_ring import RING_ADDR, MAP_SIZE, RingReader, chau_header          # noqa: E402
from pbl5_recorder import (Ctrl, CtrStore, CTR_STATE, CMD_START, CMD_STOP, RC_MEANING,   # noqa: E402
                           SRC, M32, log)

_stop = False


def on_signal(signum, frame):
    global _stop
    _stop = True


def main():
    ap = argparse.ArgumentParser(description="Gui luong .chau truc tiep sang laptop")
    ap.add_argument("--src", choices=SRC, default="mic")
    ap.add_argument("--shift", type=int, default=0, help="0..8 (khuech dai 2^SHIFT)")
    ap.add_argument("--to", default="192.168.137.1", help="IP laptop (ICS = 192.168.137.1)")
    ap.add_argument("--port", type=int, default=5005)
    ap.add_argument("--duration", type=float, default=0, help="tu dung sau N giay (0 = den khi Ctrl+C)")
    ap.add_argument("--key-id", type=int, choices=(0, 1), default=0,
                    help="0 = khoa thu; 1 = khoa that trong sNVM (laptop: live_player.py --key key.hex)")
    ap.add_argument("--force", action="store_true", help="dung ban ghi dang chay (neu co) roi phat truc tiep")
    a = ap.parse_args()

    signal.signal(signal.SIGINT, on_signal)
    signal.signal(signal.SIGTERM, on_signal)

    fd = os.open("/dev/mem", os.O_RDWR | os.O_SYNC)
    ctrl = Ctrl(fd)
    st = ctrl.ack()
    if st["state"] == 2:
        sys.exit("FreeRTOS tu kiem FAIL (xem COM36).")
    if st["state"] == 1:
        if not a.force:
            sys.exit("FreeRTOS dang ghi am (dich vu pbl5-recorder?). Chay: systemctl stop pbl5-recorder\n"
                     "hoac them --force de dung ban ghi do.")
        log("Dung ban ghi dang chay (--force)")
        st = ctrl.command(CMD_STOP)

    log(f"Ket noi toi laptop {a.to}:{a.port} ...")
    try:
        sock = socket.create_connection((a.to, a.port), timeout=5)
    except OSError as e:
        sys.exit(f"Khong ket noi duoc {a.to}:{a.port} ({e}). Laptop da chay live_player.py chua? "
                 "Tuong lua Windows co chan Python khong?")
    sock.settimeout(None)
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

    store = None
    if a.key_id == 0:
        os.makedirs(os.path.dirname(CTR_STATE), exist_ok=True)
        store = CtrStore(CTR_STATE)
        ctr = store.reserve_new((st["last_ctr"] + 1) & M32)
        log(f"Khoa thu. Dat truoc ctr 0x{ctr:08x} .. 0x{store.reserved_end - 1:08x}")
    else:
        ctr = 0
        log("Khoa that (sNVM, key_id 1): ctr do FreeRTOS chon")

    src = SRC[a.src]
    st = ctrl.command(CMD_START, src=src, shift=a.shift, ctr=ctr, key_id=a.key_id)
    if st["rc"] != 0:
        sock.close()
        sys.exit(f"FreeRTOS tu choi START, rc={st['rc']}: {RC_MEANING.get(st['rc'], 'xem COM36')}")

    ring = mmap.mmap(fd, MAP_SIZE, mmap.MAP_SHARED, mmap.PROT_READ, offset=RING_ADDR)
    rr = RingReader(ring, oldest=True)
    h = rr.hdr()
    sock.sendall(chau_header(h["source"], h["shift"], h["fs_milli_hz"], int(time.time()), h["key_id"],
                             h["ctr_start"]))
    log(f"Dang phat truc tiep: nguon {a.src.upper()} SHIFT {a.shift} -> {a.to}:{a.port}  (Ctrl+C de dung)")

    t0 = t_rep = time.time()
    sent = 0
    try:
        while not _stop:
            blocks = rr.poll()
            if blocks:
                data = b"".join(blocks)
                sock.sendall(data)
                sent += len(data)
                if store:
                    store.extend_if_needed(struct.unpack_from(">I", blocks[-1], 2)[0])
            now = time.time()
            if now - t_rep >= 5:
                s = rr.st
                log(f"da gui {sent / 1024:.0f} KB, block={s['blocks']} lapped={s['lapped']} "
                    f"crc_bad={s['bad']} jump={s['jumps']}")
                t_rep = now
            if a.duration and now - t0 >= a.duration:
                break
            time.sleep(0.02)
    except (BrokenPipeError, ConnectionResetError, OSError) as e:
        log(f"Laptop dong ket noi ({e})")
    finally:
        try:
            st = ctrl.command(CMD_STOP)
            log(f"STOP: ctr cuoi 0x{st['last_ctr']:08x}")
        except Exception as e:
            log(f"Loi khi STOP: {e}")
        try:
            sock.close()
        except OSError:
            pass


if __name__ == "__main__":
    main()
