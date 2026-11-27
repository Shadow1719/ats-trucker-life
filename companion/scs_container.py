"""ScsC save container: decode and re-encode.

ATS / ETS2 wrap save files in an ``ScsC`` container::

    offset  size  field
    0       4     signature  b"ScsC"
    4       32    HMAC       (scheme unknown - see below)
    36      16    IV         AES-256-CBC initialisation vector
    52      4     DataSize   uint32 LE, size of the decompressed payload
    56      ...   AES-256-CBC(zlib(payload)), PKCS#7 padded

Key and layout come from SII_Decrypt (TheLazyTomcat, MPL-2.0,
https://github.com/TheLazyTomcat/SII_Decrypt), ``Source/SII_Decrypt_Decryptor.pas``
- credited in docs/BASE_THIRD_PARTY_NOTICES.md. Verified on a real ATS 1.60 save:
with ``uset g_save_format "2"`` the payload is plaintext ``SiiNunit``
(the game still encrypts it). A binary ``BSII`` payload is decoded as bytes
here but the save tools refuse to edit it.

HMAC: none of the usual constructions (HMAC-SHA256/SHA1/MD5 over any
combination of signature, IV, size, ciphertext, payload with the SII key)
reproduces the stored value, and SII_Decrypt never checks it. On re-encode
the original 32 bytes are carried over unchanged. Whether ATS verifies it is
unknown until a re-encoded save is loaded in the game.

The IV for a re-encode is supplied by the caller. The save actuator derives
it from the transaction id and the source hash, so a retried transaction
produces byte-identical output (its journal relies on stable hashes). The
key is public, so IV reuse has no security meaning here.

No third-party dependency: AES is implemented below in pure Python and
cross-checked against ``cryptography`` in the tests. If ``cryptography`` is
installed it is used instead, purely for speed.
"""
from __future__ import annotations

import hashlib
import struct
import zlib
from dataclasses import dataclass

SIGNATURE = b"ScsC"
HEADER_SIZE = 56
SII_KEY = bytes([
    0x2A, 0x5F, 0xCB, 0x17, 0x91, 0xD2, 0x2F, 0xB6, 0x02, 0x45, 0xB3, 0xD8, 0x36, 0x9E, 0xD0, 0xB2,
    0xC2, 0x73, 0x71, 0x56, 0x3F, 0xBF, 0x1F, 0x3C, 0x9E, 0xDF, 0x6B, 0x11, 0x82, 0x5A, 0x5D, 0x0A,
])
MAX_PAYLOAD = 512 * 1024 * 1024


class ScsContainerError(ValueError):
    pass


@dataclass(frozen=True)
class ScsHeader:
    hmac: bytes
    iv: bytes
    data_size: int


def is_scsc(raw: bytes) -> bool:
    return raw[:4] == SIGNATURE


# ---------------------------------------------------------------------------
# Pure-Python AES-256 (FIPS-197), table based.

def _xtime(a: int) -> int:
    a <<= 1
    return (a ^ 0x11B) & 0xFF if a & 0x100 else a


def _build_tables():
    sbox = [0] * 256
    inv = [0] * 256
    p = q = 1
    while True:  # generate the S-box from the multiplicative inverse + affine map
        p = p ^ ((p << 1) & 0xFF) ^ (0x1B if p & 0x80 else 0)
        q ^= q << 1
        q ^= q << 2
        q ^= q << 4
        q &= 0xFF
        if q & 0x80:
            q ^= 0x09
        x = q ^ (((q << 1) | (q >> 7)) & 0xFF) ^ (((q << 2) | (q >> 6)) & 0xFF) \
            ^ (((q << 3) | (q >> 5)) & 0xFF) ^ (((q << 4) | (q >> 4)) & 0xFF) ^ 0x63
        sbox[p] = x
        inv[x] = p
        if p == 1:
            break
    sbox[0] = 0x63
    inv[0x63] = 0

    def mul(a, b):
        r = 0
        while b:
            if b & 1:
                r ^= a
            a = _xtime(a)
            b >>= 1
        return r

    te = [[0] * 256 for _ in range(4)]
    td = [[0] * 256 for _ in range(4)]
    for i in range(256):
        s = sbox[i]
        w = (mul(s, 2) << 24) | (s << 16) | (s << 8) | mul(s, 3)
        si = inv[i]
        v = (mul(si, 14) << 24) | (mul(si, 9) << 16) | (mul(si, 13) << 8) | mul(si, 11)
        for r in range(4):
            te[r][i] = ((w >> (8 * r)) | (w << (32 - 8 * r))) & 0xFFFFFFFF
            td[r][i] = ((v >> (8 * r)) | (v << (32 - 8 * r))) & 0xFFFFFFFF
    return sbox, inv, te, td, mul


