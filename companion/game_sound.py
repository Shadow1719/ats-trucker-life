"""2026-11-10 (refactor, out of host.py): the app's lines and sounds through the game's 3D sound (RULES 4.9), one place
each. AppHost mixes it in; the announcer's sink is bound to _game_sound_sink."""
from __future__ import annotations

from pathlib import Path

from . import probe_dashboard


class GameSoundMixin:
    # 2026-11-09 (the maintainer: "toate sunetele trebuie sa fie 3d, dar MONO ... se aud unidirectional"; the microwave "se aude
    # si de afara"): the app's lines and sounds through the game's sound, each from one place (head-relative, z forward)
    SOUND_PLACES = {"driver": (0.0, -0.12, 0.12), "dash": (0.30, -0.35, 0.70), "phone": (-0.15, -0.45, 0.35),
                    "cb": (0.30, 0.35, 0.45)}
    CAB_DEVICES = ("dash", "cb")                          # in the cab: not heard on foot outside (the cab is closed)

    def _game_sound_sink(self, data: bytes, kind: str):
        import io
        import wave
        if not probe_dashboard.state.get("connected") or not data:
            return None
        if kind in self.CAB_DEVICES and getattr(self, "_walking", False):
            return 0.0                                     # silent, but done (the queue goes on)
        try:
            with wave.open(io.BytesIO(data)) as w:
                secs = w.getnframes() / float(w.getframerate())
        except (wave.Error, EOFError, ZeroDivisionError):
            return None
        folder = Path(self.data_dir) / "snd_tmp"
        folder.mkdir(parents=True, exist_ok=True)
        self._snd_tmp_i = (getattr(self, "_snd_tmp_i", 0) + 1) % 24
        f = folder / f"s{self._snd_tmp_i:02d}.wav"
        try:
            f.write_bytes(data)
        except OSError:
            return None
        x, y, z = self.SOUND_PLACES.get(kind, self.SOUND_PLACES["driver"])
        if not probe_dashboard.send_command(f"SND play {x:.2f} {y:.2f} {z:.2f} 1.00 {f}"):
            return None
        return secs
