# SPDX-License-Identifier: MIT
#
# The CityHash64 functions below are a Python port of CityHash v1.0.3:
# Copyright (c) 2011 Google, Inc.
# The HashFS reader around them is part of Trucker Life and is released under the same MIT terms.
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in
# all copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
# THE SOFTWARE.
"""Minimal read-only SCS HashFS v1/v2 reader (plain files + directory listings)."""
from __future__ import annotations

import struct
import zlib

M = (1 << 64) - 1
k0 = 0xC3A5C85C97CB3127
k1 = 0xB492B66FBE98F273
k2 = 0x9AE16A3B2F90404F
k3 = 0xC949D7C7509E6557
KMUL = 0x9DDFEA08EB382D69


def _f64(s, i): return struct.unpack_from("<Q", s, i)[0]
def _f32(s, i): return struct.unpack_from("<I", s, i)[0]
def _rot(v, n): return v if n == 0 else ((v >> n) | (v << (64 - n))) & M
def _sm(v): return v ^ (v >> 47)
def _bswap(v): return int.from_bytes(v.to_bytes(8, "little"), "big")


def _h16(u, v, mul=KMUL):
    a = ((u ^ v) * mul) & M; a ^= a >> 47
    b = ((v ^ a) * mul) & M; b ^= b >> 47
    return (b * mul) & M


# CityHash64 v1.0.3 (the variant used by SCS HashFS)
def _len0to16(s):
    n = len(s)
    if n > 8:
        a = _f64(s, 0); b = _f64(s, n - 8)
        return _h16(a, _rot((b + n) & M, n)) ^ b
    if n >= 4:
        a = _f32(s, 0)
        return _h16((n + (a << 3)) & M, _f32(s, n - 4))
    if n > 0:
        a, b, c = s[0], s[n >> 1], s[n - 1]
        y = (a + (b << 8)) & 0xFFFFFFFF; z = n + (c << 2)
        return (_sm(((y * k2) ^ (z * k3)) & M) * k2) & M
    return k2


def _len17to32(s):
    n = len(s)
    a = (_f64(s, 0) * k1) & M; b = _f64(s, 8)
    c = (_f64(s, n - 8) * k2) & M; d = (_f64(s, n - 16) * k0) & M
    return _h16((_rot((a - b) & M, 43) + _rot(c, 30) + d) & M,
                (a + _rot(b ^ k3, 20) - c + n) & M)


def _weak(w, x, y, z, a, b):
    a = (a + w) & M
    b = _rot((b + a + z) & M, 21)
    c = a
    a = (a + x + y) & M
    b = (b + _rot(a, 44)) & M
    return (a + z) & M, (b + c) & M


def _weak_s(s, i, a, b):
    return _weak(_f64(s, i), _f64(s, i + 8), _f64(s, i + 16), _f64(s, i + 24), a, b)


def _len33to64(s):
    n = len(s)
    z = _f64(s, 24)
    a = (_f64(s, 0) + (n + _f64(s, n - 16)) * k0) & M
    b = _rot((a + z) & M, 52); c = _rot(a, 37)
    a = (a + _f64(s, 8)) & M; c = (c + _rot(a, 7)) & M
    a = (a + _f64(s, 16)) & M
    vf = (a + z) & M; vs = (b + _rot(a, 31) + c) & M
    a = (_f64(s, 16) + _f64(s, n - 32)) & M
    z = _f64(s, n - 8)
    b = _rot((a + z) & M, 52); c = _rot(a, 37)
    a = (a + _f64(s, n - 24)) & M; c = (c + _rot(a, 7)) & M
    a = (a + _f64(s, n - 16)) & M
    wf = (a + z) & M; ws = (b + _rot(a, 31) + c) & M
    r = _sm(((vf + ws) * k2 + (wf + vs) * k0) & M)
    return (_sm((r * k0 + vs) & M) * k2) & M


