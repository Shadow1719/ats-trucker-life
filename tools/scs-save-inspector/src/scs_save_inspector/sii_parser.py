"""Small, tolerant SII unit parser for read-only inspection.

This is intentionally an inspection parser rather than a save editor. It
preserves unit headers and raw attribute lines so later definition-specific
parsers can be added without changing the basic resolver.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Iterable

_UNIT_RE = re.compile(r'^\s*([A-Za-z_][A-Za-z0-9_]*)\s*:\s*(\S+)\s*\{\s*$')
_ATTR_RE = re.compile(r'^\s*([A-Za-z_][A-Za-z0-9_]*(?:\[[0-9]+\])?)\s*:\s*(.*?)\s*$')


@dataclass(frozen=True)
class SiiUnit:
    unit_type: str
    unit_id: str
    start_line: int
    end_line: int
    body: tuple[str, ...] = field(default_factory=tuple)

    def attributes(self) -> list[tuple[str, str]]:
        result: list[tuple[str, str]] = []
        for line in self.body:
            stripped = line.strip()
            if not stripped or stripped.startswith('//'):
                continue
            match = _ATTR_RE.match(line)
            if not match:
                continue
            key, value = match.groups()
            if key == '}':
                continue
            result.append((key, value))
        return result

    def values(self, key: str) -> list[str]:
        return [value for attr, value in self.attributes() if attr == key]

    def indexed_values(self, prefix: str) -> list[tuple[int, str]]:
        result: list[tuple[int, str]] = []
        pattern = re.compile(rf'^{re.escape(prefix)}\[([0-9]+)\]$')
        for key, value in self.attributes():
            match = pattern.match(key)
            if match:
                result.append((int(match.group(1)), value))
        return sorted(result)


def _strip_quotes(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
        return value[1:-1].replace('\\"', '"')
    return value


def parse_units(lines: Iterable[str]) -> list[SiiUnit]:
    source = list(lines)
    units: list[SiiUnit] = []
    i = 0

    while i < len(source):
        match = _UNIT_RE.match(source[i])
        if not match:
            i += 1
            continue

        unit_type, raw_id = match.groups()
        unit_id = _strip_quotes(raw_id)
        start = i
        depth = 1
        body: list[str] = []
        i += 1

        while i < len(source) and depth:
            line = source[i]
            open_count = line.count('{')
            close_count = line.count('}')
            next_depth = depth + open_count - close_count

            if depth > 0 and next_depth >= 0:
                if not (depth == 1 and line.strip() == '}'):
                    body.append(line)
            depth = next_depth
            i += 1

        if depth != 0:
            raise ValueError(
                f"Unbalanced unit {unit_type}:{unit_id} starting at line {start + 1}"
            )

        units.append(
            SiiUnit(
                unit_type=unit_type,
                unit_id=unit_id,
                start_line=start + 1,
                end_line=i,
                body=tuple(body),
            )
        )

    return units


def parse_text(text: str) -> list[SiiUnit]:
    return parse_units(text.splitlines())


def read_text(path: str, encoding: str = "utf-8") -> str:
    with open(path, "r", encoding=encoding, errors="strict") as handle:
        return handle.read()
