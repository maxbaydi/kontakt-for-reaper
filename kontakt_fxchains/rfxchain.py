"""REAPER .RfxChain text for one Kontakt VST3 instance.

REAPER stores a VST3 plug-in as a ``<VST ...>`` block whose base64 lines carry three parts:

* header: u32 FX id, u32 0xFEED5EEE, input and output pin maps, then u32 data size, u32 1, u32 0xFFFF;
* data: u32 component state size, u32 1, the component state, u32 0, u32 0 (no controller state);
* trailer: a few bytes REAPER appends (kept from the template as is).

Every 210 bytes of a part become one 280-character line, so each line decodes on its own.
The header and trailer depend on REAPER and the plug-in, not on the instrument: they come from
a template captured once from a real Kontakt instance in REAPER.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import struct
from dataclasses import dataclass
from pathlib import Path

LINE_BYTES = 210
VST3_MAGIC = 0xFEED5EEE
_NAME_FIELD = 4  # <VST "plug-in" "file" 0 "renamed name" id{guid} ""
_TAIL = 12  # data size, 1, 0xFFFF


class TemplateError(Exception):
    """The template or chain text has no usable Kontakt VST3 block."""


def quote_token(value: str) -> str:
    """Quote a value the way REAPER chunk parsers accept it."""
    for quote in ('"', "'", "`"):
        if quote not in value:
            return f"{quote}{value}{quote}"
    return '"' + value.replace('"', "'") + '"'


def _tokens(line: str) -> list[tuple[str, str]]:
    """(raw, value) tokens of a chunk line; quoted values keep their quotes in raw."""
    tokens, i = [], 0
    while i < len(line):
        if line[i] == " ":
            i += 1
            continue
        if line[i] in "\"'`":
            end = line.find(line[i], i + 1)
            end = len(line) if end < 0 else end + 1
            tokens.append((line[i:end], line[i + 1 : end - 1]))
        else:
            end = line.find(" ", i)
            end = len(line) if end < 0 else end
            tokens.append((line[i:end], line[i:end]))
        i = end
    return tokens


def _with_name(fx_line: str, name: str) -> str:
    tokens = [raw for raw, _ in _tokens(fx_line)]
    if len(tokens) <= _NAME_FIELD:
        raise TemplateError(f"неожиданная строка FX: {fx_line}")
    tokens[_NAME_FIELD] = quote_token(name)
    return " ".join(tokens)


def _vst_block(text: str) -> tuple[str, bytes]:
    """The <VST line and the decoded payload of the first VST block in a chunk."""
    lines = [line.strip() for line in text.splitlines()]
    start = next((i for i, line in enumerate(lines) if line.startswith("<VST ")), None)
    if start is None:
        raise TemplateError("в тексте нет блока <VST")
    payload = bytearray()
    for line in lines[start + 1 :]:
        if line == ">":
            break
        try:
            payload += base64.b64decode(line, validate=True)
        except binascii.Error as exc:
            raise TemplateError(f"повреждённая строка base64 в блоке VST: {exc}") from exc
    return lines[start], bytes(payload)


def _split(payload: bytes) -> tuple[bytes, bytes, bytes]:
    """(header, data, trailer) of a decoded REAPER VST3 payload."""
    try:
        magic, inputs = struct.unpack_from("<II", payload, 4)
        if magic != VST3_MAGIC:
            raise TemplateError("блок VST не в формате VST3 REAPER")
        offset = 12 + 8 * inputs
        (outputs,) = struct.unpack_from("<I", payload, offset)
        end = offset + 4 + 8 * outputs + _TAIL
        (size,) = struct.unpack_from("<I", payload, end - _TAIL)
    except struct.error as exc:
        raise TemplateError("блок VST обрезан") from exc
    if end + size > len(payload):
        raise TemplateError("блок VST обрезан")
    return payload[:end], payload[end : end + size], payload[end + size :]


def _encode(part: bytes) -> list[str]:
    return ["  " + base64.b64encode(part[i : i + LINE_BYTES]).decode() for i in range(0, len(part), LINE_BYTES)]


@dataclass(frozen=True)
class Template:
    fx_line: str  # <VST ...> line with an empty name field
    header: bytes  # data size field zeroed
    trailer: bytes

    @classmethod
    def from_track_chunk(cls, chunk: str) -> Template:
        fx_line, payload = _vst_block(chunk)
        header, _, trailer = _split(payload)
        zeroed = bytearray(header)
        struct.pack_into("<I", zeroed, len(zeroed) - _TAIL, 0)
        return cls(_with_name(fx_line, ""), bytes(zeroed), trailer)

    @classmethod
    def load(cls, path: Path) -> Template:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            return cls(raw["fx_line"], base64.b64decode(raw["header"]), base64.b64decode(raw["trailer"]))
        except (OSError, ValueError, KeyError, binascii.Error) as exc:
            raise TemplateError(f"не удалось прочитать шаблон {path}: {exc}") from exc

    def dump(self, path: Path, source: str = "") -> None:
        doc = {
            "format": 1,
            "source": source,
            "fx_line": self.fx_line,
            "header": base64.b64encode(self.header).decode(),
            "trailer": base64.b64encode(self.trailer).decode(),
        }
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def fingerprint(self) -> str:
        digest = hashlib.sha256(self.fx_line.encode() + b"\0" + self.header + b"\0" + self.trailer)
        return digest.hexdigest()[:16]


def build_chain(template: Template, state: bytes, display_name: str) -> str:
    """.RfxChain text: one Kontakt with ``state`` loaded, shown in the FX chain as ``display_name``."""
    data = struct.pack("<II", len(state), 1) + state + struct.pack("<II", 0, 0)
    header = bytearray(template.header)
    struct.pack_into("<I", header, len(header) - _TAIL, len(data))
    lines = ["BYPASS 0 0 0", _with_name(template.fx_line, display_name)]
    for part in (bytes(header), data, template.trailer):
        lines += _encode(part)
    lines += [">", "FLOATPOS 0 0 0 0", "WAK 0 0"]
    return "\n".join(lines) + "\n"


def parse_chain(text: str) -> tuple[str, bytes]:
    """(display name, component state) of the first Kontakt in a chain: the inverse of build_chain."""
    fx_line, payload = _vst_block(text)
    tokens = _tokens(fx_line)
    if len(tokens) <= _NAME_FIELD:
        raise TemplateError(f"неожиданная строка FX: {fx_line}")
    _, data, _ = _split(payload)
    if len(data) < 8:
        raise TemplateError("в блоке VST нет состояния плагина")
    (size,) = struct.unpack_from("<I", data)
    return tokens[_NAME_FIELD][1], data[8 : 8 + size]