_SBOX, _INV_SBOX, _TE, _TD, _MUL = _build_tables()


def _expand_key(key: bytes) -> tuple[list[int], list[int]]:
    nk, nr = 8, 14
    w = list(struct.unpack(">8I", key))
    rcon = 1
    for i in range(nk, 4 * (nr + 1)):
        t = w[i - 1]
        if i % nk == 0:
            t = ((t << 8) | (t >> 24)) & 0xFFFFFFFF
            t = (_SBOX[t >> 24] << 24) | (_SBOX[(t >> 16) & 0xFF] << 16) | (_SBOX[(t >> 8) & 0xFF] << 8) | _SBOX[t & 0xFF]
            t ^= rcon << 24
            rcon = _xtime(rcon)
        elif i % nk == 4:
            t = (_SBOX[t >> 24] << 24) | (_SBOX[(t >> 16) & 0xFF] << 16) | (_SBOX[(t >> 8) & 0xFF] << 8) | _SBOX[t & 0xFF]
        w.append(w[i - nk] ^ t)
    # decryption schedule: reversed rounds, InvMixColumns on the inner ones
    dk = []
    for rnd in range(nr, -1, -1):
        for c in range(4):
            x = w[4 * rnd + c]
            if 0 < rnd < nr:
                x = (_TD[0][_SBOX[x >> 24]] ^ _TD[1][_SBOX[(x >> 16) & 0xFF]]
                     ^ _TD[2][_SBOX[(x >> 8) & 0xFF]] ^ _TD[3][_SBOX[x & 0xFF]])
            dk.append(x)
    return w, dk


_EK, _DK = _expand_key(SII_KEY)


def _encrypt_block(s0, s1, s2, s3, ek=_EK):
    te0, te1, te2, te3 = _TE
    s0 ^= ek[0]; s1 ^= ek[1]; s2 ^= ek[2]; s3 ^= ek[3]
    k = 4
    for _ in range(13):
        t0 = te0[s0 >> 24] ^ te1[(s1 >> 16) & 255] ^ te2[(s2 >> 8) & 255] ^ te3[s3 & 255] ^ ek[k]
        t1 = te0[s1 >> 24] ^ te1[(s2 >> 16) & 255] ^ te2[(s3 >> 8) & 255] ^ te3[s0 & 255] ^ ek[k + 1]
        t2 = te0[s2 >> 24] ^ te1[(s3 >> 16) & 255] ^ te2[(s0 >> 8) & 255] ^ te3[s1 & 255] ^ ek[k + 2]
        t3 = te0[s3 >> 24] ^ te1[(s0 >> 16) & 255] ^ te2[(s1 >> 8) & 255] ^ te3[s2 & 255] ^ ek[k + 3]
        s0, s1, s2, s3 = t0, t1, t2, t3
        k += 4
    sb = _SBOX
    return (
        ((sb[s0 >> 24] << 24) | (sb[(s1 >> 16) & 255] << 16) | (sb[(s2 >> 8) & 255] << 8) | sb[s3 & 255]) ^ ek[k],
        ((sb[s1 >> 24] << 24) | (sb[(s2 >> 16) & 255] << 16) | (sb[(s3 >> 8) & 255] << 8) | sb[s0 & 255]) ^ ek[k + 1],
        ((sb[s2 >> 24] << 24) | (sb[(s3 >> 16) & 255] << 16) | (sb[(s0 >> 8) & 255] << 8) | sb[s1 & 255]) ^ ek[k + 2],
        ((sb[s3 >> 24] << 24) | (sb[(s0 >> 16) & 255] << 16) | (sb[(s1 >> 8) & 255] << 8) | sb[s2 & 255]) ^ ek[k + 3],
    )


