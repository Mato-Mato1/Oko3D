"""Translatable texts produced by the core (which itself has no user interface code).

The core creates messages as :class:`Text` objects: an English template with named
parameters. They behave like normal strings (English), and the user interface
translates the template with Qt's translation system before showing it.

``QT_TRANSLATE_NOOP`` only marks a template for Qt's ``lupdate`` tool, which collects
the texts into the translation files; it returns the text unchanged.
"""

from __future__ import annotations

from typing import Any

#: Translation context of all core texts in the Qt translation files.
CONTEXT = "core"


def QT_TRANSLATE_NOOP(context: str, text: str) -> str:  # noqa: N802 - name required by lupdate
    """Mark ``text`` for translation in ``context`` (returns it unchanged)."""
    return text


class Text(str):
    """An English message (a ``str``) that remembers its template and parameters.

    Example::

        Text(QT_TRANSLATE_NOOP("core", "Reading {name}"), name="part.step")
    """

    template: str
    params: dict[str, Any]

    def __new__(cls, template: str, **params: Any) -> "Text":
        obj = super().__new__(cls, template.format(**params) if params else template)
        obj.template = template
        obj.params = params
        return obj

    def __reduce__(self):  # keeps template and parameters when sent between processes
        return (_restore_text, (self.template, self.params))


def _restore_text(template: str, params: dict[str, Any]) -> Text:
    return Text(template, **params)
