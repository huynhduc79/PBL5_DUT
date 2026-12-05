#!/usr/bin/env python3
"""live_player.py - (chay tren LAPTOP) nhan luong .chau tu board, giai ma va phat ra loa ngay.

    pip install sounddevice                       # 1 lan
    python D:\\PBL5\\CKi\\linux\\live_player.py     # chay TRUOC, roi chay pbl5_live.py tren board

Tuy chon:
    --save D:\\PBL5\\CKi\\captures\\live.wav        luu ban giai ma ra WAV
    --no-audio                                      khong phat loa (chi do muc + luu file)
    --port 5005

Moi 0,5 s in muc tin hieu: dinh, RMS (dBFS), % mau = 0 -> biet ngay micro co tin hieu khong.
Giai ma bang golden model (refmodel) cua repo PBL5_DUT voi khoa thu 00..1F (key_id 0).
"""
import argparse
import math
import os
import socket
import struct
import sys
import threading
import time
import wave
from dataclasses import replace

import numpy as np

REPO = os.environ.get("PBL5_DUT", r"D:\PBL5\CKi\PBL5_DUT-fpga-rtl-v1")
sys.path.insert(0, REPO)
from refmodel.cipher import CipherCore        # noqa: E402
from refmodel.framing import crc16_ccitt      # noqa: E402
from refmodel.params import DEFAULT_PARAMS    # noqa: E402

P16 = replace(DEFAULT_PARAMS, N=16)
DEV_KEY = bytes(range(32))
OUT_RATE = 48000


class LiveDecoder:
    """Giai ma luong .chau tang dan (cung logic voi tools/decode_chau.py)."""

    def __init__(self, key):
        self.key = key
        self.core = None
        self.expect = None
        self.buf = bytearray()
        self.blocks = self.bad = self.lost = self.gaps = 0

    def feed(self, data):
        self.buf += data
        b, pos, out = self.buf, 0, []
        while len(b) - pos >= 12:
            sync, ctr, idx0, cnt, flags, _, drop = struct.unpack_from(">HIBBBBH", b, pos)
            if sync != 0xA55A or not 1 <= cnt <= 64:
                pos += 1
                self.bad += 1
                continue
            end = pos + 12 + 2 * cnt
            if end + 2 > len(b):
                break                                   # cho them du lieu
            if crc16_ccitt(bytes(b[pos + 2:end])) != struct.unpack_from(">H", b, end)[0]:
                pos += 1
                self.bad += 1
                continue
            if self.expect != (ctr, idx0):              # mat block sau ma hoa / bat dau
                lost = 0
                if self.expect is not None:
                    lost = (ctr - self.expect[0]) * P16.RESEED_INTERVAL + (idx0 - self.expect[1])
                if self.core is None or not (0 < lost <= 64 * 4096):
                    self.core = CipherCore(self.key, P16, ctr0=ctr)
                    self.core.advance(idx0)
                else:
                    self.core.advance(lost)
                    out.extend([0] * lost)
                    self.lost += lost
            if flags & 1:                               # GAP: bo truoc ma hoa, khong advance
                out.extend([0] * drop)
                self.gaps += 1
            for c in struct.unpack_from(f">{cnt}H", b, pos + 12):
                p = self.core.decrypt(c)
                out.append(p - 0x10000 if p & 0x8000 else p)
            self.expect = self.core.position
            self.blocks += 1
            pos = end + 2
        del b[:pos]
        return out


