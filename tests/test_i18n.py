# -*- coding: utf-8 -*-
"""The language catalogs cover every shown string, and a .qm file loads."""
import ast
import os
import unittest
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
I18N = os.path.join(ROOT, "i18n")
LANGS = ["es", "de", "fr", "it", "nl", "pl", "pt_PT", "sv", "zh_CN", "ja"]


def _sources():
    found = []

    def add(text):
        if text not in found:
            found.append(text)

    for name in os.listdir(ROOT):
        if not name.endswith(".py") or name == "i18n.py":
            continue
        with open(os.path.join(ROOT, name), encoding="utf-8") as handle:
            tree = ast.parse(handle.read())
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            fname = func.id if isinstance(func, ast.Name) else (
                func.attr if isinstance(func, ast.Attribute) else "")
            if fname == "tr" and node.args and isinstance(node.args[0], ast.Constant):
                if isinstance(node.args[0].value, str):
                    add(node.args[0].value)
    with open(os.path.join(ROOT, "i18n.py"), encoding="utf-8") as handle:
        itree = ast.parse(handle.read())
    for node in itree.body:
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if not isinstance(target, ast.Name):
                continue
            if target.id == "EXACT":
                for elt in node.value.elts:
                    add(elt.value)
            elif target.id == "_DYNAMIC":
                for elt in node.value.elts:
                    add(elt.elts[1].value)
    return found


class CatalogCoverageTests(unittest.TestCase):
    def test_every_catalog_has_the_same_sources(self):
        needed = _sources()
        self.assertGreater(len(needed), 50)
        for lang in LANGS:
            path = os.path.join(I18N, "align_edge_{}.ts".format(lang))
            tree = ET.parse(path)
            sources = [node.findtext("source") for node in tree.findall(".//message")]
            translations = [node.findtext("translation") for node in tree.findall(".//message")]
            self.assertEqual(sources, needed, lang)
            for source, text in zip(sources, translations):
                self.assertEqual(source.count("{}"), text.count("{}"), (lang, source))
                self.assertTrue(text.strip(), (lang, source))
            self.assertTrue(os.path.isfile(os.path.join(I18N, "align_edge_{}.qm".format(lang))))

    def test_stored_errors_stay_english_in_the_geometry_code(self):
        with open(os.path.join(ROOT, "topology_core.py"), encoding="utf-8") as handle:
            core = handle.read()
        with open(os.path.join(ROOT, "sliver_align.py"), encoding="utf-8") as handle:
            sliver = handle.read()
        self.assertNotIn("i18n", core)
        self.assertNotIn("i18n", sliver)
        self.assertIn('raise AlignFailed("The move exceeds the maximum shift.")', sliver)
        self.assertIn('plan.error = "alignment would collapse a polygon"', core)


class TranslatorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        try:
            from qgis.PyQt.QtCore import QCoreApplication, QTranslator
            from qgis.PyQt.QtWidgets import QApplication
        except ImportError:
            raise unittest.SkipTest("QGIS Python is not available")
        cls.QCoreApplication = QCoreApplication
        cls.QTranslator = QTranslator
        cls.app = QApplication.instance() or QApplication([])
        import sys
        sys.path.insert(0, ROOT)
        import i18n
        cls.i18n = i18n

    def test_locale_picks_the_shipped_language(self):
        pick = self.i18n.catalog_for
        self.assertEqual(pick("es_MX"), "es")
        self.assertEqual(pick("es"), "es")
        self.assertEqual(pick("de_AT"), "de")
        self.assertEqual(pick("fr_FR"), "fr")
        self.assertEqual(pick("it_IT"), "it")
        self.assertEqual(pick("nl_BE"), "nl")
        self.assertEqual(pick("pl_PL"), "pl")
        self.assertEqual(pick("pt_PT"), "pt_PT")
        self.assertEqual(pick("pt"), "pt_PT")
        self.assertIsNone(pick("pt_BR"))
        self.assertEqual(pick("sv_SE"), "sv")
        self.assertEqual(pick("zh_CN"), "zh_CN")
        self.assertEqual(pick("zh_Hans"), "zh_CN")
        self.assertEqual(pick("zh"), "zh_CN")
        self.assertIsNone(pick("zh_TW"))
        self.assertIsNone(pick("zh_HK"))
        self.assertEqual(pick("ja_JP"), "ja")
        self.assertIsNone(pick("en_US"))
        self.assertIsNone(pick("cs_CZ"))

    def _load(self, lang):
        translator = self.QTranslator()
        path = os.path.join(I18N, "align_edge_{}.qm".format(lang))
        self.assertTrue(translator.load(path), path)
        self.QCoreApplication.installTranslator(translator)
        return translator

    def test_spanish_and_cjk_catalogs_translate(self):
        translate = self.QCoreApplication.translate
        spanish = self._load("es")
        try:
            self.assertEqual(translate("AlignEdge", "Align Edge"), "Alinear borde")
            self.assertEqual(translate("AlignEdge", "Scan"), "Examinar")
            shown = self.i18n.present("Roads has curved geometry")
            self.assertIn("Roads", shown)
            self.assertNotIn("has curved geometry", shown)
            shown = self.i18n.present("Could not build topology: cluster tolerance must be > 0")
            self.assertNotIn("Could not build topology", shown)
            self.assertNotIn("cluster tolerance must", shown)
            self.assertEqual(
                self.i18n.present("No visible line or polygon layer is being edited."),
                translate("AlignEdge", "No visible line or polygon layer is being edited."))
        finally:
            self.QCoreApplication.removeTranslator(spanish)
        self.assertEqual(translate("AlignEdge", "Align Edge"), "Align Edge")
        self.assertEqual(
            self.i18n.present("Could not read layers: boom"), "Could not read layers: boom")
        japanese = self._load("ja")
        chinese = self._load("zh_CN")
        try:
            self.assertEqual(translate("AlignEdge", "Align Edge"), "对齐边")
            self.QCoreApplication.removeTranslator(chinese)
            self.assertEqual(translate("AlignEdge", "Align Edge"), "エッジを揃える")
            self.assertNotEqual(translate("AlignEdge", "Updating topology…"), "Updating topology…")
        finally:
            self.QCoreApplication.removeTranslator(japanese)
            self.QCoreApplication.removeTranslator(chinese)
