#!/usr/bin/env python3
"""compare_chau.py - (chay tren LAPTOP) so sanh am thanh DA MA HOA va SAU GIAI MA tu file .chau.

    python D:\\PBL5\\CKi\\linux\\compare_chau.py D:\\PBL5\\CKi\\captures\\run_xxx        # ca thu muc
    python D:\\PBL5\\CKi\\linux\\compare_chau.py a.chau b.chau --open                   # vai file, mo bao cao

Voi moi file rec_X.chau tao trong cung thu muc:
    rec_X_cipher.wav    ban ma (dung nguyen chuoi C[] 16 bit nhu dang truyen qua Ethernet/len Drive)
                        - giam 20 dB de nghe an toan (ban ma la nhieu trang toan thang)
    rec_X_plain.wav     ban ro sau giai ma bang khoa (khoa thu 00..1F neu khong dua --key)
    rec_X_compare.png   dang song, pho trung binh, pho thoi gian (spectrogram), histogram
va bao_cao.html (mo bang trinh duyet: xem hinh + nghe ca hai ban, bang chi so).

Chi so:
    RMS (dBFS), do phang pho (1 = nhieu trang), entropy byte (8,0 = ngau nhien hoan toan),
    tu tuong quan tre 1 mau, he so tuong quan giua ban ro va ban ma (ly tuong ~ 0).
Can: numpy, matplotlib. Giai ma dung golden model refmodel trong repo PBL5_DUT.
"""
import argparse
import glob
import html
import math
import os
import struct
import sys
import time
import wave

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt          # noqa: E402

REPO = os.environ.get("PBL5_DUT", r"D:\PBL5\CKi\PBL5_DUT-fpga-rtl-v1")
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, "tools"))
from decode_chau import decode_chau      # noqa: E402
from refmodel.framing import crc16_ccitt  # noqa: E402

DEV_KEY = bytes(range(32))
SRC_NAME = {0: "MIC", 1: "RAMP", 2: "SINE"}
NFFT = 1024


def read_cipher(data):
    """Lay chuoi ban ma C[] dung thu tu, chi tu cac block hop le (sync + CRC)."""
    pos, out = 32, []
    while pos + 12 <= len(data):
        sync, _ctr, _idx0, cnt, _flags, _, _drop = struct.unpack(">HIBBBBH", data[pos:pos + 12])
        end = pos + 12 + 2 * cnt
        if sync != 0xA55A or cnt == 0 or cnt > 64 or end + 2 > len(data) \
           or crc16_ccitt(data[pos + 2:end]) != struct.unpack(">H", data[end:end + 2])[0]:
            pos += 1
            continue
        out.extend(struct.unpack(f">{cnt}h", data[pos + 12:end]))   # doc nhu so co dau 16 bit
        pos = end + 2
    return np.array(out, dtype=np.int16)


def write_wav(path, x, fs, gain=1.0):
    y = np.clip(np.round(x.astype(np.float64) * gain), -32768, 32767).astype("<i2")
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(int(round(fs)))
        w.writeframes(y.tobytes())


def psd_db(x, fs):
    """Pho cong suat trung binh (Welch don gian, cua so Hann, chong 50 %), dBFS."""
    x = x.astype(np.float64) / 32768.0
    if len(x) < NFFT:
        x = np.pad(x, (0, NFFT - len(x)))
    win = np.hanning(NFFT)
    step = NFFT // 2
    segs = [x[i:i + NFFT] for i in range(0, len(x) - NFFT + 1, step)]
    p = np.mean([np.abs(np.fft.rfft((s - s.mean()) * win)) ** 2 for s in segs], axis=0)
    p /= (win ** 2).sum()
    f = np.fft.rfftfreq(NFFT, 1 / fs)
    return f, p, 10 * np.log10(p + 1e-20)


def metrics(x, fs):
    xf = x.astype(np.float64)
    rms = xf.std()
    _, p, _ = psd_db(x, fs)
    p = p[1:] + 1e-20
    flat = float(np.exp(np.mean(np.log(p))) / np.mean(p))
    b = x.astype("<i2").tobytes()
    cnt = np.bincount(np.frombuffer(b, dtype=np.uint8), minlength=256).astype(np.float64)
    pr = cnt / cnt.sum()
    ent = float(-(pr[pr > 0] * np.log2(pr[pr > 0])).sum())
    xc = xf - xf.mean()
    ac1 = float((xc[:-1] * xc[1:]).sum() / ((xc * xc).sum() + 1e-20))
    return dict(rms=rms, rms_db=20 * math.log10(rms / 32768) if rms > 0 else -999.0,
                peak=int(np.abs(xf).max()) if len(xf) else 0, flat=flat, ent=ent, ac1=ac1,
                zeros=float((x == 0).mean() * 100))


