from pathlib import Path

from .hashing import sha256File

ABBR = {"heading": "h", "paragraph": "par", "listItem": "li", "table": "tbl", "chart": "chart", "figure": "fig"}


def docIdFor(path: str | Path) -> str:
    return "d" + sha256File(path)[:10]


def elementId(docId: str, elementType: str, n: int, *, page: int | None = None,
               block: int | None = None, line: int | None = None) -> str:
    if page is not None:
        loc = f"p{page}"
    elif block is not None:
        loc = f"b{block}"
    elif line is not None:
        loc = f"l{line}"
    else:
        loc = "x"
    return f"{docId}_{loc}_{ABBR.get(elementType, elementType)}{n}"


def cellId(tableElementId: str, row: int, col: int) -> str:
    return f"{tableElementId}_r{row}c{col}"