def _decrypt_block(s0, s1, s2, s3, dk=_DK):
    td0, td1, td2, td3 = _TD
    s0 ^= dk[0]; s1 ^= dk[1]; s2 ^= dk[2]; s3 ^= dk[3]
    k = 4
    for _ in range(13):
        t0 = td0[s0 >> 24] ^ td1[(s3 >> 16) & 255] ^ td2[(s2 >> 8) & 255] ^ td3[s1 & 255] ^ dk[k]
        t1 = td0[s1 >> 24] ^ td1[(s0 >> 16) & 255] ^ td2[(s3 >> 8) & 255] ^ td3[s2 & 255] ^ dk[k + 1]
        t2 = td0[s2 >> 24] ^ td1[(s1 >> 16) & 255] ^ td2[(s0 >> 8) & 255] ^ td3[s3 & 255] ^ dk[k + 2]
        t3 = td0[s3 >> 24] ^ td1[(s2 >> 16) & 255] ^ td2[(s1 >> 8) & 255] ^ td3[s0 & 255] ^ dk[k + 3]
        s0, s1, s2, s3 = t0, t1, t2, t3
        k += 4
    ib = _INV_SBOX
    return (
        ((ib[s0 >> 24] << 24) | (ib[(s3 >> 16) & 255] << 16) | (ib[(s2 >> 8) & 255] << 8) | ib[s1 & 255]) ^ dk[k],
        ((ib[s1 >> 24] << 24) | (ib[(s0 >> 16) & 255] << 16) | (ib[(s3 >> 8) & 255] << 8) | ib[s2 & 255]) ^ dk[k + 1],
        ((ib[s2 >> 24] << 24) | (ib[(s1 >> 16) & 255] << 16) | (ib[(s0 >> 8) & 255] << 8) | ib[s3 & 255]) ^ dk[k + 2],
        ((ib[s3 >> 24] << 24) | (ib[(s2 >> 16) & 255] << 16) | (ib[(s1 >> 8) & 255] << 8) | ib[s0 & 255]) ^ dk[k + 3],
    )


def _py_cbc_decrypt(data: bytes, iv: bytes) -> bytes:
    n = len(data) // 4
    words = struct.unpack(f">{n}I", data)
    p0, p1, p2, p3 = struct.unpack(">4I", iv)
    out = []
    append = out.extend
    for i in range(0, n, 4):
        c0, c1, c2, c3 = words[i], words[i + 1], words[i + 2], words[i + 3]
        d0, d1, d2, d3 = _decrypt_block(c0, c1, c2, c3)
        append((d0 ^ p0, d1 ^ p1, d2 ^ p2, d3 ^ p3))
        p0, p1, p2, p3 = c0, c1, c2, c3
    return struct.pack(f">{n}I", *out)


def _py_cbc_encrypt(data: bytes, iv: bytes) -> bytes:
    n = len(data) // 4
    words = struct.unpack(f">{n}I", data)
    c0, c1, c2, c3 = struct.unpack(">4I", iv)
    out = []
    append = out.extend
    for i in range(0, n, 4):
        c0, c1, c2, c3 = _encrypt_block(words[i] ^ c0, words[i + 1] ^ c1, words[i + 2] ^ c2, words[i + 3] ^ c3)
        append((c0, c1, c2, c3))
    return struct.pack(f">{n}I", *out)


def _cng_cbc(data: bytes, iv: bytes, encrypt: bool) -> bytes | None:
    """0.74.15: Windows' own AES (bcrypt.dll) - the installed app has no `cryptography`, and the pure-Python AES took
    minutes on a whole save, starving the UI (the maintainer: "Installing..." stuck, Rebuild slow). None = not available."""
    import ctypes
    import sys as _sys
    if _sys.platform != "win32":
        return None
    try:
        bc = ctypes.WinDLL("bcrypt")
    except OSError:
        return None
    from ctypes import byref, c_void_p, c_ulong, create_string_buffer, create_unicode_buffer
    alg, key = c_void_p(), c_void_p()
    try:
        if bc.BCryptOpenAlgorithmProvider(byref(alg), ctypes.c_wchar_p("AES"), None, 0):
            return None
        mode = create_unicode_buffer("ChainingModeCBC")
        if bc.BCryptSetProperty(alg, ctypes.c_wchar_p("ChainingMode"), mode, ctypes.sizeof(mode), 0):
            return None
        kb = create_string_buffer(SII_KEY, len(SII_KEY))
        if bc.BCryptGenerateSymmetricKey(alg, byref(key), None, 0, kb, len(SII_KEY), 0):
            return None
        inp = create_string_buffer(data, len(data))
        ivb = create_string_buffer(iv, len(iv))
        out = create_string_buffer(len(data))
        got = c_ulong(0)
        fn = bc.BCryptEncrypt if encrypt else bc.BCryptDecrypt
        if fn(key, inp, len(data), None, ivb, len(iv), out, len(data), byref(got), 0):
            return None
        return out.raw[:got.value]
    finally:
        if key:
            bc.BCryptDestroyKey(key)
        if alg:
            bc.BCryptCloseAlgorithmProvider(alg, 0)


