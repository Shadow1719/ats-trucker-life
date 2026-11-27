import os
import struct
import unittest
import zlib
from pathlib import Path

from companion import scs_container as sc

REAL_INFO = Path(__file__).resolve().parent / "fixtures" / "ats160_real_info_scsc.sii"

try:
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    HAVE_CRYPTOGRAPHY = True
except ImportError:  # the product works without it
    HAVE_CRYPTOGRAPHY = False


class AesTests(unittest.TestCase):
    def test_fips197_aes256_vector(self):
        ek, dk = sc._expand_key(bytes(range(32)))
        pt = bytes.fromhex("00112233445566778899aabbccddeeff")
        ct = struct.pack(">4I", *sc._encrypt_block(*struct.unpack(">4I", pt), ek=ek))
        self.assertEqual(ct.hex(), "8ea2b7ca516745bfeafc49904b496089")
        back = struct.pack(">4I", *sc._decrypt_block(*struct.unpack(">4I", ct), dk=dk))
        self.assertEqual(back, pt)

    def test_python_cbc_roundtrip(self):
        for n in (16, 160, 4096):
            data, iv = os.urandom(n), os.urandom(16)
            self.assertEqual(sc._py_cbc_decrypt(sc._py_cbc_encrypt(data, iv), iv), data)

    @unittest.skipUnless(HAVE_CRYPTOGRAPHY, "cryptography not installed")
    def test_python_cbc_matches_cryptography(self):
        for n in (16, 512, 8192):
            data, iv = os.urandom(n), os.urandom(16)
            enc = Cipher(algorithms.AES(sc.SII_KEY), modes.CBC(iv)).encryptor()
            self.assertEqual(sc._py_cbc_encrypt(data, iv), enc.update(data) + enc.finalize())


class RealSaveTests(unittest.TestCase):
    """info.sii written by ATS 1.60 with uset g_save_format "2"."""

    def test_real_file_decodes_to_plaintext(self):
        raw = REAL_INFO.read_bytes()
        payload, header = sc.decode(raw, force_python=True)
        self.assertEqual(sc.payload_kind(payload), "plaintext_sii")
        self.assertIn(b'name: "ADE test 2"', payload)
        self.assertIn(b"info_money_account: 2868", payload)
        self.assertEqual(header.data_size, len(payload))

    @unittest.skipIf("zlib-ng" in zlib.ZLIB_RUNTIME_VERSION,
                     "zlib-ng (Python 3.14 on Windows) compresses validly but with other bytes than the game's zlib")
    def test_unchanged_payload_reencodes_byte_identical(self):
        raw = REAL_INFO.read_bytes()
        payload, header = sc.decode(raw)
        self.assertEqual(sc.encode(payload, hmac=header.hmac, iv=header.iv, force_python=True), raw)

    def test_unchanged_payload_reencodes_to_the_same_save(self):
        """Any zlib: the re-encoded file decodes to the same payload and header (what the game reads)."""
        raw = REAL_INFO.read_bytes()
        payload, header = sc.decode(raw)
        again, h2 = sc.decode(sc.encode(payload, hmac=header.hmac, iv=header.iv, force_python=True))
        self.assertEqual(again, payload)
        self.assertEqual((h2.hmac, h2.iv, h2.data_size), (header.hmac, header.iv, header.data_size))

    def test_changed_payload_roundtrips_and_keeps_hmac(self):
        raw = REAL_INFO.read_bytes()
        payload, header = sc.decode(raw)
        changed = payload.replace(b"info_money_account: 2868", b"info_money_account: 2768")
        out = sc.encode(changed, hmac=header.hmac, iv=sc.derive_iv("t"))
        again, h2 = sc.decode(out)
        self.assertEqual(again, changed)
        self.assertEqual(h2.hmac, header.hmac)


class ErrorTests(unittest.TestCase):
    def test_rejects_non_container_and_bad_data(self):
        with self.assertRaises(sc.ScsContainerError):
            sc.decode(b"SiiNunit\n{}")
        raw = sc.encode(b"SiiNunit\r\n{\r\n}\r\n", hmac=bytes(32), iv=bytes(16))
        with self.assertRaises(sc.ScsContainerError):
            sc.decode(raw[:-1])                                   # not a multiple of 16
        wrong_size = raw[:52] + struct.pack("<I", 999) + raw[56:]
        with self.assertRaises(sc.ScsContainerError):
            sc.decode(wrong_size)                                  # size mismatch
        corrupt = raw[:-16] + bytes(16)
        with self.assertRaises(sc.ScsContainerError):
            sc.decode(corrupt)                                     # padding / zlib

    def test_encode_is_deterministic_for_same_iv(self):
        p = b"SiiNunit\r\n{\r\n x: 1\r\n}\r\n"
        iv = sc.derive_iv("tx", "hash")
        self.assertEqual(sc.encode(p, hmac=bytes(32), iv=iv), sc.encode(p, hmac=bytes(32), iv=iv))
        self.assertEqual(zlib.decompress(sc._cbc(sc.encode(p, hmac=bytes(32), iv=iv)[56:], iv, False)[:-sc._cbc(sc.encode(p, hmac=bytes(32), iv=iv)[56:], iv, False)[-1]]), p)


if __name__ == "__main__":
    unittest.main()
