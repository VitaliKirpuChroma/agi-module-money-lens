"""Text from a bank file's bytes: a BOM wins (UTF-8 or UTF-16), then strict
UTF-8, then Windows-1252, then Latin-1 (which reads any byte)."""

import codecs
from typing import Tuple


def decode(data: bytes) -> Tuple[str, str]:
    if data.startswith(codecs.BOM_UTF8):
        return data[3:].decode("utf-8", "replace"), "utf-8-sig"
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return data.decode("utf-16", "replace"), "utf-16"
    try:
        return data.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        pass
    try:
        return data.decode("cp1252"), "cp1252"
    except UnicodeDecodeError:
        return data.decode("latin-1"), "latin-1"
