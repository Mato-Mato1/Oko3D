"""Screenshot, Print View and Export View as PDF with a title block."""

from __future__ import annotations

import shutil

import pytest

pytest.importorskip("pytestqt")
from PySide6.QtCore import QRectF, QSettings  # noqa: E402
from PySide6.QtGui import QColor, QImage, QPainter  # noqa: E402

from oko3d.ui.print_view import TitleBlock, paint_page, scale_text  # noqa: E402
from oko3d.utils.settings import Settings  # noqa: E402


def test_scale_text():
    assert scale_text(100.0, 200.0) == "1 : 2"
    assert scale_text(250.0, 100.0) == "2.5 : 1"
    assert scale_text(100.0, 100.0) == "1 : 1"
    assert scale_text(100.0, 1234.5) == "1 : 12.3"
    assert scale_text(100.0, None).startswith("Not to scale")


def test_page_scale_matches_the_drawn_size(qtbot):
    """A 1000 px wide view of 200 mm drawn on paper gives the scale of the drawn width."""
    image = QImage(1000, 500, QImage.Format.Format_RGB32)
    image.fill(QColor("#808080"))
    dpi = 100.0
    page = QRectF(0, 0, 297 / 25.4 * dpi, 210 / 25.4 * dpi)  # A4 landscape
    canvas = QImage(int(page.width()), int(page.height()), QImage.Format.Format_RGB32)
    canvas.fill(QColor("white"))
    painter = QPainter(canvas)
    note = paint_page(painter, page, dpi, image, TitleBlock("part.step", model_width_mm=200.0))
    painter.end()
    # The image is limited by the width: page 297 mm - 2 x 5 mm frame - 2 x 4 mm gap = 279 mm.
    ratio = float(note.split(":")[0])
    assert note.endswith(": 1") and ratio == pytest.approx(279.0 / 200.0, abs=0.006)


@pytest.fixture
def window(qtbot, tmp_path, data_dir):
    from oko3d.ui.main_window import MainWindow

    settings = Settings(QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat))
    w = MainWindow(settings)
    qtbot.addWidget(w)
    w.resize(1100, 750)
    w.show()
    model = tmp_path / "assembly.step"
    shutil.copy(data_dir / "assembly.step", model)
    w.open_files([str(model)])
    qtbot.waitUntil(
        lambda: bool(w.current_tab() and w.current_tab().documents and not w.loader.active), timeout=30000
    )
    qtbot.wait(300)
    return w


def test_capture_backgrounds(window):
    viewer = window.current_tab().viewer
    shown = viewer.capture("view")
    white = viewer.capture("white")
    clear = viewer.capture("transparent")
    assert shown is not None and white is not None and clear is not None
    assert white.pixelColor(2, 2) == QColor(255, 255, 255)
    assert clear.hasAlphaChannel()
    assert clear.pixelColor(2, 2).alpha() == 0  # background left out
    centre = clear.pixelColor(clear.width() // 2, clear.height() // 2)
    assert centre.alpha() == 255  # the model is opaque


def test_export_view_pdf_and_print_to_file(window, tmp_path):
    from PySide6.QtGui import QPageLayout
    from PySide6.QtPrintSupport import QPrinter

    from oko3d.ui.print_view import print_page

    pdf = window.export_view_pdf(tmp_path / "view.pdf")
    assert pdf is not None and pdf.read_bytes().startswith(b"%PDF") and pdf.stat().st_size > 10000
    assert "view.pdf" in window.last_message

    printer = QPrinter(QPrinter.PrinterMode.HighResolution)
    printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
    printer.setOutputFileName(str(tmp_path / "printed.pdf"))
    printer.setPageOrientation(QPageLayout.Orientation.Landscape)
    block = window._title_block(window.current_tab())
    note = print_page(printer, window.current_tab().viewer.capture("white"), block)
    assert (tmp_path / "printed.pdf").stat().st_size > 10000
    assert ":" in note  # orthographic view: a real scale


def test_perspective_view_is_not_to_scale(window):
    tab = window.current_tab()
    window.act_perspective.trigger()
    assert tab.viewer.view_width_mm() is None
    assert window._title_block(tab).model_width_mm is None


def test_screenshot_actions_follow_the_tab(window):
    assert (
        window.act_screenshot.isEnabled() and window.act_print.isEnabled() and window.act_view_pdf.isEnabled()
    )
    window.close_tab(window.tabs.currentIndex())
    assert not window.act_print.isEnabled()
