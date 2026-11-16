import re
import unicodedata

_WS = re.compile(r"\s+")


def nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def normForMatch(text: str) -> str:
    return _WS.sub(" ", nfc(text).lower()).strip()
