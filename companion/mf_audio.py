"""0.72: internet radio audio with only what Windows has - no extra Python packages (the player's PCs may block
unsigned DLLs; PyAV / miniaudio are blocked on the dev PC by Application Control).

* MfStream: Media Foundation's Source Reader opens an http(s) stream (MP3, AAC / ADTS - what the radio list has)
  and decodes it to 16-bit PCM, mono, at RATE (the reader resamples). ctypes on the COM vtables, no comtypes.
* WaveOut: winmm waveOut, a few buffers in a queue; write() blocks while they are all playing.

Windows only; everything else raises OSError on open.
"""
from __future__ import annotations

import ctypes
import sys
import threading
import uuid
from ctypes import wintypes

RATE = 22050                 # radio: mono 22 kHz is plenty (FM audio stops at 15 kHz, the cab speakers lower)

_HR = ctypes.c_long


class GUID(ctypes.Structure):
    _fields_ = [("Data1", ctypes.c_uint32), ("Data2", ctypes.c_uint16), ("Data3", ctypes.c_uint16),
                ("Data4", ctypes.c_ubyte * 8)]

    @classmethod
    def of(cls, text: str) -> "GUID":
        b = uuid.UUID(text).bytes_le
        g = cls()
        ctypes.memmove(ctypes.byref(g), b, 16)
        return g


MF_MT_MAJOR_TYPE = GUID.of("48eba18e-f8c9-4687-bf11-0a74c9f96a8f")
MF_MT_SUBTYPE = GUID.of("f7e34c9a-42e8-4714-b74b-cb29d72c35e5")
MF_MT_AUDIO_NUM_CHANNELS = GUID.of("37e48bf5-645e-4c5b-89de-ada9e29b696a")
MF_MT_AUDIO_SAMPLES_PER_SECOND = GUID.of("5faeeae7-0290-4c31-9e8a-c534f68d9dba")
MF_MT_AUDIO_BITS_PER_SAMPLE = GUID.of("f2deb57f-40fa-4764-aa33-ed4f2d1ff669")
MFMediaType_Audio = GUID.of("73647561-0000-0010-8000-00aa00389b71")
MFAudioFormat_PCM = GUID.of("00000001-0000-0010-8000-00aa00389b71")
FIRST_AUDIO = 0xFFFFFFFD
MF_SOURCE_READERF_ENDOFSTREAM = 0x2
MF_VERSION = 0x20070


def _call(obj, index: int, restype, *args_types):
    """The COM method at vtable[index] of obj (a c_void_p interface pointer)."""
    vtbl = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    proto = ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *args_types)
    return proto(vtbl[index])


def _release(obj):
    if obj:
        _call(obj, 2, ctypes.c_ulong)(obj)


_started = False
_lock = threading.Lock()


def _mf():
    global _started
    if sys.platform != "win32":
        raise OSError("Windows only")
    plat = ctypes.WinDLL("mfplat")
    rw = ctypes.WinDLL("mfreadwrite")
    with _lock:
        if not _started:
            ctypes.WinDLL("ole32").CoInitializeEx(None, 0)
            hr = plat.MFStartup(MF_VERSION, 0)
            if hr < 0:
                raise OSError(f"MFStartup 0x{hr & 0xffffffff:08x}")
            _started = True
    return plat, rw


