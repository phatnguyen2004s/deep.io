from __future__ import annotations

import html
import re

from latex2mathml.converter import convert as latexToMathml
from markdown_it import MarkdownIt

_md = (MarkdownIt("commonmark", {"html": False, "breaks": True, "typographer": False})
       .enable(["table", "strikethrough"])
       .disable(["image", "link", "autolink", "html_inline", "html_block"]))

_MATH = re.compile(
    r"\$\$(?P<b1>.+?)\$\$"
    r"|\\\[(?P<b2>.+?)\\\]"
    r"|\\\((?P<i1>.+?)\\\)"
    r"|(?<![\\$\w])\$(?P<i2>[^\s$](?:[^$\n]*?[^\s$])?)\$(?!\w)",
    re.DOTALL,
)
_PH = "{}"
_PH_RE = re.compile("(\\d+)")


def _mathml(tex: str, block: bool) -> str:
    tex = tex.strip()
    try:
        out = latexToMathml(tex, display="block" if block else "inline")
    except Exception:
        out = f"<code>{html.escape(tex)}</code>"
    return f'<span class="mathBlock">{out}</span>' if block else out


def renderAnswer(text: str) -> str:
    maths: list[str] = []

    def keep(m: re.Match) -> str:
        block = m.group("b1") is not None or m.group("b2") is not None
        lineStart = m.string.rfind("\n", 0, m.start()) + 1
        if block and m.string[lineStart:m.start()].lstrip().startswith("|"):
            block = False
        tex = m.group("b1") or m.group("b2") or m.group("i1") or m.group("i2") or ""
        maths.append(_mathml(tex, block))
        token = _PH.format(len(maths) - 1)
        return f"\n\n{token}\n\n" if block else token

    src = _MATH.sub(keep, text or "")
    out = _md.render(src).strip()
    out = re.sub(r"<p>\s*(\d+)\s*</p>",
                 lambda m: m.group(1) if 'class="mathBlock"' in maths[int(m.group(1)[1:-1])] else m.group(0), out)
    out = _PH_RE.sub(lambda m: maths[int(m.group(1))], out)
    out = out.replace("<table>", '<div class="tblWrap"><table>').replace("</table>", "</table></div>")
    return out or "<p></p>"