def plot(path_png, title, plain, cipher, fs):
    tp = np.arange(len(plain)) / fs
    tc = np.arange(len(cipher)) / fs
    fig, ax = plt.subplots(4, 2, figsize=(14, 15))
    fig.suptitle(title, fontsize=13)

    ax[0, 0].plot(tp, plain, lw=0.4, color="#1f77b4")
    ax[0, 0].set_title("Ban ro (sau giai ma) - dang song")
    ax[0, 1].plot(tc, cipher, lw=0.4, color="#d62728")
    ax[0, 1].set_title("Ban ma (truyen qua Ethernet / len Drive) - dang song")
    for a in ax[0]:
        a.set_xlabel("thoi gian (s)")
        a.set_ylim(-33000, 33000)

    f, _, dp = psd_db(plain, fs)
    _, _, dc = psd_db(cipher, fs)
    ax[1, 0].plot(f, dp, color="#1f77b4", label="ban ro")
    ax[1, 0].plot(f, dc, color="#d62728", label="ban ma", alpha=0.8)
    ax[1, 0].set_title("Pho cong suat trung binh (dBFS/bin)")
    ax[1, 0].set_xlabel("tan so (Hz)")
    ax[1, 0].legend()
    ax[1, 0].grid(alpha=0.3)
    n = min(len(plain), len(cipher), int(0.03 * fs))
    ax[1, 1].plot(np.arange(n) / fs * 1000, plain[:n], color="#1f77b4", label="ban ro")
    ax[1, 1].plot(np.arange(n) / fs * 1000, cipher[:n], color="#d62728", label="ban ma", alpha=0.7)
    ax[1, 1].set_title("Phong to 30 ms dau")
    ax[1, 1].set_xlabel("ms")
    ax[1, 1].legend()

    for a, x, name in ((ax[2, 0], plain, "ban ro"), (ax[2, 1], cipher, "ban ma")):
        if len(x) >= NFFT:
            a.specgram(x.astype(np.float64) / 32768.0, NFFT=NFFT, Fs=fs, noverlap=NFFT // 2,
                       cmap="magma", vmin=-140, vmax=-20)
        a.set_title(f"Pho thoi gian (spectrogram) - {name}")
        a.set_xlabel("thoi gian (s)")
        a.set_ylabel("Hz")

    ax[3, 0].hist(plain, bins=256, color="#1f77b4", range=(-32768, 32767))
    ax[3, 0].set_title("Histogram bien do - ban ro")
    ax[3, 0].set_yscale("log")
    ax[3, 1].hist(cipher, bins=256, color="#d62728", range=(-32768, 32767))
    ax[3, 1].set_title("Histogram bien do - ban ma (deu = tot)")
    fig.tight_layout(rect=(0, 0, 1, 0.97))
    fig.savefig(path_png, dpi=90)
    plt.close(fig)


def process(path, key):
    data = open(path, "rb").read()
    if data[:4] != b"CHAU":
        print(f"  bo qua {path}: khong phai .chau")
        return None
    src, shift = data[11], data[10]
    first_ctr = struct.unpack(">I", data[28:32])[0]
    t0 = time.time()
    fs, s = decode_chau(data, key)
    plain = np.array(s, dtype=np.int16)
    cipher = read_cipher(data)
    base = os.path.splitext(path)[0]
    write_wav(base + "_plain.wav", plain, fs)
    write_wav(base + "_cipher.wav", cipher, fs, gain=0.1)        # -20 dB cho de nghe
    n = min(len(plain), len(cipher))
    corr = float(np.corrcoef(plain[:n].astype(float), cipher[:n].astype(float))[0, 1]) \
        if n > 1 and plain[:n].std() > 0 else float("nan")
    mp, mc = metrics(plain, fs), metrics(cipher, fs)
    title = (f"{os.path.basename(path)}  nguon={SRC_NAME.get(src, src)} SHIFT={shift} "
             f"ctr dau=0x{first_ctr:08x}  {len(plain) / fs:.2f} s")
    plot(base + "_compare.png", title, plain, cipher, fs)
    print(f"  {os.path.basename(path)}: {len(plain)} mau, giai ma {time.time() - t0:.0f} s | "
          f"ro RMS {mp['rms_db']:.1f} dBFS, phang {mp['flat']:.3f}, entropy {mp['ent']:.3f} | "
          f"ma RMS {mc['rms_db']:.1f} dBFS, phang {mc['flat']:.3f}, entropy {mc['ent']:.3f} | tuong quan {corr:+.4f}")
    return dict(name=os.path.basename(base), src=SRC_NAME.get(src, src), shift=shift, dur=len(plain) / fs,
                plain=mp, cipher=mc, corr=corr, fs=fs, p=plain, c=cipher)


