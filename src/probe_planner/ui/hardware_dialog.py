"""Select and position physical hardware in the atlas scene."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QPushButton,
    QAbstractItemView, QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from probe_planner.implant.hardware import HEADCAPS, HardwarePlacement, MODELS
from .skull_dialog import number


class HardwareDialog(QDialog):
    preview = Signal(list)

    def __init__(self, placements, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Implant hardware")
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Check a model to show it. Edit its position and rotation to preview changes.\n"
                                "Position is relative to Bregma at the model’s bottom center (+anterior, +right, +ventral)."))
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(["Visible / model", "AP (mm)", "ML (mm)", "DV (mm)",
                                             "About AP (°)", "About ML (°)", "About DV (°)"])
        self.table.setColumnWidth(0, 210)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        layout.addWidget(self.table)
        controls = QHBoxLayout()
        self.models = QComboBox()
        for key, label in HEADCAPS.items():
            self.models.addItem(label, key)
        controls.addWidget(self.models)
        add = QPushButton("Add")
        add.clicked.connect(lambda: self.add_row(HardwarePlacement(self.models.currentData())))
        controls.addWidget(add)
        remove = QPushButton("Remove selected")
        remove.clicked.connect(self.remove_selected)
        controls.addWidget(remove)
        controls.addStretch()
        layout.addLayout(controls)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        for placement in placements:
            self.add_row(placement)
        self.table.itemChanged.connect(self.preview_edits)
        self.resize(900, 320)

    def add_row(self, placement):
        row = self.table.rowCount()
        self.table.insertRow(row)
        item = QTableWidgetItem(MODELS[placement.model])
        item.setFlags((item.flags() & ~Qt.ItemIsEditable) | Qt.ItemIsUserCheckable)
        item.setCheckState(Qt.Checked if placement.visible else Qt.Unchecked)
        item.setData(Qt.UserRole, placement)
        for col, value in enumerate((*placement.position_mm, *placement.rotation_deg), 1):
            spin = number(value, minimum=min(-10000, value), maximum=max(10000, value), suffix="")
            spin.valueChanged.connect(self.preview_edits)
            self.table.setCellWidget(row, col, spin)
        self.table.setItem(row, 0, item)
        self.table.selectRow(row)

    def remove_selected(self):
        row = self.table.currentRow()
        if row >= 0:
            self.table.removeRow(row)
            self.preview_edits()

    def preview_edits(self):
        self.preview.emit(self.placements())

    def placements(self):
        result = []
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            original = item.data(Qt.UserRole)
            values = []
            for col, old in enumerate((*original.position_mm, *original.rotation_deg), 1):
                spin = self.table.cellWidget(row, col)
                values.append(old if spin.value() == round(old, spin.decimals()) else spin.value())
            result.append(HardwarePlacement(original.model, values[:3], values[3:], item.checkState() == Qt.Checked))
        return result
