"""Guidance text: a small Markdown subset rendered to safe HTML (§4 Rich text).

Supported: **bold**, *italic*, lines starting with "- " as bullets, and line breaks.
Everything is HTML-escaped first, so raw HTML can never reach a browser.
"""
from __future__ import annotations

import html
import re


def _inline(s: str) -> str:
    s = html.escape(s, quote=True)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<!\*)\*(?!\s)(.+?)(?<!\s)\*(?!\*)", r"<em>\1</em>", s)
    return s


def render(md: str | None) -> str:
    if not md:
        return ""
    out: list[str] = []
    in_list = False
    para: list[str] = []

    def flush_para():
        if para:
            out.append("<p>" + "<br>".join(para) + "</p>")
            para.clear()

    for line in md.replace("\r\n", "\n").split("\n"):
        m = re.match(r"^\s*[-•]\s+(.*)$", line)
        if m:
            flush_para()
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{_inline(m.group(1))}</li>")
            continue
        if in_list:
            out.append("</ul>")
            in_list = False
        if line.strip():
            para.append(_inline(line.strip()))
        else:
            flush_para()
    flush_para()
    if in_list:
        out.append("</ul>")
    return "".join(out)