def summary_plot(path_png, rows):
    fig, ax = plt.subplots(1, 1, figsize=(12, 5))
    for i, r in enumerate(rows):
        f, _, dp = psd_db(r["p"], r["fs"])
        _, _, dc = psd_db(r["c"], r["fs"])
        ax.plot(f, dp, color="#1f77b4", alpha=0.6, label="ban ro" if i == 0 else None)
        ax.plot(f, dc, color="#d62728", alpha=0.6, label="ban ma" if i == 0 else None)
    ax.set_title(f"Pho trung binh cua {len(rows)} ban ghi: ban ro (xanh) va ban ma (do)")
    ax.set_xlabel("tan so (Hz)")
    ax.set_ylabel("dBFS/bin")
    ax.grid(alpha=0.3)
    ax.legend()
    fig.tight_layout()
    fig.savefig(path_png, dpi=90)
    plt.close(fig)


def report(folder, rows):
    summary_plot(os.path.join(folder, "tong_hop_pho.png"), rows)
    tr = []
    for r in rows:
        p, c = r["plain"], r["cipher"]
        tr.append(f"""<tr><td>{html.escape(r['name'])}<br><small>{r['src']} · SHIFT {r['shift']} · {r['dur']:.2f} s</small></td>
<td>{p['rms_db']:.1f}</td><td>{c['rms_db']:.1f}</td><td>{p['flat']:.3f}</td><td>{c['flat']:.3f}</td>
<td>{p['ent']:.3f}</td><td>{c['ent']:.3f}</td><td>{p['ac1']:+.3f}</td><td>{c['ac1']:+.3f}</td><td>{r['corr']:+.4f}</td></tr>""")
    cards = []
    for r in rows:
        n = html.escape(r["name"])
        cards.append(f"""<section><h2>{n}</h2>
<div class="pl"><div><b>Ban ro (sau giai ma)</b><br><audio controls preload="none" src="{n}_plain.wav"></audio></div>
<div><b>Ban ma (-20 dB)</b><br><audio controls preload="none" src="{n}_cipher.wav"></audio></div></div>
<img src="{n}_compare.png" alt="so sanh {n}"></section>""")
    doc = f"""<!doctype html><html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>So sanh ban ro va ban ma</title><style>
body{{font-family:system-ui,Segoe UI,sans-serif;margin:16px;max-width:1200px;background:#fff;color:#222}}
table{{border-collapse:collapse;width:100%;font-size:14px}}td,th{{border:1px solid #ccc;padding:4px 6px;text-align:right}}
td:first-child,th:first-child{{text-align:left}}img{{max-width:100%;border:1px solid #ddd}}
section{{margin:28px 0}}.pl{{display:flex;gap:24px;flex-wrap:wrap;margin:8px 0}}.note{{background:#f6f6f6;padding:8px 12px}}
</style></head><body>
<h1>So sanh am thanh: ban ro va ban ma</h1>
<p class="note">Ban ma = chuoi C[] 16 bit dung nhu tren duong Ethernet va trong file .chau dua len Drive.
Ban ro = giai ma bang khoa (khoa thu 00..1F). Ban ma da giam 20 dB de nghe an toan; hinh va chi so dung gia tri goc.<br>
Ly tuong: pho ban ma <b>phang</b> (do phang ~ 1), entropy byte ~ <b>8,000</b>, tu tuong quan ~ 0, tuong quan ro-ma ~ 0.</p>
<img src="tong_hop_pho.png" alt="tong hop pho">
<table><tr><th>File</th><th>RMS ro (dBFS)</th><th>RMS ma</th><th>Phang ro</th><th>Phang ma</th>
<th>Entropy ro</th><th>Entropy ma</th><th>Tu tq ro</th><th>Tu tq ma</th><th>Tuong quan ro-ma</th></tr>
{''.join(tr)}</table>
{''.join(cards)}
<p><small>Tao luc {time.strftime('%Y-%m-%d %H:%M:%S')} boi compare_chau.py</small></p></body></html>"""
    out = os.path.join(folder, "bao_cao.html")
    open(out, "w", encoding="utf-8").write(doc)
    return out


def main():
    ap = argparse.ArgumentParser(description="So sanh ban ma / ban ro cua file .chau")
    ap.add_argument("paths", nargs="+", help="file .chau hoac thu muc")
    ap.add_argument("--key", help="file hex 64 ky tu (mac dinh: khoa thu 00..1F)")
    ap.add_argument("--open", action="store_true", help="mo bao cao bang trinh duyet")
    a = ap.parse_args()
    key = DEV_KEY
    if a.key:
        key = bytes.fromhex("".join(open(a.key).read().split()))
    files = []
    for p in a.paths:
        files += sorted(glob.glob(os.path.join(p, "*.chau"))) if os.path.isdir(p) else [p]
    if not files:
        sys.exit("Khong co file .chau")
    print(f"So sanh {len(files)} file (giai ma bang golden model, moi file 10 s mat khoang vai chuc giay)...")
    rows = [r for r in (process(f, key) for f in files) if r]
    out = report(os.path.dirname(os.path.abspath(files[0])), rows)
    print(f"Bao cao: {out}")
    if a.open:
        os.startfile(out)


if __name__ == "__main__":
    main()
