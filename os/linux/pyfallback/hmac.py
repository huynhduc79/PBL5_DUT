"""hmac.py (DU PHONG) - chi dung khi Python tren board THIEU hmac that. HMAC theo RFC 2104."""
import hashlib as _hashlib


class HMAC:
    def __init__(self, key, msg=None, digestmod=None):
        if digestmod is None:
            raise TypeError("can digestmod")
        ctor = digestmod if callable(digestmod) else (lambda d=b"": _hashlib.new(digestmod, d))
        self._ctor = ctor
        bs = ctor().block_size
        key = bytes(key)
        if len(key) > bs:
            key = ctor(key).digest()
        key = key.ljust(bs, b"\x00")
        self._inner = ctor(bytes(k ^ 0x36 for k in key))
        self._outer = ctor(bytes(k ^ 0x5C for k in key))
        self.digest_size = self._inner.digest_size
        if msg is not None:
            self.update(msg)

    def update(self, msg):
        self._inner.update(msg)

    def digest(self):
        o = self._outer.copy()
        o.update(self._inner.digest())
        return o.digest()

    def hexdigest(self):
        return self.digest().hex()


def new(key, msg=None, digestmod=None):
    return HMAC(key, msg, digestmod)


def compare_digest(a, b):
    return a == b
