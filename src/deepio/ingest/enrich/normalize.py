from __future__ import annotations

import re
import unicodedata

_CTRL = re.compile(r"[\u0000-\u0008\u000b\u000c\u000e-\u001f\u200b‌‍﻿]")
_SPACES = re.compile(r"[ \t   ]+")


def normalizeText(text: str) -> str:
    text = unicodedata.normalize("NFC", text or "")
    text = _CTRL.sub("", text)
    text = _SPACES.sub(" ", text)
    text = re.sub(r" *\n *", "\n", text)
    return text.strip()


def stripAccents(text: str) -> str:
    s = unicodedata.normalize("NFD", text)
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return s.replace("đ", "d").replace("Đ", "D")