class Player:
    """Bo dem phat: nhan mau 15 625 Hz, doi tan so sang 48 kHz (noi suy tuyen tinh)."""

    def __init__(self, fs_in, prebuffer_s=0.3, max_s=1.0):
        self.ratio = fs_in / OUT_RATE
        self.pre = int(fs_in * prebuffer_s)
        self.max = int(fs_in * max_s)
        self.buf = np.zeros(0, np.float32)
        self.phase = 0.0
        self.playing = False
        self.underruns = 0
        self.lock = threading.Lock()

    def push(self, samples):
        x = np.asarray(samples, np.float32) / 32768.0
        with self.lock:
            self.buf = np.concatenate((self.buf, x))
            if len(self.buf) > self.max:                # tre qua 1 s -> bo bot (dong ho board/PC lech)
                self.buf = self.buf[len(self.buf) - self.pre:]
                self.phase = 0.0

    def callback(self, outdata, frames, t, status):
        with self.lock:
            need = int(self.phase + frames * self.ratio) + 2
            if not self.playing and len(self.buf) >= self.pre:
                self.playing = True
            if not self.playing or len(self.buf) < need:
                if self.playing:
                    self.underruns += 1
                    self.playing = False                # cho day lai
                outdata.fill(0)
                return
            pos = self.phase + np.arange(frames) * self.ratio
            seg = self.buf[:need]
            outdata[:, 0] = np.interp(pos, np.arange(len(seg)), seg)
            end = self.phase + frames * self.ratio
            drop = int(end)
            self.buf = self.buf[drop:]
            self.phase = end - drop


def level_line(s):
    if not s:
        return "khong co mau"
    a = np.asarray(s, np.float64)
    peak = int(np.max(np.abs(a)))
    rms = float(np.sqrt(np.mean((a - a.mean()) ** 2)))
    db = 20 * math.log10(rms / 32768) if rms > 0 else -999
    zeros = 100.0 * float(np.mean(a == 0))
    bar = "#" * max(0, min(40, int((db + 90) / 2))) if db > -999 else ""
    return f"dinh={peak:6d} RMS={rms:8.1f} ({db:6.1f} dBFS) mau=0:{zeros:5.1f}% |{bar}"


def serve(a, stream_player):
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("0.0.0.0", a.port))
    srv.listen(1)
    print(f"Dang cho board ket noi o cong {a.port} (board: python3 pbl5_live.py --to <IP laptop>)")
    while True:
        conn, addr = srv.accept()
        print(f"\nBoard {addr[0]} da ket noi")
        hdr = b""
        while len(hdr) < 32:
            chunk = conn.recv(32 - len(hdr))
            if not chunk:
                break
            hdr += chunk
        if len(hdr) < 32 or hdr[:4] != b"CHAU":
            print("Header sai, bo ket noi")
            conn.close()
            continue
        shift, src = hdr[10], hdr[11]
        fs = struct.unpack(">I", hdr[12:16])[0] / 1000
        first_ctr = struct.unpack(">I", hdr[28:32])[0]
        key_id = struct.unpack(">I", hdr[24:28])[0]
        print(f"Nguon={['MIC', 'RAMP', 'SINE'][src] if src < 3 else src} SHIFT={shift} fs={fs:g} Hz "
              f"ctr=0x{first_ctr:08x} key_id={key_id}")
        if key_id != 0 and a.key_bytes == DEV_KEY:
            print(f"CANH BAO: luong ma bang khoa that key_id={key_id} ma dang giai bang khoa thu -> chi nghe "
                  "thay NHIEU. Chay lai voi --key D:/PBL5/CKi/key_svm/key.hex")

        dec = LiveDecoder(a.key_bytes)
        wav = None
        if a.save:
            wav = wave.open(a.save, "wb")
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(int(round(fs)))
        player = Player(fs) if stream_player else None
        if player:
            stream_player.player = player
        meter, t_meter, total, t0 = [], time.time(), 0, time.time()
        try:
            while True:
                data = conn.recv(65536)
                if not data:
                    break
                s = dec.feed(data)
                total += len(s)
                if player:
                    player.push(s)
                if wav:
                    wav.writeframes(np.asarray(s, np.int16).tobytes())
                meter.extend(s)
                if time.time() - t_meter >= 0.5:
                    print(f"t={time.time() - t0:6.1f}s {level_line(meter)}", flush=True)
                    meter, t_meter = [], time.time()
        except (ConnectionResetError, OSError) as e:
            print(f"Mat ket noi: {e}")
        conn.close()
        if wav:
            wav.close()
            print(f"Da luu {a.save}")
        print(f"Board ngat ket noi. {total} mau ({total / fs:.1f} s), block={dec.blocks}, "
              f"byte hong={dec.bad}, mau mat={dec.lost}, gap={dec.gaps}, "
              f"hut bo dem loa={player.underruns if player else '-'}")
        if a.once:
            return
        print("Cho lan ket noi tiep theo (Ctrl+C de thoat)...")


