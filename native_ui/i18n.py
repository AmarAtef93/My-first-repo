"""Arabic / English interface language (with right-to-left layout).

Design
------
Screens are written with plain English strings. `tr()` looks a string up in an exact-match
dictionary first, then in a list of templates for text built from counts and names
(e.g. "Overdue ({})"). Strings with no entry (patient names, receipt numbers, staff names,
anything that is data) are returned unchanged.

Widgets remember the English source of every text they show, so switching the language back
and forth is lossless. `install_hooks()` patches the common Qt setters (setText, setPlaceholderText,
setTabText, showMessage ...) so dynamic text is translated as it is set, and `apply(root)`
re-translates a whole widget tree after a language switch or when a dialog is created.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any

LANG = "en"
SUPPORTED = ("en", "ar")

# ---------------------------------------------------------------------------------------------
# Exact strings
# ---------------------------------------------------------------------------------------------
def _load_catalogue() -> dict:
    """The Arabic catalogue (one JSON file next to the other assets, also inside the packaged exe)."""
    import json as _json
    from app_paths import BUNDLE_DIR
    for base in (os.path.join(BUNDLE_DIR, "native_ui", "assets"), os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")):
        path = os.path.join(base, "translations_ar.json")
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as fh:
                return _json.load(fh)
    return {"strings": {}, "templates": [], "pathway_descriptions": {}}


def _pathway_descriptions(keyed: dict) -> dict[str, str]:
    """English pathway description (from the SOP data) -> Arabic."""
    import json as _json
    from app_paths import BUNDLE_DIR
    for base in (os.path.join(BUNDLE_DIR, "native_ui", "assets"), os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")):
        path = os.path.join(base, "sop_pathways.json")
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as fh:
                data = _json.load(fh)
            return {data[k]["description"]: ar for k, ar in keyed.items() if k in data and data[k].get("description")}
    return {}


_CATALOGUE = _load_catalogue()
AR: dict[str, str] = dict(_CATALOGUE.get("strings", {}))
AR.update(_pathway_descriptions(_CATALOGUE.get("pathway_descriptions", {})))



# ---------------------------------------------------------------------------------------------
# Templates for text built at run time. "{}" marks a variable part (numbers, names, dates).
# ---------------------------------------------------------------------------------------------
TEMPLATES: list[tuple[str, str]] = [tuple(t) for t in _CATALOGUE.get("templates", [])]


def _compile(templates: list[tuple[str, str]]) -> list[tuple[re.Pattern, str]]:
    out = []
    for en, ar in templates:
        pattern = "^" + re.escape(en).replace(r"\{\}", "(.+?)") + "$"
        out.append((re.compile(pattern, re.S), ar))
    return out


_COMPILED = _compile(TEMPLATES)


def _fill(ar: str, groups: tuple[str, ...]) -> str:
    """Fills '{}' in an Arabic template with the captured parts (translating each when it is known)."""
    parts = iter(groups)
    return re.sub(r"\{\}", lambda _m: _lookup(next(parts, "")), ar)


def _lookup(s: str) -> str:
    return AR.get(s, s)


def translate(text: str, lang: str) -> str:
    if lang != "ar" or not text or not isinstance(text, str):
        return text
    if "&&" in text:  # button texts escape the shortcut marker
        return translate(text.replace("&&", "&"), lang).replace("&", "&&")
    hit = AR.get(text)
    if hit is not None:
        return hit
    for rx, ar in _COMPILED:
        m = rx.match(text)
        if m:
            return _fill(ar, m.groups())
    if "\n" in text:  # multi-line labels: translate each line on its own
        lines = text.split("\n")
        done = [translate(line, lang) for line in lines]
        if done != lines:
            return "\n".join(done)
    return text


def tr(text: str) -> str:
    return translate(text, LANG)


def is_rtl() -> bool:
    return LANG == "ar"


# ---------------------------------------------------------------------------------------------
# Preferences
# ---------------------------------------------------------------------------------------------
def load_pref(path: str) -> str:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            lang = json.load(fh).get("language", "en")
    except (OSError, ValueError, AttributeError):
        lang = "en"
    return lang if lang in SUPPORTED else "en"


def save_pref(path: str, lang: str) -> None:
    try:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"language": lang}, fh)
    except OSError:
        pass


def set_language(lang: str) -> None:
    global LANG
    LANG = lang if lang in SUPPORTED else "en"


# ---------------------------------------------------------------------------------------------
# Qt integration
# ---------------------------------------------------------------------------------------------
_SRC = "i18n_src"
_LAST = "i18n_last"
_ITEM_SRC = 0x0100 + 90   # Qt.UserRole + 90
_ITEM_LAST = 0x0100 + 91
_hooks_installed = False


def _set_tracked(w: Any, setter, text: str) -> None:
    """Calls a Qt text setter with the translated text and remembers the English source."""
    new = tr(text)
    try:
        w.setProperty(_SRC, text)
        w.setProperty(_LAST, new)
    except RuntimeError:
        pass
    setter(w, new)


def install_hooks() -> None:
    """Patch the common Qt text setters so dynamic text is translated as it is set."""
    global _hooks_installed
    if _hooks_installed:
        return
    _hooks_installed = True
    from PySide6.QtWidgets import QAbstractButton, QGroupBox, QLabel, QLineEdit, QStatusBar, QTabBar, QWidget

    orig_label = QLabel.setText
    QLabel.setText = lambda self, t: _set_tracked(self, orig_label, t)  # type: ignore[method-assign]
    orig_btn = QAbstractButton.setText
    QAbstractButton.setText = lambda self, t: _set_tracked(self, orig_btn, t)  # type: ignore[method-assign]
    orig_ph = QLineEdit.setPlaceholderText
    QLineEdit.setPlaceholderText = lambda self, t: _set_tracked(self, orig_ph, t)  # type: ignore[method-assign]
    orig_group = QGroupBox.setTitle
    QGroupBox.setTitle = lambda self, t: _set_tracked(self, orig_group, t)  # type: ignore[method-assign]
    orig_title = QWidget.setWindowTitle
    QWidget.setWindowTitle = lambda self, t: _set_tracked(self, orig_title, t)  # type: ignore[method-assign]
    orig_status = QStatusBar.showMessage
    QStatusBar.showMessage = lambda self, t, ms=0: orig_status(self, tr(t), ms)  # type: ignore[method-assign, assignment]

    orig_tab = QTabBar.setTabText

    def set_tab_text(self, index: int, text: str) -> None:
        new = tr(text)
        self.setTabData(index, json.dumps({"src": text, "last": new}))
        orig_tab(self, index, new)

    QTabBar.setTabText = set_tab_text  # type: ignore[method-assign]
    orig_add = QTabBar.addTab

    def add_tab(self, *args):
        # addTab(text) / addTab(icon, text)
        text = args[-1]
        idx = orig_add(self, *args[:-1], tr(text))
        self.setTabData(idx, json.dumps({"src": text, "last": tr(text)}))
        return idx

    QTabBar.addTab = add_tab  # type: ignore[method-assign]

    # Pages in a QTabWidget set their titles through the widget, not the bar: track those as well.
    from PySide6.QtWidgets import QTabWidget
    orig_tw_add = QTabWidget.addTab

    def tw_add_tab(self, widget, *args):
        text = args[-1]
        idx = orig_tw_add(self, widget, *args[:-1], tr(text))
        self.tabBar().setTabData(idx, json.dumps({"src": text, "last": tr(text)}))
        return idx

    QTabWidget.addTab = tw_add_tab  # type: ignore[method-assign]
    QTabWidget.setTabText = lambda self, index, text: self.tabBar().setTabText(index, text)  # type: ignore[method-assign]


def _retranslate_attr(w: Any, getter, setter) -> None:
    cur = getter(w)
    if not cur:
        return
    last, src = w.property(_LAST), w.property(_SRC)
    if last is None or src is None or cur != last:
        src = cur  # text was set by a path we did not track (constructor argument, Qt itself)
    new = tr(src)
    if new != cur:
        setter(w, new)
    w.setProperty(_SRC, src)
    w.setProperty(_LAST, new)


def apply(root: Any) -> None:
    """Re-translate every piece of UI text under `root` for the current language."""
    from PySide6.QtWidgets import (
        QAbstractButton, QComboBox, QGroupBox, QLabel, QLineEdit, QTabBar, QTableWidget, QWidget,
    )

    if root is None:
        return
    widgets = [root] + list(root.findChildren(QWidget))
    top = root.window() if hasattr(root, "window") else None
    if top is not None and top not in widgets:
        widgets.append(top)
    for w in widgets:
        if isinstance(w, QLabel):
            _retranslate_attr(w, QLabel.text, _raw(QLabel, "setText"))
        elif isinstance(w, QAbstractButton):
            _retranslate_attr(w, QAbstractButton.text, _raw(QAbstractButton, "setText"))
        elif isinstance(w, QGroupBox):
            _retranslate_attr(w, QGroupBox.title, _raw(QGroupBox, "setTitle"))
        if isinstance(w, QLineEdit):
            ph = w.placeholderText()
            if ph:
                src = w.property("i18n_ph_src")
                last = w.property("i18n_ph_last")
                if src is None or last is None or ph != last:
                    src = ph
                new = tr(src)
                if new != ph:
                    _raw(QLineEdit, "setPlaceholderText")(w, new)
                w.setProperty("i18n_ph_src", src)
                w.setProperty("i18n_ph_last", new)
        if isinstance(w, QTabBar):
            for i in range(w.count()):
                try:
                    meta = json.loads(w.tabData(i) or "{}")
                except (TypeError, ValueError):
                    meta = {}
                cur = w.tabText(i)
                src = meta.get("src") if meta.get("last") == cur else cur
                new = tr(src)
                if new != cur:
                    _raw(QTabBar, "setTabText")(w, i, new)
                w.setTabData(i, json.dumps({"src": src, "last": new}))
        if isinstance(w, QTableWidget):
            for c in range(w.columnCount()):
                item = w.horizontalHeaderItem(c)
                if item is None:
                    continue
                cur = item.text()
                src, last = item.data(_ITEM_SRC), item.data(_ITEM_LAST)
                if src is None or last != cur:
                    src = cur
                new = tr(src)
                if new != cur:
                    item.setText(new)
                item.setData(_ITEM_SRC, src)
                item.setData(_ITEM_LAST, new)
        if isinstance(w, QComboBox):
            for i in range(w.count()):
                cur = w.itemText(i)
                src, last = w.itemData(i, _ITEM_SRC), w.itemData(i, _ITEM_LAST)
                if src is None or last != cur:
                    src = cur
                new = tr(src)
                if new != cur:
                    w.setItemText(i, new)
                w.setItemData(i, src, _ITEM_SRC)
                w.setItemData(i, new, _ITEM_LAST)
    if top is not None:
        title = top.windowTitle()
        if title:
            src = top.property(_SRC)
            if src is None or top.property(_LAST) != title:
                src = title
            new = tr(src)
            if new != title:
                _raw(QWidget, "setWindowTitle")(top, new)
            top.setProperty(_SRC, src)
            top.setProperty(_LAST, new)


_RAW: dict[tuple[str, str], Any] = {}


def _raw(cls: Any, name: str):
    """The original (unpatched) Qt setter, so apply() does not re-enter the tracking wrapper."""
    key = (cls.__name__, name)
    if key not in _RAW:
        _RAW[key] = _ORIG[key]
    return _RAW[key]


def _capture_originals() -> dict[tuple[str, str], Any]:
    from PySide6.QtWidgets import QAbstractButton, QGroupBox, QLabel, QLineEdit, QTabBar, QWidget
    return {
        ("QLabel", "setText"): QLabel.setText, ("QAbstractButton", "setText"): QAbstractButton.setText,
        ("QGroupBox", "setTitle"): QGroupBox.setTitle, ("QLineEdit", "setPlaceholderText"): QLineEdit.setPlaceholderText,
        ("QTabBar", "setTabText"): QTabBar.setTabText, ("QWidget", "setWindowTitle"): QWidget.setWindowTitle,
    }


_ORIG = _capture_originals()
