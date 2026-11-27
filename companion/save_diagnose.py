"""Read-only diagnostic for a real ATS save slot.

Answers: which container format is this file, can the economy -> bank ->
money_account chain be resolved, and if not, where does anything
money-related actually live. Built to explain the v0.6.2 failure
"bank:... must contain exactly one money_account; found 0" on a real save.

Never writes anything. Encoded saves are decoded only if scs_tool.exe is
available (same lookup as save_editor_functional); otherwise the report says
so and stops.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .save_editor_functional.parser import Document, SaveEditorError

MAGICS = (
    (b"SiiNunit", "plaintext_sii"),
    (b"BSII", "binary_bsii"),
    (b"ScsC", "encrypted_scsc"),
    (b"3nK", "3nk_scrambled"),
)

_MONEY_RE = re.compile(r"money", re.IGNORECASE)


def detect_format(raw: bytes) -> str:
    probe = raw[3:] if raw.startswith(b"\xef\xbb\xbf") else raw
    for magic, name in MAGICS:
        if probe.startswith(magic):
            return name + ("+bom" if probe is not raw else "")
    return "unknown"


def _text_for(path: Path, raw: bytes, fmt: str, report: dict[str, Any]) -> str | None:
    if fmt == "plaintext_sii":
        return raw.decode("utf-8", errors="replace")
    if fmt == "encrypted_scsc":
        from . import scs_container
        try:
            payload, header = scs_container.decode(raw)
        except scs_container.ScsContainerError as exc:
            report["decode"] = {"attempted": True, "ok": False, "decoder": "scs_container", "error": str(exc)}
            return None
        kind = scs_container.payload_kind(payload)
        report["decode"] = {"attempted": True, "ok": True, "decoder": "scs_container",
                            "payload": kind, "payload_bytes": len(payload),
                            "reencode_identical": scs_container.encode(payload, hmac=header.hmac, iv=header.iv) == raw}
        if kind != "plaintext_sii":
            report["warnings"].append(f"ScsC payload is {kind}; only plaintext payloads are editable.")
            return None
        return payload.decode("utf-8", errors="replace")
    if fmt.endswith("+bom"):
        report["warnings"].append("File starts with a UTF-8 BOM; the save parsers expect 'SiiNunit' at byte 0.")
        return raw[3:].decode("utf-8", errors="replace")
    try:
        from .save_editor_functional.editor import decode_save
        text, decoded_fmt = decode_save(path)
    except Exception as exc:  # scs_tool missing or failed
        report["decode"] = {"attempted": True, "ok": False, "error": str(exc)}
        return None
    report["decode"] = {"attempted": True, "ok": True, "decoder": "scs_tool", "reported_format": decoded_fmt}
    head = text[:64]
    report["decode"]["decoded_head"] = head
    if not text.startswith("SiiNunit"):
        report["warnings"].append("Decoded text does not start with 'SiiNunit'.")
    return text


def diagnose(path: Path, max_money_lines: int = 40) -> dict[str, Any]:
    path = Path(path)
    raw = path.read_bytes()
    fmt = detect_format(raw)
    report: dict[str, Any] = {
        "file": str(path),
        "size_bytes": len(raw),
        "format": fmt,
        "first_bytes_hex": raw[:16].hex(),
        "warnings": [],
    }
    text = _text_for(path, raw, fmt, report)
    if text is None:
        report["verdict"] = "cannot_read_encoded_save"
        report["hint"] = ('Set  uset g_save_format "2"  in Documents\\American Truck Simulator\\config.cfg, '
                          "load the profile, make a new save, and diagnose that one.")
        return report

    lines = text.splitlines()
    report["line_count"] = len(lines)
    report["line_endings"] = "crlf" if "\r\n" in text[:4096] else "lf"

    # Every line mentioning money, with the unit it sits in (cheap scan, no parser).
    current_unit = None
    hits = []
    for i, line in enumerate(lines):
        s = line.strip()
        if s.endswith("{") and ":" in s:
            current_unit = s[:-1].strip()
        if _MONEY_RE.search(line):
            hits.append({"line": i + 1, "unit": current_unit, "text": s[:160]})
            if len(hits) >= max_money_lines:
                break
    report["money_lines"] = hits

    try:
        doc = Document.parse(text)
    except SaveEditorError as exc:
        report["parse"] = {"ok": False, "error": str(exc)}
        report["verdict"] = "parser_rejected_file"
        return report

    report["parse"] = {"ok": True, "units": len(doc.units)}
    economy = doc.find("economy")
    banks = doc.find("bank")
    report["economy_units"] = [u.unit_id for u in economy]
    report["bank_units"] = [u.unit_id for u in banks]
    if len(economy) == 1:
        ref = economy[0].first("bank")
        report["economy_bank_ref"] = ref.value if ref else None
    for bank in banks[:3]:
        report.setdefault("bank_fields", {})[bank.unit_id] = sorted(bank.fields.keys())

    try:
        bank, field = doc.money_account()
        report["money_account"] = {"bank": bank.unit_id, "value": field.value, "line": field.line + 1}
        report["verdict"] = "ok"
    except SaveEditorError as exc:
        report["money_account"] = None
        report["resolution_error"] = str(exc)
        report["verdict"] = "money_account_not_resolved"
    return report


def diagnose_info(path: Path) -> dict[str, Any]:
    """info.sii holds the value shown in the load-game list (info_money_account)."""
    raw = Path(path).read_bytes()
    fmt = detect_format(raw)
    out: dict[str, Any] = {"file": str(path), "format": fmt}
    if fmt != "plaintext_sii":
        out["info_money_account"] = None
        return out
    for line in raw.decode("utf-8", errors="replace").splitlines():
        s = line.strip()
        if s.startswith("info_money_account:"):
            out["info_money_account"] = s.split(":", 1)[1].strip()
            break
    else:
        out["info_money_account"] = None
    return out
