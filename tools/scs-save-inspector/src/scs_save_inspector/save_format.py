"""Save-container format detection (SiiN / BSII / ScsC magic bytes).

Pure magic-byte and path classification -- no decoding. Real ATS/ETS2
saves come in three container shapes:

- ``SiiNunit`` -- plaintext SII, human-readable, the only format
  :class:`~scs_save_inspector.inspector.SiiInspector` can parse today.
- ``BSII`` -- binary (tokenized) SII, unencrypted but structurally
  distinct from the plaintext grammar in ``sii_parser.py``.
- ``ScsC`` -- SCS's compressed/encrypted save container.

This module deliberately does not attempt to decode ``BSII`` or ``ScsC``
payloads: the binary token layout and the encryption/compression scheme
are undocumented here and getting either subtly wrong would silently
produce garbage output rather than a clear error. See
``tools/scs-save-inspector/README.md``'s licensing-boundary note --
decoding those formats is future work gated on a verified reference
implementation, not something to guess at.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

PLAINTEXT = "plaintext_sii"
BINARY = "binary_sii"
COMPRESSED = "compressed_sii"
UNKNOWN = "unknown"

_PLAINTEXT_MAGIC = b"SiiNunit"
_BINARY_MAGIC = b"BSII"
_COMPRESSED_MAGIC = b"ScsC"


def detect_format(data: bytes) -> str:
    """Classify a save file's container format from its magic bytes.

    Leading ASCII whitespace is tolerated (real saves don't have any, but
    hand-authored/re-saved plaintext fixtures sometimes do) since BSII/ScsC
    magics can't plausibly start with whitespace anyway.
    """
    stripped = data.lstrip(b" \t\r\n")
    if stripped.startswith(_PLAINTEXT_MAGIC):
        return PLAINTEXT
    if stripped.startswith(_BINARY_MAGIC):
        return BINARY
    if stripped.startswith(_COMPRESSED_MAGIC):
        return COMPRESSED
    return UNKNOWN


class UnsupportedSaveFormatError(ValueError):
    """Raised when a save container isn't the plaintext SiiNunit format.

    Subclasses ``ValueError`` so existing ``except (..., ValueError)``
    callers (e.g. ``companion/save_inspector.py``) keep working unchanged.
    """

    def __init__(self, detected_format: str, path: Optional[str] = None) -> None:
        self.detected_format = detected_format
        self.path = path
        where = f" ({path})" if path else ""
        super().__init__(
            f"Unsupported save container format '{detected_format}'{where}: "
            "only plaintext SiiNunit is currently parseable. BSII (binary) "
            "and ScsC (compressed/encrypted) decoding are not implemented -- "
            "see tools/scs-save-inspector/README.md."
        )


@dataclass(frozen=True)
class SaveSlotClassification:
    """Distinguishes a profile-level ``profile.sii`` from a save-slot's
    ``game.sii`` -- money lives in the latter, never the former."""

    kind: str  # "profile" | "save_slot" | "unknown"
    profile_id: Optional[str]
    slot_id: Optional[str]


def classify_save_path(path: str) -> SaveSlotClassification:
    """Classify a save file path by filename/layout convention.

    Real ATS/ETS2 layout:
      ``profiles/<profile_id>/profile.sii``
      ``profiles/<profile_id>/save/<slot_id>/game.sii``

    This is filename/directory-shape classification only -- it does not
    open or validate the file.
    """
    p = Path(path)
    name = p.name.lower()

    if name == "profile.sii":
        return SaveSlotClassification(kind="profile", profile_id=p.parent.name, slot_id=None)

    if name == "game.sii":
        slot_dir = p.parent
        save_dir = slot_dir.parent
        profile_dir = save_dir.parent
        if save_dir.name.lower() == "save":
            return SaveSlotClassification(
                kind="save_slot", profile_id=profile_dir.name, slot_id=slot_dir.name
            )
        return SaveSlotClassification(kind="save_slot", profile_id=None, slot_id=slot_dir.name)

    return SaveSlotClassification(kind="unknown", profile_id=None, slot_id=None)
