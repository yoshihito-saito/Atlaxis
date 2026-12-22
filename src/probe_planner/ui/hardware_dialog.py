"""Select and position physical hardware in the atlas scene."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QPushButton,
    QAbstractItemView, QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from probe_planner.implant.hardware import HEADCAPS, HardwarePlacement, MODELS
from .skull_dialog import number


class HardwareDialog(QDialog):
    def __init__(self, placements, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Implant hardware")
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Position the center of the model’s bottom plane relative to Bregma. "
                                "Positive axes point anterior, right and ventral."))
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(["Model", "AP (mm)", "ML (mm)", "DV (mm)",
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
        remove.clicked.connect(lambda: self.table.removeRow(self.table.currentRow()))
        controls.addWidget(remove)
        controls.addStretch()
        layout.addLayout(controls)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        for placement in placements:
            self.add_row(placement)
        self.resize(900, 320)

    def add_row(self, placement):
        row = self.table.rowCount()
        self.table.insertRow(row)
        item = QTableWidgetItem(MODELS[placement.model])
        item.setFlags(item.flags() & ~Qt.ItemIsEditable)
        item.setData(Qt.UserRole, placement.model)
        self.table.setItem(row, 0, item)
        for col, value in enumerate((*placement.position_mm, *placement.rotation_deg), 1):
            self.table.setCellWidget(row, col, number(value, suffix=""))
        self.table.selectRow(row)

    def placements(self):
        result = []
        for row in range(self.table.rowCount()):
            model = self.table.item(row, 0).data(Qt.UserRole)
            values = tuple(self.table.cellWidget(row, col).value() for col in range(1, 7))
            result.append(HardwarePlacement(model, values[:3], values[3:]))
        return result
