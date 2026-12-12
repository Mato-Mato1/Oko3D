"""Simple self-contained HTML reports (used by the similarity check).

The report is plain data (title, paragraphs, tables and images), already
translated by the caller. :func:`report_html` turns it into HTML that both web
browsers and Qt's rich-text engine (used for the PDF) display well: tables
instead of modern CSS layout, inline styles only.
"""

from __future__ import annotations

import base64
import html
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional


@dataclass
class ReportImage:
    """A picture in the report: PNG bytes and a caption."""

    png: bytes
    caption: str = ""


@dataclass
class ReportTable:
    """A table: optional header row and rows of cells (plain text).

    Attributes:
        highlight: Row indices drawn with a coloured background.
    """

    title: str
    rows: list[list[str]]
    header: Optional[list[str]] = None
    highlight: set[int] = field(default_factory=set)


@dataclass
class Report:
    """Contents of a report."""

    title: str
    subtitle: str = ""
    score: str = ""
    score_caption: str = ""
    score_color: str = "#3CCB7F"
    paragraphs: list[str] = field(default_factory=list)
    tables: list[ReportTable] = field(default_factory=list)
    images: list[ReportImage] = field(default_factory=list)
    legend: list[tuple[str, str]] = field(default_factory=list)  # (colour, text)
    footer: str = ""


def _e(text: str) -> str:
    return html.escape(str(text))


def report_html(report: Report, image_source: Optional[Callable[[int, ReportImage], str]] = None) -> str:
    """The report as an HTML document.

    ``image_source(index, image)`` gives the ``src`` of each picture; by default the
    PNG is embedded (``data:`` URL) so the file is self-contained.
    """
    if image_source is None:

        def image_source(_index: int, image: ReportImage) -> str:
            return "data:image/png;base64," + base64.b64encode(image.png).decode("ascii")

    font = "font-family: 'Segoe UI', 'Helvetica Neue', Arial, sans-serif;"
    out = [
        "<!DOCTYPE html>",
        '<html><head><meta charset="utf-8">',
        f"<title>{_e(report.title)}</title>",
        "</head>",
        f'<body style="{font} color:#1A1D24; background:#FFFFFF; margin:24px; font-size:10pt;">',
        f'<h1 style="font-size:18pt; font-weight:600; margin:0 0 4px 0;">{_e(report.title)}</h1>',
    ]
    if report.subtitle:
        out.append(f'<p style="color:#6B7280; margin:0 0 16px 0;">{_e(report.subtitle)}</p>')
    if report.score:
        out.append(
            '<table cellpadding="12" cellspacing="0" style="margin:8px 0 16px 0; border:1px solid #E3E6EC;">'
            f'<tr><td style="font-size:26pt; font-weight:600; color:{_e(report.score_color)};">'
            f"{_e(report.score)}</td>"
            f'<td style="color:#1A1D24;">{_e(report.score_caption)}</td></tr></table>'
        )
    for text in report.paragraphs:
        out.append(f'<p style="margin:0 0 8px 0;">{_e(text)}</p>')
    if report.images:
        out.append('<table cellpadding="6" cellspacing="0" style="margin:12px 0;"><tr>')
        for index, image in enumerate(report.images):
            out.append(
                '<td valign="top" align="center">'
                f'<img src="{_e(image_source(index, image))}" width="340" style="border:1px solid #E3E6EC;">'
                f'<br><span style="color:#6B7280; font-size:9pt;">{_e(image.caption)}</span></td>'
            )
            if index % 2 == 1 and index + 1 < len(report.images):
                out.append("</tr><tr>")
        out.append("</tr></table>")
    if report.legend:
        out.append('<table cellpadding="3" cellspacing="0" style="margin:0 0 12px 0;"><tr>')
        for color, text in report.legend:
            out.append(
                f'<td style="background:{_e(color)}; width:18px;">&nbsp;</td>'
                f'<td style="padding-right:14px; font-size:9pt;">{_e(text)}</td>'
            )
        out.append("</tr></table>")
    for table in report.tables:
        out.append(
            f'<h2 style="font-size:12pt; font-weight:600; margin:18px 0 6px 0;">{_e(table.title)}</h2>'
        )
        out.append('<table cellpadding="5" cellspacing="0" width="100%" style="border-collapse:collapse;">')
        if table.header:
            out.append("<tr>")
            for i, cell in enumerate(table.header):
                align = "left" if i == 0 else "right"
                out.append(
                    f'<th align="{align}" style="border-bottom:1px solid #9AA1B2; color:#6B7280; '
                    f'font-weight:600;">{_e(cell)}</th>'
                )
            out.append("</tr>")
        for r, row in enumerate(table.rows):
            bg = ' style="background:#FDECEC;"' if r in table.highlight else ""
            out.append(f"<tr{bg}>")
            for i, cell in enumerate(row):
                align = "left" if i == 0 else "right"
                out.append(f'<td align="{align}" style="border-bottom:1px solid #E3E6EC;">{_e(cell)}</td>')
            out.append("</tr>")
        out.append("</table>")
    if report.footer:
        out.append(f'<p style="color:#6B7280; font-size:8pt; margin-top:24px;">{_e(report.footer)}</p>')
    out.append("</body></html>")
    return "\n".join(out)


def write_html(report: Report, path: Path) -> None:
    """Save the report as a self-contained HTML file."""
    Path(path).write_text(report_html(report), encoding="utf-8")