def _cbc(data: bytes, iv: bytes, encrypt: bool, force_python: bool = False) -> bytes:
    if not force_python:
        try:
            from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        except ImportError:
            fast = _cng_cbc(data, iv, encrypt)
            if fast is not None:
                return fast
        else:
            ctx = Cipher(algorithms.AES(SII_KEY), modes.CBC(iv))
            op = ctx.encryptor() if encrypt else ctx.decryptor()
            return op.update(data) + op.finalize()
    return _py_cbc_encrypt(data, iv) if encrypt else _py_cbc_decrypt(data, iv)


def payload_head(raw: bytes, n: int = 16) -> bytes:
    """The first bytes of the payload (b"SiiNunit" text / b"BSII" binary) from the first blocks only - cheap."""
    header = parse_header(raw)
    body = raw[HEADER_SIZE:HEADER_SIZE + 4096]
    body = body[:len(body) // 16 * 16]
    if not body:
        return b""
    try:
        return zlib.decompressobj().decompress(_cbc(body, header.iv, encrypt=False), n)
    except zlib.error:
        return b""


# ---------------------------------------------------------------------------
# Container


def parse_header(raw: bytes) -> ScsHeader:
    if len(raw) < HEADER_SIZE or not is_scsc(raw):
        raise ScsContainerError("Not an ScsC container.")
    data_size = struct.unpack("<I", raw[52:56])[0]
    if data_size <= 0 or data_size > MAX_PAYLOAD:
        raise ScsContainerError(f"Implausible ScsC payload size {data_size}.")
    return ScsHeader(hmac=bytes(raw[4:36]), iv=bytes(raw[36:52]), data_size=data_size)


def decode(raw: bytes, *, force_python: bool = False) -> tuple[bytes, ScsHeader]:
    header = parse_header(raw)
    body = raw[HEADER_SIZE:]
    if not body or len(body) % 16:
        raise ScsContainerError("ScsC ciphertext length is not a multiple of 16.")
    padded = _cbc(body, header.iv, encrypt=False, force_python=force_python)
    pad = padded[-1]
    if not 1 <= pad <= 16 or padded[-pad:] != bytes([pad]) * pad:
        raise ScsContainerError("ScsC padding is invalid (wrong key or corrupt file).")
    try:
        inflater = zlib.decompressobj()
        payload = inflater.decompress(padded[:-pad], header.data_size + 1)
        if not inflater.eof or inflater.unconsumed_tail:
            raise ScsContainerError("ScsC zlib stream is incomplete or longer than declared.")
    except zlib.error as exc:
        raise ScsContainerError(f"ScsC zlib error: {exc}") from exc
    if len(payload) != header.data_size:
        raise ScsContainerError(
            f"ScsC payload is {len(payload)} bytes, header declares {header.data_size}.")
    return payload, header


def derive_iv(*parts: str) -> bytes:
    """Deterministic IV from caller-supplied strings (transaction id, source hash)."""
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).digest()[:16]


def encode(payload: bytes, *, hmac: bytes, iv: bytes, force_python: bool = False) -> bytes:
    if len(hmac) != 32 or len(iv) != 16:
        raise ScsContainerError("hmac must be 32 bytes and iv 16 bytes.")
    if not payload or len(payload) > MAX_PAYLOAD:
        raise ScsContainerError("Payload size out of range.")
    compressed = zlib.compress(payload, 6)  # level 6 = the game's bytes with classic zlib (ATS 1.60); zlib-ng: other valid bytes
    pad = 16 - (len(compressed) % 16)
    body = _cbc(compressed + bytes([pad]) * pad, iv, encrypt=True, force_python=force_python)
    return SIGNATURE + hmac + iv + struct.pack("<I", len(payload)) + body


def payload_kind(payload: bytes) -> str:
    if payload.startswith(b"SiiNunit"):
        return "plaintext_sii"
    if payload.startswith(b"BSII"):
        return "binary_bsii"
    return "unknown"
