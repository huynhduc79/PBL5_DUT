#!/usr/bin/env python3
"""pbl5_recorder.py - Dich vu ghi am (buoc 4), chay tren Linux cua board.

  1. Dat truoc khoi ctr 2^20 (luu o /var/lib/pbl5/ctr_reserved, fsync TRUOC khi dung).
  2. Gui lenh START (nguon, SHIFT, ctr) cho FreeRTOS qua vung lenh 0x91F00800.
  3. Lay block .chau tu bo dem vong 0x91F01000, ghi file 60 s:
        /var/lib/pbl5/spool/rec_YYYYMMDD_HHMMSS_<ctr>.chau.part  ->  /var/lib/pbl5/ready/....chau
     Thu muc ready/ la noi buoc 5 (upload Google Drive) lay file.
  4. Nhan SIGINT/SIGTERM (Ctrl+C, systemctl stop): gui STOP, lay not block, dong file.

Chay tay:   python3 pbl5_recorder.py --src mic --seconds 60
            python3 pbl5_recorder.py --src ramp --seconds 10 --duration 25   # thu nhanh
Dich vu:    systemctl start pbl5-recorder   (xem install.sh)

Luu y: hien dung khoa thu (key_id 0, K = 00 01 .. 1F). KHONG phai ban ghi bi mat.
Chinh sach ctr tam thoi do Linux giu (hop dong v1.0 yeu cau sNVM phia FreeRTOS - viec con lai).
"""
import argparse
import json
import mmap
import os
import signal
import socket
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pbl5_ring import RING_ADDR, MAP_SIZE, RingReader, chau_header   # noqa: E402

CTRL_ADDR, CTRL_MAGIC = 0x91F00800, 0x4C525443
STATUS_ADDR = 0x91F00000
CMD_START, CMD_STOP = 1, 2
ST_NAMES = {0: "IDLE", 1: "REC", 2: "FAIL"}
SRC = {"mic": 0, "ramp": 1, "sine": 2}
FS = 15625
CTR_BLOCK = 1 << 20                 # khoi ctr dat truoc (71,6 phut am thanh)
CTR_FIRST = 0x01000000              # ctr dau tien cho ban ghi (lon hon moi ctr da thu)
# So dem ctr DUY NHAT cho moi lan chay, ke ca khi --dir khac (thu RAMP/SINE vao thu muc rieng)
CTR_STATE = "/var/lib/pbl5/ctr_reserved"      # chi dung cho khoa thu key_id 0
RC_MEANING = {-20: "tham so sai (key_id > 1? firmware cu chi nhan key_id 0)", -21: "ctr cu", -22: "dang ghi",
              -23: "FreeRTOS tu kiem FAIL", -24: "khoa sNVM chua san sang - xem dong [KEY] tren COM36",
              -2: "FPGA tu choi ctr", -30: "doc sNVM loi", -31: "trang 200 khong co khoa (chua nap job co khoa?)",
              -32: "trang khoa sai CRC", -33: "key_id trong sNVM khac 1", -34: "trang ctr 201 hong",
              -35: "ghi sNVM loi", -36: "ghi sNVM doc lai khong khop", -37: "het khong gian ctr (doi khoa)",
              -38: "sNVM chua san sang"}

# Dot ghi am gioi han so ngay (--max-days): luu thoi diem bat dau, song sot qua reboot
CAMPAIGN_STATE = "/var/lib/pbl5/campaign.json"
CLOCK_OK = 1767225600              # 2026-01-01 UTC: dong ho truoc moc nay = chua dong bo NTP
M32 = 0xFFFFFFFF

_stop = False


def log(msg):
    print(time.strftime("%H:%M:%S ") + msg, flush=True)


def on_signal(signum, frame):
    global _stop
    _stop = True


