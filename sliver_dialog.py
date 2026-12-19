# -*- coding: utf-8 -*-
"""Review and apply several edge alignments in the current map view."""

from functools import partial

from qgis.gui import QgsDoubleSpinBox
from qgis.PyQt.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from .graph_builder import participating_layers
from .i18n import present, tr
from .overlay import Overlay
from .sliver_align import run_batch, scan


class BatchAlignDialog(QDialog):
    def __init__(self, iface, settings, parent=None):
        super().__init__(parent or iface.mainWindow())
        self.canvas = iface.mapCanvas()
        self.settings = settings
        self.candidates = []
        self._notes = {"over_shift": 0, "outside": 0}
        self.overlay = Overlay(self.canvas, settings)
        self.finished.connect(lambda _: self.overlay.remove())
        self.setWindowTitle(tr("Batch Align Edges"))
        self.resize(660, 430)
        layout = QVBoxLayout(self)

        form = QFormLayout()
        self.base = QComboBox()
        self.base.addItem(tr("Choose a layer…"))
        form.addRow(tr("Reference layer (stays put)"), self.base)
        self.max_shift = QgsDoubleSpinBox()
        self.max_shift.setDecimals(10)
        self.max_shift.setRange(0, 1e6)
        self.max_shift.setValue(settings.cluster_tolerance(self.canvas))
        form.addRow(tr("Maximum shift (map units)"), self.max_shift)
        layout.addLayout(form)
        self._fill_layers()

        self.scan_btn = QPushButton(tr("Scan"))
        self.scan_btn.clicked.connect(self._scan)
        layout.addWidget(self.scan_btn)
        self.status = QLabel(tr("Scan the current map view for edges that can align to the reference layer."))
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels([tr("Source"), tr("Target / result")])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().hide()
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.currentCellChanged.connect(self._update_preview)
        layout.addWidget(self.table, 1)

        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        self.apply_btn = QPushButton(tr("Align All"))
        self.apply_btn.clicked.connect(self._apply)
        self.buttons.addButton(self.apply_btn, QDialogButtonBox.ButtonRole.ActionRole)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

        self.base.currentIndexChanged.connect(self._invalidate)
        self.max_shift.valueChanged.connect(self._invalidate)
        self._invalidate()

    def _fill_layers(self):
        layers = participating_layers(self.canvas, self.settings)
        for layer in sorted(layers, key=lambda layer: layer.name().lower()):
            self.base.addItem(layer.name(), layer.id())
        references = self.settings.reference_layer_ids()
        if len(references) == 1:
            index = self.base.findData(next(iter(references)))
            if index >= 0:
                self.base.setCurrentIndex(index)

    def _clear_results(self):
        self.candidates = []
        self._notes = {"over_shift": 0, "outside": 0}
        self.table.setRowCount(0)
        self.overlay.clear_hover()
        self.apply_btn.setEnabled(False)

    def _invalidate(self):
        self._clear_results()
        self.scan_btn.setEnabled(self.base.currentData() is not None)
        self.status.setText(tr("Scan the current map view for edges that can align to the reference layer."))

    def _add_row(self, source):
        row = self.table.rowCount()
        self.table.insertRow(row)
        self._set_cell(row, 0, source)
        return row

    def _set_cell(self, row, col, text):
        item = QTableWidgetItem(text)
        item.setToolTip(text)
        self.table.setItem(row, col, item)

    def _scan(self):
        self._clear_results()
        try:
            candidates, skipped, self._notes = scan(
                self.canvas, self.settings, self.base.currentData(), self.max_shift.value())
        except Exception as ex:
            self.status.setText(present(str(ex)))
            return

        for candidate in candidates:
            row = self._add_row(candidate.label)
            choices = QComboBox()
            choices.setAccessibleName(tr("Target for {}").format(candidate.label))
            if len(candidate.targets) > 1:
                choices.addItem(tr("Choose a target or skip"))
            for target in candidate.targets:
                choices.addItem(tr("{} ({:.8g} map units)").format(target.label, target.shift), target)
            choices.addItem(tr("Skip"))
            self.table.setCellWidget(row, 1, choices)
            self.candidates.append(candidate)
            choices.currentIndexChanged.connect(partial(self._target_changed, row))
        for label, reason in skipped:
            self._set_cell(self._add_row(label), 1, present(reason))

        if self.table.rowCount():
            self.table.setCurrentCell(0, 0)
        self._review_status()

    def _target_changed(self, row):
        self.table.setCurrentCell(row, 0)
        self._update_preview()
        self._review_status()

    def _review_status(self):
        if not self.candidates:
            if self.table.rowCount():
                self.status.setText(tr("No edges are ready to align."))
                return
            parts = []
            if self._notes.get("over_shift"):
                parts.append(tr("{} edge(s) move farther than the maximum shift.").format(
                    self._notes["over_shift"]))
            if self._notes.get("outside"):
                parts.append(tr("{} edge(s) leave the map view.").format(self._notes["outside"]))
            if not parts:
                parts.append(tr(
                    "No edge shares both end nodes with the reference layer within the cluster tolerance. "
                    "Raising the maximum shift does not pair those corners."))
            self.status.setText(" ".join(parts))
            return
        selected = sum(self.table.cellWidget(row, 1).currentData() is not None
                       for row in range(len(self.candidates)))
        self.apply_btn.setEnabled(selected > 0)
        self.status.setText(tr("{} of {} edge(s) ready to align. Select a row to preview it on the map.")
                            .format(selected, len(self.candidates)))

    def _update_preview(self):
        row = self.table.currentRow()
        self.overlay.clear_hover()
        if not 0 <= row < len(self.candidates):
            return
        source = self.candidates[row].source.path
        target = self.table.cellWidget(row, 1).currentData()
        self.overlay.show_hover(source, target.path if target else (),
                                target.gap if target else (), [source[0], source[-1]], True)

    def _apply(self):
        reviewed = []
        for row, candidate in enumerate(self.candidates):
            target = self.table.cellWidget(row, 1).currentData()
            if target is not None:
                reviewed.append((candidate, target))
        if not reviewed:
            return
        self._clear_results()

        def progress(done, total):
            self.status.setText(tr("Checking edge {} of {}…").format(done + 1, total))
            self.status.repaint()

        done, skipped = run_batch(self.canvas, self.settings, self.base.currentData(),
                                  self.max_shift.value(), reviewed, on_progress=progress)
        for label in done:
            self._set_cell(self._add_row(label), 1, tr("Aligned"))
        for label, reason in skipped:
            self._set_cell(self._add_row(_batch_label(label)), 1, present(reason))
        self.status.setText(tr("Aligned {} of {} reviewed edge(s).").format(len(done), len(reviewed)))
        self.canvas.refresh()


def _batch_label(label):
    """"Batch stopped" is our word. A reviewed-pair label ("A -> B") is feature names."""
    if label == "Batch stopped":
        return tr(label)
    return label
