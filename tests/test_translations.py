"""Translation files: complete, placeholders intact, loadable."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from cadviewer.core.i18n import QT_TRANSLATE_NOOP, Text

FOLDER = Path(__file__).resolve().parents[1] / "cadviewer" / "resources" / "translations"
LANGS = ["de", "sl"]
PLACEHOLDER = re.compile(r"%n|%\d|\{\w+\}")


def _messages(lang: str):
    tree = ET.parse(FOLDER / f"cadviewer_{lang}.ts")
    for ctx in tree.getroot().findall("context"):
        for msg in ctx.findall("message"):
            yield ctx.findtext("name"), msg


@pytest.mark.parametrize("lang", LANGS)
def test_translation_complete_with_same_placeholders(lang):
    count = 0
    for context, msg in _messages(lang):
        source = msg.findtext("source")
        tr = msg.find("translation")
        assert tr.get("type") != "unfinished", (context, source)
        forms = [f.text for f in tr.findall("numerusform")] if msg.get("numerus") == "yes" else [tr.text]
        for text in forms:
            assert text, (context, source)
            assert sorted(PLACEHOLDER.findall(text)) == sorted(PLACEHOLDER.findall(source)), (source, text)
        count += 1
    assert count > 200
    assert (FOLDER / f"cadviewer_{lang}.qm").stat().st_mtime >= (
        FOLDER / f"cadviewer_{lang}.ts"
    ).stat().st_mtime - 5


def test_text_keeps_template_and_pickles():
    import pickle

    t = Text(QT_TRANSLATE_NOOP("core", "Reading {name}"), name="a{b}.step")
    assert t == "Reading a{b}.step"
    back = pickle.loads(pickle.dumps(t))
    assert isinstance(back, Text) and back == t and back.template == "Reading {name}"


@pytest.mark.parametrize(("lang", "expected"), [("de", "Lese teil.step"), ("sl", "Branje teil.step")])
def test_core_messages_are_translated(qapp, lang, expected):
    from cadviewer.ui.i18n import install_translators, tr_core

    try:
        install_translators(qapp, lang)
        assert tr_core(Text(QT_TRANSLATE_NOOP("core", "Reading {name}"), name="teil.step")) == expected
    finally:
        install_translators(qapp, "en")
    assert tr_core(Text(QT_TRANSLATE_NOOP("core", "Reading {name}"), name="x")) == "Reading x"