class Ctrl:
    """Vung lenh: Linux ghi 0x00..0x3F, FreeRTOS ghi 0x40..0x7F."""

    def __init__(self, fd):
        page = CTRL_ADDR & ~(mmap.PAGESIZE - 1)
        self.base = CTRL_ADDR - page
        self.m = mmap.mmap(fd, mmap.PAGESIZE, mmap.MAP_SHARED,
                           mmap.PROT_READ | mmap.PROT_WRITE, offset=page)

    def r(self, off):
        return struct.unpack_from("<I", self.m, self.base + off)[0]

    def w(self, off, v):
        struct.pack_into("<I", self.m, self.base + off, v & M32)

    def ack(self):
        return dict(ack_seq=self.r(0x40), rc=struct.unpack("<i", struct.pack("<I", self.r(0x44)))[0],
                    state=self.r(0x48), last_ctr=self.r(0x4C), boot_id=self.r(0x50))

    def command(self, cmd, src=0, shift=0, ctr=0, key_id=0, timeout=3.0):
        a = self.ack()
        seq = (a["ack_seq"] + 1) & M32
        self.w(0x08, cmd)
        self.w(0x0C, src)
        self.w(0x10, shift)
        self.w(0x14, ctr)
        self.w(0x18, key_id)
        self.w(0x00, CTRL_MAGIC)
        self.w(0x04, seq)                         # ghi seq SAU CUNG = phat lenh (FreeRTOS doc moi 10 ms)
        t0 = time.time()
        while time.time() - t0 < timeout:
            a = self.ack()
            if a["ack_seq"] == seq:
                return a
            time.sleep(0.01)
        raise RuntimeError("FreeRTOS khong tra loi lenh (U54_1 co dang chay payload buoc 4?)")


