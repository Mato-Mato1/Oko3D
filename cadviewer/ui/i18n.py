"""Language support: loads the Qt translation files and translates core messages.

Translations live in ``cadviewer/resources/translations`` as Qt ``.ts`` sources and
compiled ``.qm`` files (see the README for how to update them). Qt's own texts
(standard buttons, colour and file dialogs) come from Qt's translation files.
"""

from __future__ import annotations

import logging
from typing import Any

from PySide6.QtCore import QCoreApplication, QLibraryInfo, QLocale, QTranslator

from cadviewer.core.i18n import CONTEXT, QT_TRANSLATE_NOOP, Text
from cadviewer.core.model import NodeKind
from cadviewer.utils.paths import package_resources

log = logging.getLogger(__name__)

#: Languages offered in the settings: (code, name in that language).
LANGUAGES: list[tuple[str, str]] = [("en", "English"), ("de", "Deutsch"), ("sl", "Slovenščina")]

_installed: list[QTranslator] = []
_current = "en"

KIND_NAMES = {
    NodeKind.ASSEMBLY: QT_TRANSLATE_NOOP("NodeKind", "Assembly"),
    NodeKind.PART: QT_TRANSLATE_NOOP("NodeKind", "Part"),
    NodeKind.BODY: QT_TRANSLATE_NOOP("NodeKind", "Body"),
    NodeKind.LAYER: QT_TRANSLATE_NOOP("NodeKind", "Layer"),
}


def resolve_language(setting: str) -> str:
    """Language code for a setting value ("system" picks the system language if offered)."""
    codes = [code for code, _ in LANGUAGES]
    if setting in codes:
        return setting
    system = QLocale.system().name().split("_")[0]
    return system if system in codes else "en"


def current_language() -> str:
    """Code of the language in use."""
    return _current


def install_translators(app: QCoreApplication, setting: str) -> str:
    """Load the translations for ``setting`` ("system", "en", "de", "sl"). Returns the code."""
    global _current
    for translator in _installed:
        app.removeTranslator(translator)
    _installed.clear()
    code = resolve_language(setting)
    _current = code
    if code == "en":
        return code
    folder = package_resources() / "translations"
    own = QTranslator(app)
    if own.load(f"cadviewer_{code}", str(folder)):
        app.installTranslator(own)
        _installed.append(own)
    else:
        log.warning("Translation file for %s not found in %s", code, folder)
    qt_dir = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    for name in ("qtbase", "qt"):  # Qt's own texts; "qt" is the older all-in-one file
        qt = QTranslator(app)
        if qt.load(f"{name}_{code}", qt_dir):
            app.installTranslator(qt)
            _installed.append(qt)
            break
    return code


def tr_core(value: Any) -> str:
    """Translate a message from the core (a :class:`Text`); other values are returned as text."""
    if isinstance(value, Text):
        template = QCoreApplication.translate(CONTEXT, value.template)
        try:
            return template.format(**value.params)
        except (KeyError, IndexError, ValueError):  # broken translation: fall back to English
            return str(value)
    return "" if value is None else str(value)


def translate(context: str, text: str) -> str:
    """Translate a text that was marked with ``QT_TRANSLATE_NOOP(context, text)``."""
    return QCoreApplication.translate(context, text)


def kind_name(kind: NodeKind) -> str:
    """Translated name of a node kind (assembly, part, ...)."""
    return translate("NodeKind", KIND_NAMES.get(kind, kind.value))