class MfStream:
    """One open stream: read() -> PCM bytes (s16 mono RATE), b"" at the end; close()."""

    def __init__(self, url: str, rate: int = RATE):
        plat, rw = _mf()
        ctypes.WinDLL("ole32").CoInitializeEx(None, 0)          # this thread too (MF wants COM)
        self.reader = ctypes.c_void_p()
        hr = rw.MFCreateSourceReaderFromURL(ctypes.c_wchar_p(url), None, ctypes.byref(self.reader))
        if hr < 0:
            raise OSError(f"cannot open stream (0x{hr & 0xffffffff:08x})")
        mt = ctypes.c_void_p()
        if plat.MFCreateMediaType(ctypes.byref(mt)) < 0:
            self.close()
            raise OSError("MFCreateMediaType")
        try:
            set_guid = _call(mt, 24, _HR, ctypes.POINTER(GUID), ctypes.POINTER(GUID))
            set_u32 = _call(mt, 21, _HR, ctypes.POINTER(GUID), ctypes.c_uint32)
            set_guid(mt, ctypes.byref(MF_MT_MAJOR_TYPE), ctypes.byref(MFMediaType_Audio))
            set_guid(mt, ctypes.byref(MF_MT_SUBTYPE), ctypes.byref(MFAudioFormat_PCM))
            set_u32(mt, ctypes.byref(MF_MT_AUDIO_NUM_CHANNELS), 1)
            set_u32(mt, ctypes.byref(MF_MT_AUDIO_SAMPLES_PER_SECOND), rate)
            set_u32(mt, ctypes.byref(MF_MT_AUDIO_BITS_PER_SAMPLE), 16)
            setcur = _call(self.reader, 7, _HR, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_void_p)
            hr = setcur(self.reader, FIRST_AUDIO, None, mt)
            if hr < 0:
                raise OSError(f"no PCM {rate} Hz mono from this stream (0x{hr & 0xffffffff:08x})")
        except OSError:
            _release(mt)
            self.close()
            raise
        _release(mt)
        self.rate = rate
        self._read = _call(self.reader, 9, _HR, ctypes.c_uint32, ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32),
                           ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(ctypes.c_longlong),
                           ctypes.POINTER(ctypes.c_void_p))

    def read(self) -> bytes:
        if not self.reader:
            return b""
        idx, flags, ts, sample = ctypes.c_uint32(), ctypes.c_uint32(), ctypes.c_longlong(), ctypes.c_void_p()
        hr = self._read(self.reader, FIRST_AUDIO, 0, ctypes.byref(idx), ctypes.byref(flags), ctypes.byref(ts),
                        ctypes.byref(sample))
        if hr < 0:
            raise OSError(f"stream read 0x{hr & 0xffffffff:08x}")
        if flags.value & MF_SOURCE_READERF_ENDOFSTREAM and not sample:
            return b""
        if not sample:
            return b"\0\0"                                    # a gap (format change, stream tick): keep going
        buf = ctypes.c_void_p()
        try:
            if _call(sample, 41, _HR, ctypes.POINTER(ctypes.c_void_p))(sample, ctypes.byref(buf)) < 0:
                return b"\0\0"
            ptr, mx, cur = ctypes.c_void_p(), ctypes.c_uint32(), ctypes.c_uint32()
            if _call(buf, 3, _HR, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_uint32),
                     ctypes.POINTER(ctypes.c_uint32))(buf, ctypes.byref(ptr), ctypes.byref(mx), ctypes.byref(cur)) < 0:
                return b"\0\0"
            data = ctypes.string_at(ptr, cur.value)
            _call(buf, 4, _HR)(buf)
            return data
        finally:
            _release(buf)
            _release(sample)

    def close(self):
        _release(self.reader)
        self.reader = None


class WAVEFORMATEX(ctypes.Structure):
    _fields_ = [("wFormatTag", wintypes.WORD), ("nChannels", wintypes.WORD), ("nSamplesPerSec", wintypes.DWORD),
                ("nAvgBytesPerSec", wintypes.DWORD), ("nBlockAlign", wintypes.WORD), ("wBitsPerSample", wintypes.WORD),
                ("cbSize", wintypes.WORD)]


class WAVEHDR(ctypes.Structure):
    pass


WAVEHDR._fields_ = [("lpData", ctypes.c_void_p), ("dwBufferLength", wintypes.DWORD),
                    ("dwBytesRecorded", wintypes.DWORD), ("dwUser", ctypes.c_size_t), ("dwFlags", wintypes.DWORD),
                    ("dwLoops", wintypes.DWORD), ("lpNext", ctypes.c_void_p), ("reserved", ctypes.c_size_t)]
WHDR_DONE = 0x1


class WaveOut:
    """winmm output, mono s16. write(pcm) queues one buffer and waits while `depth` are already playing."""

    def __init__(self, rate: int = RATE, depth: int = 4):
        if sys.platform != "win32":
            raise OSError("Windows only")
        self.winmm = ctypes.WinDLL("winmm")
        fmt = WAVEFORMATEX(1, 1, rate, rate * 2, 2, 16, 0)
        self.h = ctypes.c_void_p()
        r = self.winmm.waveOutOpen(ctypes.byref(self.h), ctypes.c_uint(0xFFFFFFFF), ctypes.byref(fmt), None, None, 0)
        if r != 0:
            raise OSError(f"waveOutOpen {r}")
        self.depth, self.queue = depth, []          # [(header, buffer)]
        self.rate = rate

    def _reap(self):
        keep = []
        for hdr, buf in self.queue:
            if hdr.dwFlags & WHDR_DONE:
                self.winmm.waveOutUnprepareHeader(self.h, ctypes.byref(hdr), ctypes.sizeof(WAVEHDR))
            else:
                keep.append((hdr, buf))
        self.queue = keep

    def write(self, pcm: bytes, stop: threading.Event | None = None):
        import time
        while True:
            self._reap()
            if len(self.queue) < self.depth or (stop and stop.is_set()):
                break
            time.sleep(0.01)
        if stop and stop.is_set():
            return
        buf = ctypes.create_string_buffer(pcm, len(pcm))
        hdr = WAVEHDR()
        hdr.lpData, hdr.dwBufferLength = ctypes.cast(buf, ctypes.c_void_p), len(pcm)
        self.winmm.waveOutPrepareHeader(self.h, ctypes.byref(hdr), ctypes.sizeof(WAVEHDR))
        self.winmm.waveOutWrite(self.h, ctypes.byref(hdr), ctypes.sizeof(WAVEHDR))
        self.queue.append((hdr, buf))

    def close(self):
        if self.h:
            self.winmm.waveOutReset(self.h)
            self._reap()
            self.winmm.waveOutClose(self.h)
            self.h = None
