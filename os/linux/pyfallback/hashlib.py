"""hashlib.py (DU PHONG) - chi dung khi Python tren board THIEU hashlib that.
Thu muc pyfallback/ duoc them vao CUOI sys.path, nen hashlib chuan (neu co) luon duoc uu tien.
Chi co sha256, viet thuan Python theo FIPS 180-4 (da kiem khop hashlib that tren PC)."""
import struct

_K = [
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2]
_M = 0xFFFFFFFF


def _rotr(x, n):
    return ((x >> n) | (x << (32 - n))) & _M


class _Sha256:
    name, digest_size, block_size = "sha256", 32, 64

    def __init__(self, data=b""):
        self._h = [0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
                   0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19]
        self._buf = b""
        self._len = 0
        if data:
            self.update(data)

    def _compress(self, blk):
        w = list(struct.unpack(">16I", blk))
        for i in range(16, 64):
            s0 = _rotr(w[i - 15], 7) ^ _rotr(w[i - 15], 18) ^ (w[i - 15] >> 3)
            s1 = _rotr(w[i - 2], 17) ^ _rotr(w[i - 2], 19) ^ (w[i - 2] >> 10)
            w.append((w[i - 16] + s0 + w[i - 7] + s1) & _M)
        a, b, c, d, e, f, g, h = self._h
        for i in range(64):
            t1 = (h + (_rotr(e, 6) ^ _rotr(e, 11) ^ _rotr(e, 25)) + ((e & f) ^ (~e & g)) + _K[i] + w[i]) & _M
            t2 = ((_rotr(a, 2) ^ _rotr(a, 13) ^ _rotr(a, 22)) + ((a & b) ^ (a & c) ^ (b & c))) & _M
            h, g, f, e, d, c, b, a = g, f, e, (d + t1) & _M, c, b, a, (t1 + t2) & _M
        self._h = [(x + y) & _M for x, y in zip(self._h, (a, b, c, d, e, f, g, h))]

    def update(self, data):
        data = bytes(data)
        self._len += len(data)
        buf = self._buf + data
        n = len(buf) // 64 * 64
        for i in range(0, n, 64):
            self._compress(buf[i:i + 64])
        self._buf = buf[n:]

    def copy(self):
        c = _Sha256.__new__(_Sha256)
        c._h, c._buf, c._len = list(self._h), self._buf, self._len
        return c

    def digest(self):
        c = self.copy()
        bits = c._len * 8
        pad = b"\x80" + b"\x00" * ((55 - c._len) % 64) + struct.pack(">Q", bits)
        c.update(pad)
        return struct.pack(">8I", *c._h)

    def hexdigest(self):
        return self.digest().hex()


def sha256(data=b"", **kw):
    return _Sha256(data)


def new(name, data=b"", **kw):
    if name.lower().replace("-", "") != "sha256":
        raise ValueError("hashlib du phong chi co sha256")
    return _Sha256(data)