def city64(s: bytes) -> int:
    n = len(s)
    if n <= 32:
        return _len0to16(s) if n <= 16 else _len17to32(s)
    if n <= 64:
        return _len33to64(s)
    x = _f64(s, n - 40)
    y = (_f64(s, n - 16) + _f64(s, n - 56)) & M
    z = _h16((_f64(s, n - 48) + n) & M, _f64(s, n - 24))
    v = _weak_s(s, n - 64, n, z)
    w = _weak_s(s, n - 32, (y + k1) & M, x)
    x = (x * k1 + _f64(s, 0)) & M
    rem = (n - 1) & ~63
    p = 0
    while True:
        x = (_rot((x + y + v[0] + _f64(s, p + 8)) & M, 37) * k1) & M
        y = (_rot((y + v[1] + _f64(s, p + 48)) & M, 42) * k1) & M
        x ^= w[1]
        y = (y + v[0] + _f64(s, p + 40)) & M
        z = (_rot((z + w[0]) & M, 33) * k1) & M
        v = _weak_s(s, p, (v[1] * k1) & M, (x + w[0]) & M)
        w = _weak_s(s, p + 32, (z + w[1]) & M, (y + _f64(s, p + 16)) & M)
        z, x = x, z
        p += 64; rem -= 64
        if rem == 0:
            break
    return _h16((_h16(v[0], w[0]) + _sm(y) * k1 + z) & M, (_h16(v[1], w[1]) + x) & M)


def path_hash(path: str, salt: int = 0) -> int:
    p = path.strip("/")
    if salt:
        p = str(salt) + p
    return city64(p.encode("utf-8"))


class HashFS:
    def __init__(self, path: str):
        self.path = path
        self.f = open(path, "rb")
        hdr = self.f.read(64)
        magic, ver, self.salt, method = struct.unpack_from("<IHH4s", hdr, 0)
        if magic != 0x23534353:
            raise ValueError(f"{path}: not HashFS")
        self.version = ver
        self.entries = {}
        if ver == 2:
            self._read_v2(hdr)
        elif ver == 1:
            self._read_v1(hdr)
        else:
            raise ValueError(f"{path}: HashFS v{ver} unsupported")

    def _read_v1(self, hdr):
        count, start = struct.unpack_from("<IQ", hdr, 12)[0], struct.unpack_from("<I", hdr, 16)[0]
        self.f.seek(start)
        for _ in range(count):
            h, off, flags, crc, size, zsize = struct.unpack("<QQIIII", self.f.read(32))
            self.entries[h] = ("v1", off, size, zsize, bool(flags & 1), bool(flags & 2))

    def _read_v2(self, hdr):
        (ecount, ezlen, mcount, mzlen, estart, mstart) = struct.unpack_from("<IIIIQQ", hdr, 12)
        self.f.seek(estart)
        et = zlib.decompress(self.f.read(ezlen))
        self.f.seek(mstart)
        mt = zlib.decompress(self.f.read(mzlen))
        for i in range(ecount):
            h, midx, mcnt, flags = struct.unpack_from("<QIHH", et, i * 16)
            is_dir = bool(flags & 1)
            for j in range(mcnt):
                word = _f32(mt, (midx + j) * 4)
                idx, typ = word & 0xFFFFFF, word >> 24
                if typ in (0x80, 0x81):  # plain / directory
                    zs_flags, size, _unk, off = struct.unpack_from("<IIII", mt, idx * 4)
                    zsize = zs_flags & 0x0FFFFFFF
                    compressed = bool((zs_flags >> 28) & 0xF)
                    self.entries[h] = ("v2", off * 16, size & 0x0FFFFFFF, zsize, is_dir, compressed)
                    break

    def _raw(self, e):
        _, off, size, zsize, is_dir, comp = e
        self.f.seek(off)
        data = self.f.read(zsize)
        if comp or zsize != size:
            try:
                data = zlib.decompress(data)
            except zlib.error:
                data = zlib.decompress(data, -15)
        return data

    def has(self, path):
        return path_hash(path, self.salt) in self.entries

    def read(self, path):
        e = self.entries.get(path_hash(path, self.salt))
        return None if e is None else self._raw(e)

    def listdir(self, path):
        """Return (dirs, files) or None."""
        e = self.entries.get(path_hash(path, self.salt))
        if e is None:
            return None
        data = self._raw(e)
        if e[0] == "v2":
            n = _f32(data, 0)
            lens = data[4:4 + n]
            p = 4 + n
            names = []
            for L in lens:
                names.append(data[p:p + L].decode("utf-8", "replace")); p += L
        else:
            names = [x for x in data.decode("utf-8", "replace").split("\n") if x]
        dirs = [x[1:] if x.startswith("/") else x[1:] for x in names if x.startswith(("/", "*"))]
        files = [x for x in names if not x.startswith(("/", "*"))]
        return dirs, files

    def walk(self, path):
        r = self.listdir(path)
        if r is None:
            return
        dirs, files = r
        yield path, dirs, files
        for d in dirs:
            yield from self.walk(f"{path.rstrip('/')}/{d}" if path else d)
