"""0.74.25.32: the app as a page over the game (the cab laptop, the maintainer: "you must reach the app from the cab / the game").

A hidden Microsoft Edge (headless, part of Windows) opens the app's own page at the overlay's size; the DevTools
protocol sends a JPEG of the page whenever it changes (Page.startScreencast) and takes the clicks back
(Input.dispatchMouseEvent). Trucker Life Core draws the picture over the game and sends the mouse; the frames reach it
through a shared memory block (ScreenShare), the clicks come back as events. Written from scratch; the WebSocket
client below is the minimum RFC 6455 needs (text frames, client masking) - the standard library has none.
"""
from __future__ import annotations

import base64
import json
import mmap
import os
import socket
import struct
import subprocess
import threading
import time
from pathlib import Path

W, H = 1600, 900                     # the page's size (16:9); the core scales it to the screen


# -- a minimal WebSocket client ---------------------------------------------------------------------------------------
class WebSocket:
    def __init__(self, url: str, timeout: float = 5.0):
        assert url.startswith("ws://")
        hostport, _, path = url[5:].partition("/")
        host, _, port = hostport.partition(":")
        self.sock = socket.create_connection((host, int(port or 80)), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((f"GET /{path} HTTP/1.1\r\nHost: {hostport}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                           f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ConnectionError("websocket handshake: closed")
            head += chunk
        if b" 101 " not in head.split(b"\r\n", 1)[0]:
            raise ConnectionError("websocket handshake: " + head.split(b"\r\n", 1)[0].decode(errors="replace"))
        self.buf = head.split(b"\r\n\r\n", 1)[1]
        self.lock = threading.Lock()

    def send(self, text: str) -> None:
        data = text.encode("utf-8")
        n = len(data)
        head = bytes([0x81])
        if n < 126:
            head += bytes([0x80 | n])
        elif n < 65536:
            head += bytes([0x80 | 126]) + struct.pack(">H", n)
        else:
            head += bytes([0x80 | 127]) + struct.pack(">Q", n)
        mask = os.urandom(4)
        body = bytes(b ^ mask[i % 4] for i, b in enumerate(data)) if n < 4096 else _mask(data, mask)
        with self.lock:
            self.sock.sendall(head + mask + body)

    def _read(self, n: int) -> bytes:
        while len(self.buf) < n:
            chunk = self.sock.recv(max(65536, n - len(self.buf)))
            if not chunk:
                raise ConnectionError("websocket closed")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def recv(self) -> str | None:
        """The next text message (fragments joined); None when the peer closed."""
        parts = []
        while True:
            b0, b1 = self._read(2)
            n = b1 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._read(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._read(8))[0]
            mask = self._read(4) if b1 & 0x80 else None
            data = self._read(n)
            if mask:
                data = _mask(data, mask)
            op = b0 & 0x0F
            if op == 8:
                return None
            if op == 9:                                  # ping -> pong
                with self.lock:
                    self.sock.sendall(bytes([0x8A, 0x80]) + os.urandom(4))
                continue
            if op in (0, 1, 2):
                parts.append(data)
                if b0 & 0x80:
                    return b"".join(parts).decode("utf-8", "replace")

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass


def _mask(data: bytes, mask: bytes) -> bytes:
    m = (mask * (len(data) // 4 + 1))[:len(data)]
    return (int.from_bytes(data, "big") ^ int.from_bytes(m, "big")).to_bytes(len(data), "big")


# -- the frames to the core -------------------------------------------------------------------------------------------
class ScreenShare:
    """A named shared memory block (core: screen_view.hpp): a header (b"TLSC", seq, jpeg length, width, height) and two
    slots of 4 MB - frame seq goes to slot seq % 2, the header last - so the core never reads a frame being written."""
    NAME = "TruckerLifeScreen"
    SLOT, HEAD_SIZE = 4 * 1024 * 1024, 64
    HEAD = struct.Struct("<4sIIHH")

    def __init__(self):
        self.mem = mmap.mmap(-1, self.HEAD_SIZE + 2 * self.SLOT, tagname=self.NAME)
        self.seq = 0

    def put(self, jpeg: bytes, w: int, h: int) -> bool:
        if len(jpeg) > self.SLOT:
            return False
        seq = self.seq + 1
        self.mem.seek(self.HEAD_SIZE + (seq % 2) * self.SLOT)
        self.mem.write(jpeg)
        self.mem.seek(0)
        self.mem.write(self.HEAD.pack(b"TLSC", seq, len(jpeg), w, h))
        self.seq = seq
        return True

    def close(self) -> None:
        self.mem.close()


# -- the hidden Edge ---------------------------------------------------------------------------------------------------
class EdgeCast:
    def __init__(self, edge: str, profile: Path, on_frame, log=print):
        self.edge, self.profile, self.on_frame, self.log = edge, Path(profile), on_frame, log
        self.proc: subprocess.Popen | None = None
        self.ws: WebSocket | None = None
        self.next_id = 0
        self.running = False

    def start(self, url: str) -> bool:
        self.profile.mkdir(parents=True, exist_ok=True)
        port_file = self.profile / "DevToolsActivePort"
        try:
            port_file.unlink()
        except OSError:
            pass
        # InPrivate, no sync, no implicit sign-in: the hidden page must never pick up the Windows account (it opened
        # Edge's "we are now syncing" page instead of ours on a signed-in PC)
        self.proc = subprocess.Popen([self.edge, "--headless=new", "--inprivate", "--remote-debugging-port=0",
                                      "--no-first-run", "--no-default-browser-check", "--disable-extensions",
                                      "--disable-sync", "--hide-scrollbars",
                                      "--disable-features=msImplicitSignin,msEdgeSync,EdgeSigninPromo,msSyncConsent",
                                      f"--user-data-dir={self.profile}", f"--window-size={W},{H}", url],
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        end = time.monotonic() + 15
        while time.monotonic() < end and not port_file.is_file():
            time.sleep(0.1)
        try:
            port = 0
            for _ in range(50):                          # Edge may still hold the file open while writing it
                try:
                    port = int(port_file.read_text().split()[0])
                    break
                except (OSError, ValueError, IndexError):
                    time.sleep(0.1)
            import urllib.request
            for _ in range(50):
                pages = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=2).read())
                page = next((p for p in pages if p.get("type") == "page" and p.get("url", "").startswith(url.split("?")[0])),
                            None)                           # our page, never another tab Edge opened by itself
                if page:
                    break
                time.sleep(0.1)
            self.ws = WebSocket(page["webSocketDebuggerUrl"])
        except Exception as e:  # noqa: BLE001 - no Edge / no DevTools: the overlay just stays dark
            self.log(f"Screen: the hidden Edge did not answer ({type(e).__name__}: {e})")
            self.stop()
            return False
        self.running = True
        threading.Thread(target=self._loop, daemon=True).start()
        self.call("Emulation.setDeviceMetricsOverride", width=W, height=H, deviceScaleFactor=1, mobile=False)
        self.call("Page.enable")
        self.call("Page.bringToFront")                  # InPrivate opens it behind a blank tab: no frames until shown
        self.call("Emulation.setFocusEmulationEnabled", enabled=True)
        self.call("Page.startScreencast", format="jpeg", quality=82, maxWidth=W, maxHeight=H, everyNthFrame=1)
        return True

    def call(self, method: str, **params) -> None:
        if not self.ws:
            return
        self.next_id += 1
        try:
            self.ws.send(json.dumps({"id": self.next_id, "method": method, "params": params}))
        except OSError:
            self.running = False

    def _loop(self) -> None:
        while self.running and self.ws:
            try:
                msg = self.ws.recv()
            except (OSError, ConnectionError):
                break
            if msg is None:
                break
            try:
                m = json.loads(msg)
            except ValueError:
                continue
            if m.get("method") == "Page.screencastFrame":
                p = m["params"]
                self.call("Page.screencastFrameAck", sessionId=p["sessionId"])
                meta = p.get("metadata") or {}
                try:
                    self.on_frame(base64.b64decode(p["data"]), int(meta.get("deviceWidth") or W),
                                  int(meta.get("deviceHeight") or H))
                except Exception as e:  # noqa: BLE001 - a bad frame never stops the cast
                    self.log(f"Screen: frame dropped ({type(e).__name__}: {e})")
        self.running = False

    # the core's mouse, in page pixels
    def mouse(self, kind: str, x: float, y: float, button: str = "left") -> None:
        t = {"move": "mouseMoved", "down": "mousePressed", "up": "mouseReleased"}[kind]
        self.call("Input.dispatchMouseEvent", type=t, x=x, y=y, button=button if kind != "move" else "none",
                  clickCount=1 if kind != "move" else 0)

    def wheel(self, x: float, y: float, dy: float) -> None:
        self.call("Input.dispatchMouseEvent", type="mouseWheel", x=x, y=y, deltaX=0, deltaY=dy)

    def text(self, s: str) -> None:
        self.call("Input.insertText", text=s)

    def key(self, name: str) -> None:
        """Backspace / Enter / Tab / Escape / arrows, as a down + up."""
        codes = {"Backspace": 8, "Tab": 9, "Enter": 13, "Escape": 27, "ArrowLeft": 37, "ArrowUp": 38, "ArrowRight": 39,
                 "ArrowDown": 40, "Delete": 46}
        if name not in codes:
            return
        for t in ("keyDown", "keyUp"):
            self.call("Input.dispatchKeyEvent", type=t, key=name, code=name, windowsVirtualKeyCode=codes[name])

    def stop(self) -> None:
        self.running = False
        if self.ws:
            self.ws.close()
            self.ws = None
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = None
