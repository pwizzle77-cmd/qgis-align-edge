# -*- coding: utf-8 -*-
"""Load the QGIS language and translate Align Edge text.

plan.error and AlignFailed stay English. present() translates them only
on screen. The sliver restart looks for the English words
"changed since the topology was built", and the tests do too.
"""

import os
import re

from qgis.PyQt.QtCore import QCoreApplication, QSettings, QTranslator

HERE = os.path.dirname(os.path.abspath(__file__))
CONTEXT = "AlignEdge"

# One catalog per language. Brazilian Portuguese and Traditional Chinese
# are not this set: pt_BR and zh_TW/zh_HK stay English.
_BY_LANG = {
    "es": "es",
    "de": "de",
    "fr": "fr",
    "it": "it",
    "nl": "nl",
    "pl": "pl",
    "sv": "sv",
    "ja": "ja",
}


def catalog_for(locale_name):
    """File stem for a QGIS locale, or None when the UI stays English."""
    name = (locale_name or "").strip().replace("-", "_").split("@", 1)[0].split(".", 1)[0]
    if not name or name.lower().startswith("en"):
        return None
    if name.startswith("pt_BR"):
        return None
    if name.startswith(("zh_TW", "zh_HK", "zh_MO", "zh_Hant")):
        return None
    if name in ("pt", "pt_PT") or name.startswith("pt_PT"):
        return "pt_PT"
    if name in ("zh", "zh_CN", "zh_Hans", "zh_SG") or name.startswith(("zh_CN", "zh_Hans", "zh_SG")):
        return "zh_CN"
    lang = name.split("_", 1)[0]
    if lang in ("pt", "zh"):
        return None
    return _BY_LANG.get(lang)


def qgis_locale():
    try:
        from qgis.core import QgsApplication
        name = QgsApplication.locale() or ""
    except Exception:
        name = ""
    if not name:
        name = str(QSettings().value("locale/userLocale", "") or "")
    return name


def install_translator():
    """Install this plugin's translator for the current QGIS language."""
    code = catalog_for(qgis_locale())
    if not code:
        return None
    path = os.path.join(HERE, "i18n", "align_edge_{}.qm".format(code))
    if not os.path.isfile(path):
        return None
    translator = QTranslator()
    if not translator.load(path):
        return None
    QCoreApplication.installTranslator(translator)
    return translator


def remove_translator(translator):
    if translator is not None:
        QCoreApplication.removeTranslator(translator)


def tr(text):
    return QCoreApplication.translate(CONTEXT, "" if text is None else str(text))


# English messages shown through present(). Kept here so the catalogs and
# the tests name the same sentences the geometry code stores.
EXACT = (
    "edges do not share two topology nodes",
    "target owners have different coordinates at a clustered vertex",
    "the edge runs outside the map view; zoom out until all of it is visible",
    "moving an endpoint would disconnect an unchanged edge; align the node first",
    "an owning feature is target-only or has curved geometry",
    "edge is traversed more than once by a feature",
    "edge is a whole ring",
    "edge is not contiguous in a feature",
    "internal: edge orientation mismatch",
    "alignment would collapse a polygon",
    "alignment would collapse a line",
    "source or target changed since the topology was built - try again",
    "curved targets cannot be copied exactly; use a linear target",
    "No visible line or polygon layer is being edited.",
    "Too many vertices around the view - zoom in (limit is in Align Edge settings).",
    "cluster tolerance must be > 0",
    "no adjacent edge shares both end nodes",
    "Waiting for the map to finish drawing…",
    "Updating topology…",
    "Updating topology… try again in a moment",
    "The reference layer is no longer visible or participating.",
    "The move exceeds the maximum shift.",
    "The reference geometry changed. Scan again to review.",
    "The reviewed edges are no longer available in the view. Scan again to review.",
    "The reviewed target is no longer available.",
    "Batch stopped",
)

# Formatted English messages. The {} pieces are filled after translation.
_DYNAMIC = (
    (re.compile(r"^Could not read layers: (.*)$", re.S), "Could not read layers: {}"),
    (re.compile(r"^Could not read the topology: (.*)$", re.S), "Could not read the topology: {}"),
    (re.compile(r"^Could not prepare topology: (.*)$", re.S), "Could not prepare topology: {}"),
    (re.compile(r"^Could not build topology: (.*)$", re.S), "Could not build topology: {}"),
    (re.compile(r"^More than (.+) vertices in view - zoom in \(limit is in Align Edge settings\)\.$"),
     "More than {} vertices in view - zoom in (limit is in Align Edge settings)."),
    (re.compile(r"^unexpected error: (.*)$", re.S), "unexpected error: {}"),
    (re.compile(r"^Stopped after (\d+) passes; run it again to continue\.$"),
     "Stopped after {} passes; run it again to continue."),
    (re.compile(r"^(.+) has curved geometry$"), "{} has curved geometry"),
    (re.compile(r"^result for (.+) is empty$"), "result for {} is empty"),
    (re.compile(r"^result for (.+) would be invalid$"), "result for {} would be invalid"),
    (re.compile(r"^(.+) is not editable or already has an active edit command$"),
     "{} is not editable or already has an active edit command"),
    (re.compile(r"^could not write geometry to (.+)$"), "could not write geometry to {}"),
    (re.compile(r"^(.+); rollback incomplete: (.+)$", re.S), "{}; rollback incomplete: {}"),
    (re.compile(r"^Error: (.*)$", re.S), "Error: {}"),
)


def _fill(template, groups):
    groups = tuple(present(group) for group in groups)
    parts = tr(template).split("{}")
    if len(parts) != len(groups) + 1:
        parts = template.split("{}")
    out = []
    for part, group in zip(parts, groups):
        out.append(part)
        out.append(str(group))
    out.append(parts[-1])
    return "".join(out)


def present(text):
    """Translate one English message for the screen. Unknown text stays English."""
    text = "" if text is None else str(text)
    done = tr(text)
    if done != text:
        return done
    for pattern, template in _DYNAMIC:
        match = pattern.match(text)
        if match:
            return _fill(template, match.groups())
    return text
