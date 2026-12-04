"""Kleines, sicheres Textformat für Wissensartikel (kein freies HTML).

  # Überschrift   ## Unterüberschrift   - Liste   1. Nummerierte Liste
  ``` Codeblock ```   `Code`   **fett**   [Text](https://link)
"""
import re

from markupsafe import Markup, escape

_CODE = re.compile(r"`([^`\n]+)`")
_BOLD = re.compile(r"\*\*(.+?)\*\*")
_LINK = re.compile(r"\[([^\]\n]+)\]\((https?://[^\s)]+)\)")
_UL = re.compile(r"^\s*[-*]\s+(.*)$")
_OL = re.compile(r"^\s*\d+[.)]\s+(.*)$")
_H = re.compile(r"^(#{1,3})\s+(.*)$")


def _inline(text):
    s = str(escape(text))
    codes = []

    def keep(m):
        codes.append("<code>%s</code>" % m.group(1))
        return "\x00%d\x00" % (len(codes) - 1)

    s = _CODE.sub(keep, s)
    s = _BOLD.sub(r"<strong>\1</strong>", s)
    s = _LINK.sub(r'<a href="\2" rel="noopener noreferrer nofollow" target="_blank">\1</a>', s)
    return re.sub("\x00(\\d+)\x00", lambda m: codes[int(m.group(1))], s)


def render(text):
    out, para, items, kind, code = [], [], [], None, None

    def flush():
        nonlocal para, items, kind
        if para:
            out.append("<p>%s</p>" % "<br>".join(_inline(x) for x in para))
        if items:
            out.append("<%s>%s</%s>" % (kind, "".join("<li>%s</li>" % _inline(x) for x in items), kind))
        para, items, kind = [], [], None

    for line in (text or "").replace("\r\n", "\n").split("\n"):
        if code is not None:
            if line.strip().startswith("```"):
                out.append("<pre><code>%s</code></pre>" % escape("\n".join(code)))
                code = None
            else:
                code.append(line)
            continue
        if line.strip().startswith("```"):
            flush()
            code = []
            continue
        if not line.strip():
            flush()
            continue
        h, ul, ol = _H.match(line), _UL.match(line), _OL.match(line)
        if h:
            flush()
            level = len(h.group(1)) + 1
            out.append("<h%d>%s</h%d>" % (level, _inline(h.group(2)), level))
        elif ul or ol:
            want = "ul" if ul else "ol"
            if kind != want:
                flush()
                kind = want
            items.append((ul or ol).group(1))
        else:
            if items:
                flush()
            para.append(line)
    if code is not None:
        out.append("<pre><code>%s</code></pre>" % escape("\n".join(code)))
    flush()
    return Markup("".join(out))