class CtrStore:
    """Dat truoc khoi ctr: luon ghi gia tri moi xuong dia (fsync) TRUOC khi dung."""

    def __init__(self, path):
        self.path = path
        self.reserved_end = CTR_FIRST
        if os.path.exists(path):
            self.reserved_end = int(open(path).read().strip(), 16)

    def _save(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w") as f:
            f.write(f"{self.reserved_end:08x}\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.path)
        try:                                      # fsync thu muc (Linux); Windows khong ho tro
            dfd = os.open(os.path.dirname(self.path) or ".", os.O_RDONLY)
            os.fsync(dfd)
            os.close(dfd)
        except OSError:
            pass

    def reserve_new(self, min_ctr):
        start = max(self.reserved_end, min_ctr)
        if start + CTR_BLOCK > M32:
            raise RuntimeError("Het khong gian ctr cho khoa nay - phai doi K_master / key_id")
        self.reserved_end = start + CTR_BLOCK
        self._save()
        return start

    def extend_if_needed(self, cur_ctr):
        if cur_ctr + 4096 >= self.reserved_end:
            self.reserved_end += CTR_BLOCK
            self._save()
            log(f"Dat truoc them khoi ctr, ket thuc moi 0x{self.reserved_end:08x}")


class ChauWriter:
    """Ghi file .chau, cat file moi khi du 'seconds' giay am thanh."""

    def __init__(self, spool, ready, seconds, meta):
        self.spool, self.ready, self.limit, self.meta = spool, ready, seconds * FS, meta
        self.f = None
        self.samples = 0

    def write(self, blk):
        if self.f is None:
            first_ctr = struct.unpack_from(">I", blk, 2)[0]
            now = time.time()
            self.name = time.strftime("rec_%Y%m%d_%H%M%S_", time.localtime(now)) + f"{first_ctr:08x}.chau"
            self.part = os.path.join(self.spool, self.name + ".part")
            self.f = open(self.part, "wb")
            m = self.meta
            self.f.write(chau_header(m["source"], m["shift"], m["fs_milli_hz"], int(now), m["key_id"], first_ctr))
            self.samples = 0
        self.f.write(blk)
        self.samples += blk[7]
        if self.samples >= self.limit:
            self.close()
            return True
        return False

    def close(self):
        if self.f is None:
            return None
        self.f.flush()
        os.fsync(self.f.fileno())
        self.f.close()
        self.f = None
        dst = os.path.join(self.ready, self.name)
        os.replace(self.part, dst)
        log(f"Xong file {self.name} ({os.path.getsize(dst)} B, {self.samples / FS:.1f} s)")
        return dst


class LiveTap:
    """Phat song song luong .chau sang laptop (live_player.py) de nghe realtime.
    Khong bao gio lam hong viec ghi file: laptop tat / cham -> bo ket noi, 5 s sau thu lai."""

    def __init__(self, spec, meta):
        host, _, port = spec.partition(":")
        self.addr = (host, int(port or 5005))
        self.meta = meta
        self.sock = None
        self.next_try = 0.0
        self.sent = 0

    def close(self):
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
        self.sock = None
        self.next_try = time.time() + 5

    def send(self, blocks):
        if not blocks:
            return
        if self.sock is None:
            if time.time() < self.next_try:
                return
            try:
                s = socket.create_connection(self.addr, timeout=1)
                s.settimeout(0.5)
                s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                m = self.meta
                first_ctr = struct.unpack_from(">I", blocks[0], 2)[0]
                s.sendall(chau_header(m["source"], m["shift"], m["fs_milli_hz"], int(time.time()),
                                      m["key_id"], first_ctr))
                self.sock = s
                log(f"LIVE: da ket noi laptop {self.addr[0]}:{self.addr[1]}")
            except OSError:
                self.close()
                return
        try:
            data = b"".join(blocks)
            self.sock.sendall(data)
            self.sent += len(data)
        except OSError as e:
            log(f"LIVE: mat ket noi laptop ({e}); van ghi file binh thuong")
            self.close()


def wait_clock(limit_s=180):
    """Cho dong ho dong bo NTP (can de tinh so ngay cua dot ghi qua cac lan reboot)."""
    t0 = time.time()
    while time.time() < CLOCK_OK and time.time() - t0 < limit_s and not _stop:
        time.sleep(2)
    if time.time() < CLOCK_OK:
        log("CANH BAO: dong ho chua dong bo (nam < 2026) - tinh thoi han dot ghi co the sai")


def campaign_remaining(max_days):
    """Tra so giay con lai cua dot ghi; tao dot moi neu chua co file trang thai."""
    try:
        c = json.load(open(CAMPAIGN_STATE))
    except (OSError, ValueError):
        c = {"start": time.time(), "max_days": max_days}
        with open(CAMPAIGN_STATE + ".tmp", "w") as f:
            json.dump(c, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(CAMPAIGN_STATE + ".tmp", CAMPAIGN_STATE)
        log(f"Bat dau dot ghi moi: {max_days:g} ngay, tu {time.strftime('%Y-%m-%d %H:%M:%S', time.gmtime(c['start']))} UTC")
    end = c["start"] + max_days * 86400
    left = end - time.time()
    log(f"Dot ghi: bat dau {time.strftime('%Y-%m-%d %H:%M', time.gmtime(c['start']))} UTC, "
        f"ket thuc {time.strftime('%Y-%m-%d %H:%M', time.gmtime(end))} UTC, con {max(left, 0) / 3600:.1f} gio")
    return left


def trim_spool(ready, max_mb):
    files = sorted((os.path.join(ready, n) for n in os.listdir(ready) if n.endswith(".chau")),
                   key=os.path.getmtime)
    total = sum(os.path.getsize(p) for p in files)
    while files and total > max_mb * 1024 * 1024:
        p = files.pop(0)
        total -= os.path.getsize(p)
        os.remove(p)
        log(f"CANH BAO: spool day (> {max_mb} MB), xoa file cu {os.path.basename(p)}")


def main():
    ap = argparse.ArgumentParser(description="Ghi am ma hoa INMP441 -> file .chau 60 s")
    ap.add_argument("--src", choices=SRC, default="mic")
    ap.add_argument("--shift", type=int, default=0, help="0..8, khuech dai 2^SHIFT (xem CLIP_CNT)")
    ap.add_argument("--seconds", type=int, default=60, help="do dai moi file (giay)")
    ap.add_argument("--duration", type=float, default=0, help="tu dung sau N giay (0 = chay mai)")
    ap.add_argument("--dir", default="/var/lib/pbl5")
    ap.add_argument("--max-spool-mb", type=int, default=2000)
    ap.add_argument("--max-days", type=float, default=0,
                    help="gioi han dot ghi (ngay, tinh ca qua reboot); 0 = khong gioi han. "
                         "Bat dau dot moi: xoa /var/lib/pbl5/campaign.json")
    ap.add_argument("--key-id", type=int, choices=(0, 1), default=0,
                    help="0 = khoa thu 00..1F (Linux giu ctr); 1 = khoa that trong sNVM (FreeRTOS giu ctr)")
    ap.add_argument("--live-to", help="IP[:cong] laptop chay live_player.py de nghe realtime (vd 192.168.137.1:5005)")
    a = ap.parse_args()

    if a.max_days > 0:
        os.makedirs(os.path.dirname(CAMPAIGN_STATE), exist_ok=True)
        wait_clock()
        left = campaign_remaining(a.max_days)
        if left <= 0:
            log("Dot ghi da du thoi han -> KHONG ghi. Muon ghi dot moi: rm /var/lib/pbl5/campaign.json "
                "&& systemctl restart pbl5-recorder")
            return
        a.duration = min(a.duration, left) if a.duration else left

    spool, ready = os.path.join(a.dir, "spool"), os.path.join(a.dir, "ready")
    os.makedirs(spool, exist_ok=True)
    os.makedirs(ready, exist_ok=True)
    for n in os.listdir(spool):                      # file dang do tu lan truoc (mat dien)
        if n.endswith(".part"):
            os.replace(os.path.join(spool, n), os.path.join(ready, n[:-5]))
            log(f"Cuu file do dang lan truoc: {n[:-5]}")

    signal.signal(signal.SIGINT, on_signal)
    signal.signal(signal.SIGTERM, on_signal)

    fd = os.open("/dev/mem", os.O_RDWR | os.O_SYNC)
    ctrl = Ctrl(fd)
    st = ctrl.ack()
    log(f"FreeRTOS: trang thai {ST_NAMES.get(st['state'], st['state'])}, ctr cuoi 0x{st['last_ctr']:08x}")
    if st["state"] == 2:
        sys.exit("FreeRTOS tu kiem FAIL (xem COM36). Khong ghi am.")
    if st["state"] == 1:
        log("FreeRTOS dang ghi tu lan truoc -> gui STOP")
        st = ctrl.command(CMD_STOP)

    store = None
    if a.key_id == 0:
        os.makedirs(os.path.dirname(CTR_STATE), exist_ok=True)
        store = CtrStore(CTR_STATE)
        ctr = store.reserve_new((st["last_ctr"] + 1) & M32)
        log(f"Khoa THU (key_id 0). Dat truoc ctr 0x{ctr:08x} .. 0x{store.reserved_end - 1:08x} (da fsync)")
    else:
        ctr = 0                                      # FreeRTOS tu chon ctr trong khoi da dat truoc o sNVM
        log("Khoa THAT trong sNVM (key_id 1): ctr do FreeRTOS chon va luu o sNVM trang 201")

    src = SRC[a.src]
    st = ctrl.command(CMD_START, src=src, shift=a.shift, ctr=ctr, key_id=a.key_id)
    if st["rc"] != 0:
        sys.exit(f"FreeRTOS tu choi START, rc={st['rc']}: {RC_MEANING.get(st['rc'], 'xem COM36')}")
    log(f"Dang ghi: nguon {a.src.upper()} SHIFT {a.shift}, file {a.seconds} s -> {ready}")

    ring = mmap.mmap(fd, MAP_SIZE, mmap.MAP_SHARED, mmap.PROT_READ, offset=RING_ADDR)
    rr = RingReader(ring, oldest=True)               # vong vua khoi tao lai -> lay tu block 0
    hdr = rr.hdr()
    meta = dict(source=hdr["source"], shift=hdr["shift"], fs_milli_hz=hdr["fs_milli_hz"], key_id=hdr["key_id"])
    wr = ChauWriter(spool, ready, a.seconds, meta)
    live = LiveTap(a.live_to, meta) if a.live_to else None
    if live:
        log(f"LIVE: se phat song song toi {live.addr[0]}:{live.addr[1]} khi laptop mo live_player.py")

    t0 = t_rep = last_data = time.time()
    last = dict(rr.st)
    last_ctr = ctr
    try:
        while not _stop:
            blocks = rr.poll()
            closed = False
            for blk in blocks:
                closed |= wr.write(blk)
            if live:
                live.send(blocks)
            if closed:
                trim_spool(ready, a.max_spool_mb)
            now = time.time()
            if blocks:
                last_data = now
                last_ctr = struct.unpack_from(">I", blocks[-1], 2)[0]
                if store:
                    store.extend_if_needed(last_ctr)
            elif now - last_data > 3:
                log("CANH BAO: 3 s khong co block moi tu FreeRTOS")
                last_data = now
            if now - t_rep >= 10:
                s = rr.st
                log(f"{s['samples'] - last['samples']} mau/10 s, block={s['blocks']} ctr=0x{last_ctr:08x} "
                    f"lapped={s['lapped']} torn={s['torn']} crc_bad={s['bad']} jump={s['jumps']} gap={s['gaps']}")
                last, t_rep = dict(s), now
            if a.duration and now - t0 >= a.duration:
                break
            time.sleep(0.05)
    finally:
        try:
            st = ctrl.command(CMD_STOP)
            log(f"STOP: ctr cuoi FreeRTOS da dung 0x{st['last_ctr']:08x}")
            time.sleep(0.1)
            for blk in rr.poll():                    # block cuoi sau khi FPGA ma not
                wr.write(blk)
        except Exception as e:                       # van dong file du FreeRTOS loi
            log(f"Loi khi STOP: {e}")
        wr.close()
        if live:
            live.close()
        trim_spool(ready, a.max_spool_mb)
        log(f"Ket thuc. {rr.st}")


if __name__ == "__main__":
    main()