class StreamHolder:
    """Giu 1 luong loa mo suot, doi Player moi khi board ket noi lai."""

    def __init__(self):
        self.player = None

    def callback(self, outdata, frames, t, status):
        if self.player is None:
            outdata.fill(0)
        else:
            self.player.callback(outdata, frames, t, status)


def main():
    ap = argparse.ArgumentParser(description="Nghe truc tiep luong ma hoa tu board PBL5")
    ap.add_argument("--port", type=int, default=5005)
    ap.add_argument("--save", help="luu ban giai ma ra file WAV")
    ap.add_argument("--no-audio", action="store_true", help="khong phat loa")
    ap.add_argument("--once", action="store_true", help="thoat sau 1 lan board ngat ket noi")
    ap.add_argument("--device", help="thiet bi phat: so thu tu hoac mot phan ten (vd 'Headphones'). "
                                     "Mac dinh: 'Microsoft Sound Mapper' = theo thiet bi mac dinh cua Windows")
    ap.add_argument("--list-devices", action="store_true", help="liet ke thiet bi am thanh roi thoat")
    ap.add_argument("--key", help="file hex 64 ky tu (K_master). Mac dinh: khoa thu 00..1F (key_id 0)")
    a = ap.parse_args()
    a.key_bytes = DEV_KEY
    if a.key:
        raw = open(a.key, "rb").read()
        bom16 = raw[:2] in (bytes([0xFF, 0xFE]), bytes([0xFE, 0xFF]))   # PowerShell '>' ghi UTF-16
        txt = raw.decode("utf-16") if bom16 else raw.decode("utf-8-sig")
        a.key_bytes = bytes.fromhex("".join(txt.split()))
        if len(a.key_bytes) != 32:
            raise SystemExit(f"{a.key}: can 32 byte (64 ky tu hex)")
        print(f"Khoa: {a.key} (khong phai khoa thu)")

    if a.list_devices:
        import sounddevice as sd
        print(sd.query_devices())
        print("Dung: --device <so> hoac --device \"Headphones\". Cam tai nghe SAU khi mo chuong trinh thi phai chay lai.")
        return

    holder, stream = None, None
    if not a.no_audio:
        try:
            import sounddevice as sd
            dev = None
            if a.device:
                dev = int(a.device) if a.device.isdigit() else a.device
            else:
                # Sound Mapper (MME) mo dung thiet bi mac dinh cua Windows TAI LUC MO stream,
                # thay vi gan cung vao "Speakers" nhu mac dinh cua PortAudio
                for i, d in enumerate(sd.query_devices()):
                    if d["max_output_channels"] > 0 and "Sound Mapper - Output" in d["name"]:
                        dev = i
                        break
            holder = StreamHolder()
            stream = sd.OutputStream(samplerate=OUT_RATE, channels=1, dtype="float32", device=dev,
                                     blocksize=1024, callback=holder.callback)
            stream.start()
            print(f"Loa: {sd.query_devices(dev if dev is not None else sd.default.device[1])['name']} @ {OUT_RATE} Hz"
                  "  (doi tai nghe/loa: chon trong Windows roi CHAY LAI chuong trinh)")
        except ImportError:
            print("CHUA CAI sounddevice -> khong phat loa (chay: pip install sounddevice). Van do muc va luu file.")
            holder = None
        except Exception as e:
            print(f"Khong mo duoc loa ({e}) -> chi do muc va luu file.")
            holder = None
    try:
        serve(a, holder)
    except KeyboardInterrupt:
        pass
    finally:
        if stream is not None:
            stream.stop()
            stream.close()


if __name__ == "__main__":
    main()
