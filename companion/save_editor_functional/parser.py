from __future__ import annotations

from dataclasses import dataclass
import re


class SaveEditorError(ValueError):
    pass


@dataclass(frozen=True)
class Field:
    name: str
    value: str
    line: int


@dataclass
class Unit:
    unit_type: str
    unit_id: str
    start: int
    end: int
    fields: dict[str, list[Field]]

    def first(self, name: str) -> Field | None:
        values = self.fields.get(name, [])
        return values[0] if values else None


@dataclass
class Document:
    lines: list[str]
    units: list[Unit]

    @classmethod
    def parse(cls, text: str) -> "Document":
        if not text.startswith("SiiNunit"):
            raise SaveEditorError("Decoded input is not SiiNunit text.")

        lines = text.splitlines()
        units: list[Unit] = []
        i = 0
        while i < len(lines):
            header = _header(lines[i])
            if header is None:
                i += 1
                continue

            unit_type, unit_id = header
            start = i
            depth = 1
            fields: dict[str, list[Field]] = {}
            i += 1

            while i < len(lines) and depth:
                line = lines[i]
                if depth == 1:
                    item = _field(line)
                    if item:
                        name, value = item
                        fields.setdefault(name, []).append(Field(name, value, i))
                depth += _brace_delta(line)
                i += 1

            if depth != 0:
                raise SaveEditorError(f"Unbalanced SiiN unit {unit_type}:{unit_id}")
            units.append(Unit(unit_type, unit_id, start, i - 1, fields))

        return cls(lines, units)

    def find(self, unit_type: str, unit_id: str | None = None) -> list[Unit]:
        return [
            u for u in self.units
            if u.unit_type == unit_type
            and (unit_id is None or u.unit_id == _strip(unit_id))
        ]

    def one(self, unit_type: str, unit_id: str | None = None) -> Unit:
        found = self.find(unit_type, unit_id)
        if len(found) != 1:
            target = f"{unit_type}:{unit_id}" if unit_id else unit_type
            raise SaveEditorError(
                f"Expected exactly one unit {target}; found {len(found)}."
            )
        return found[0]

    def bank(self) -> Unit:
        economy = self.one("economy")
        ref = economy.first("bank")
        if ref is None:
            raise SaveEditorError("economy block has no bank reference.")
        bank_id = _strip(ref.value)
        if bank_id == "null":
            raise SaveEditorError("economy.bank is null.")
        return self.one("bank", bank_id)

    def money_account(self) -> tuple[Unit, Field]:
        bank = self.bank()
        fields = bank.fields.get("money_account", [])
        if len(fields) != 1:
            raise SaveEditorError(
                f"bank:{bank.unit_id} must contain exactly one money_account; "
                f"found {len(fields)}."
            )
        field = fields[0]
        try:
            value = int(field.value, 10)
        except ValueError as exc:
            raise SaveEditorError(
                f"bank:{bank.unit_id} money_account is not Int64 text."
            ) from exc
        if not -(2**63) <= value <= 2**63 - 1:
            raise SaveEditorError("money_account is outside Int64 range.")
        return bank, field

    def replace_money_account(self, value: int) -> tuple[int, int]:
        if not 0 <= value <= 2**63 - 1:
            raise SaveEditorError("money_account must be non-negative Int64.")
        bank, field = self.money_account()
        old = int(field.value)
        line = self.lines[field.line]
        match = re.match(r"^(\s*money_account\s*:\s*)[^\r\n]*$", line)
        if not match:
            raise SaveEditorError(
                f"Cannot safely rewrite money_account line {field.line + 1}."
            )
        self.lines[field.line] = match.group(1) + str(value)
        return old, value

    def set_money_account(self, value: int) -> tuple[int, int]:
        """The name editor.py (set-money) and the tests use."""
        return self.replace_money_account(value)

    def text(self, trailing_newline: bool) -> str:
        result = "\n".join(self.lines)
        return result + ("\n" if trailing_newline else "")


def _header(line: str) -> tuple[str, str] | None:
    s = line.strip()
    if not s.endswith("{") or ":" not in s:
        return None
    left, right = s[:-1].split(":", 1)
    unit_type = left.strip()
    unit_id = _strip(right.strip())
    if not unit_type or not unit_id:
        return None
    if not (unit_type[0].isalpha() or unit_type[0] == "_"):
        return None
    return unit_type, unit_id


def _field(line: str) -> tuple[str, str] | None:
    s = line.strip()
    if not s or s.startswith("//") or ":" not in s:
        return None
    name, value = s.split(":", 1)
    name = name.strip()
    if not name or not all(c.isalnum() or c in "_[]" for c in name):
        return None
    return name, value.strip()


def _brace_delta(line: str) -> int:
    quoted = False
    escaped = False
    delta = 0
    for c in line:
        if escaped:
            escaped = False
            continue
        if c == "\\" and quoted:
            escaped = True
        elif c == '"':
            quoted = not quoted
        elif not quoted:
            delta += (c == "{") - (c == "}")
    return delta


def _strip(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
        return value[1:-1].replace('\\"', '"')
    return value
