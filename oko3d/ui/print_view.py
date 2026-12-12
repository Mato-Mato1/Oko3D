"""Printing the current view, exporting it as PDF and saving screenshots.

A printed page shows the view (rendered on a white background) inside a thin frame,
with a simple title block in the lower right corner: title, file, date, scale note,
units and the program that made it. The same page layout is used for the printer
and for PDF files.

Scale note: in an orthographic view, every millimetre of the model has the same
size on paper, so the page states the scale (e.g. "1 : 2.5"). In a perspective view,
far parts are drawn smaller than near ones, so the page says it is not to scale.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QCoreApplication, QMarginsF, QRectF, QSizeF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QImage,
    QPageLayout,
    QPageSize,
    QPainter,
    QPdfWriter,
    QPen,
)

from oko3d.app_info import APP_NAME, APP_VERSION

MM_PER_INCH = 25.4
MARGIN_MM = 10.0
BLOCK_WIDTH_MM = 180.0
BLOCK_ROWS_MM = (10.0, 7.5, 7.5)  # title row, then two rows of fields
GAP_MM = 4.0
LINE_MM = 0.25
PDF_DPI = 300


def _round_significant(value: float, digits: int = 3) -> str:
    """``2.4731`` → ``"2.47"``, ``120.4`` → ``"120"`` (no trailing zeros)."""
    if value <= 0 or not math.isfinite(value):
        return "?"
    decimals = max(0, digits - 1 - int(math.floor(math.log10(value))))
    return f"{value:.{decimals}f}".rstrip("0").rstrip(".") if decimals else f"{value:.0f}"


def scale_text(paper_mm: float, model_mm: Optional[float]) -> str:
    """Scale note for a view ``model_mm`` wide that is printed ``paper_mm`` wide.

    ``model_mm`` is None for a perspective view.
    """
    if not model_mm or model_mm <= 0 or paper_mm <= 0:
        return QCoreApplication.translate("print", "Not to scale (perspective view)")
    ratio = paper_mm / model_mm
    if ratio >= 1.0:
        return f"{_round_significant(ratio)} : 1"
    return f"1 : {_round_significant(1.0 / ratio)}"


@dataclass
class TitleBlock:
    """What the title block of a printed view says."""

    title: str
    file: str = ""
    units: str = "mm"
    model_width_mm: Optional[float] = None  # width of the view in the model; None = perspective
    date: str = field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d %H:%M"))
    program: str = f"{APP_NAME} {APP_VERSION}"


def paint_page(painter: QPainter, page: QRectF, dpi: float, image: QImage, block: TitleBlock) -> str:
    """Draw one page: frame, view image and title block. Returns the scale note used.

    ``page`` is the printable area in device pixels and ``dpi`` the device resolution.
    """
    px = dpi / MM_PER_INCH  # device pixels per millimetre

    def mm(value: float) -> float:
        return value * px

    frame = page.adjusted(mm(MARGIN_MM / 2), mm(MARGIN_MM / 2), -mm(MARGIN_MM / 2), -mm(MARGIN_MM / 2))
    pen = QPen(QColor("#1a1d24"))
    pen.setWidthF(max(1.0, mm(LINE_MM)))
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRect(frame)

    block_height = mm(sum(BLOCK_ROWS_MM))
    block_width = min(mm(BLOCK_WIDTH_MM), frame.width())
    block_rect = QRectF(frame.right() - block_width, frame.bottom() - block_height, block_width, block_height)

    # The view, as large as possible above the title block, keeping its proportions.
    area = QRectF(frame.left(), frame.top(), frame.width(), frame.height() - block_height).adjusted(
        mm(GAP_MM), mm(GAP_MM), -mm(GAP_MM), -mm(GAP_MM)
    )
    note = scale_text(0.0, block.model_width_mm)
    if not image.isNull() and area.width() > 0 and area.height() > 0:
        size = QSizeF(image.width(), image.height()).scaled(area.size(), Qt.AspectRatioMode.KeepAspectRatio)
        target = QRectF(
            area.left() + (area.width() - size.width()) / 2,
            area.top() + (area.height() - size.height()) / 2,
            size.width(),
            size.height(),
        )
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.drawImage(target, image)
        note = scale_text(target.width() / px, block.model_width_mm)

    _paint_title_block(painter, block_rect, px, block, note)
    return note


def _paint_title_block(painter: QPainter, rect: QRectF, px: float, block: TitleBlock, note: str) -> None:
    """The grid of fields in the lower right corner."""
    painter.fillRect(rect, QColor("#ffffff"))
    painter.drawRect(rect)
    rows = [px * h for h in BLOCK_ROWS_MM]
    y1 = rect.top() + rows[0]
    y2 = y1 + rows[1]
    half = rect.left() + rect.width() * 0.5
    painter.drawLine(rect.left(), y1, rect.right(), y1)
    painter.drawLine(rect.left(), y2, rect.right(), y2)
    painter.drawLine(half, y1, half, rect.bottom())
    quarter = rect.left() + rect.width() * 0.75
    painter.drawLine(quarter, y2, quarter, rect.bottom())

    cells = [
        (
            QRectF(rect.left(), rect.top(), rect.width(), rows[0]),
            QCoreApplication.translate("print", "Title"),
            block.title,
            True,
        ),
        (
            QRectF(rect.left(), y1, half - rect.left(), rows[1]),
            QCoreApplication.translate("print", "File"),
            block.file,
            False,
        ),
        (
            QRectF(half, y1, rect.right() - half, rows[1]),
            QCoreApplication.translate("print", "Scale"),
            note,
            False,
        ),
        (
            QRectF(rect.left(), y2, half - rect.left(), rows[2]),
            QCoreApplication.translate("print", "Created with"),
            block.program,
            False,
        ),
        (
            QRectF(half, y2, quarter - half, rows[2]),
            QCoreApplication.translate("print", "Date"),
            block.date,
            False,
        ),
        (
            QRectF(quarter, y2, rect.right() - quarter, rows[2]),
            QCoreApplication.translate("print", "Units"),
            block.units,
            False,
        ),
    ]
    for cell, label, value, big in cells:
        _paint_cell(painter, cell, px, label, value, big)


def _paint_cell(painter: QPainter, cell: QRectF, px: float, label: str, value: str, big: bool) -> None:
    pad = 1.2 * px
    inner = cell.adjusted(pad, pad * 0.6, -pad, -pad * 0.4)
    small = QFont()
    small.setPixelSize(max(1, round(2.0 * px)))
    painter.setFont(small)
    painter.setPen(QColor("#6b7280"))
    small_height = QFontMetricsF(small).height()
    painter.drawText(
        QRectF(inner.left(), inner.top(), inner.width(), small_height), Qt.AlignmentFlag.AlignLeft, label
    )
    font = QFont()
    font.setPixelSize(max(1, round((4.2 if big else 2.9) * px)))
    font.setBold(big)
    painter.setFont(font)
    painter.setPen(QColor("#1a1d24"))
    metrics = QFontMetricsF(font)
    text = metrics.elidedText(value, Qt.TextElideMode.ElideMiddle, inner.width())
    value_rect = QRectF(
        inner.left(), inner.top() + small_height, inner.width(), inner.height() - small_height
    )
    painter.drawText(value_rect, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), text)
    pen = QPen(QColor("#1a1d24"))
    pen.setWidthF(max(1.0, LINE_MM * px))
    painter.setPen(pen)


def a4_landscape() -> QPageLayout:
    """A4 landscape with no margins (the page draws its own margin)."""
    return QPageLayout(
        QPageSize(QPageSize.PageSizeId.A4), QPageLayout.Orientation.Landscape, QMarginsF(0, 0, 0, 0)
    )


def write_pdf(path: Path, image: QImage, block: TitleBlock, layout: Optional[QPageLayout] = None) -> str:
    """Write the page as a PDF file. Returns the scale note."""
    writer = QPdfWriter(str(path))
    writer.setResolution(PDF_DPI)
    writer.setPageLayout(layout or a4_landscape())
    writer.setTitle(block.title)
    writer.setCreator(block.program)
    painter = QPainter(writer)
    try:
        page = QRectF(writer.pageLayout().paintRectPixels(PDF_DPI))
        page.moveTo(0, 0)
        return paint_page(painter, page, PDF_DPI, image, block)
    finally:
        painter.end()


def print_page(printer, image: QImage, block: TitleBlock) -> str:
    """Print the page on a configured ``QPrinter``. Returns the scale note."""
    painter = QPainter(printer)
    try:
        dpi = printer.resolution()
        page = QRectF(printer.pageLayout().paintRectPixels(dpi))
        page.moveTo(0, 0)
        return paint_page(painter, page, dpi, image, block)
    finally:
        painter.end()
