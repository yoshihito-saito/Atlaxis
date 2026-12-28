from dataclasses import fields, asdict, astuple, replace
from copy import copy, deepcopy
from functools import wraps
from pathlib import Path
import json

import numpy as np
from PySide6.QtCore import QThread, Signal, Qt, QTimer, QUrl, QSize
from PySide6.QtGui import QAction, QDesktopServices, QIcon
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QHBoxLayout, QVBoxLayout, QFormLayout, QGroupBox,
    QLabel, QLineEdit, QPushButton, QDoubleSpinBox, QSplitter,
    QFileDialog, QMessageBox, QDialog, QInputDialog, QToolButton,
    QProgressBar, QComboBox, QTabWidget, QStackedWidget,
    QCheckBox, QSlider, QProgressDialog,
)

from probe_planner.atlas.brainglobe_backend import load_atlas
from probe_planner.atlas.coordinates import (
    AtlasCoordinates, atlas_default_coordinates, um_to_mm, reference_pose, canonical_pose,
    brain_surface_dv_mm, shank_surface_reference, insertion_direction,
    insertion_surface_entry_mm, pose_at_shank_insertion, pose_axis_tilts, pose_with_axis_tilts,
)
from probe_planner.implant.pose import ImplantPose
from probe_planner.atlas.regions import brain_region_ids
from probe_planner.implant.instance import ProbeInstance
from probe_planner.implant.skull import default_skull
from probe_planner.implant.region_mapping import map_contacts
from probe_planner.probes.importers import load_geometry_json, load_cellexplorer
from probe_planner.probes.library import probe_import_path, probe_library_path, planning_path
from probe_planner.storage import active_paths, default_paths, saved_paths
from probe_planner.probes.favorites import FavoriteProbes
from probe_planner.probes.wiring import headstage_map
from probe_planner.probes.model import ChannelMap
from probe_planner.probes.neuropixels import (
    activate_roi, activate_rois_balanced, remove_roi, import_imro, is_neuropixels, active_site_ids,
    import_selection, set_site_active,
)
from probe_planner.project.save_load import Plan, load_plan, export_contacts
from probe_planner.project.bundle import (
    save_planning_bundle, prepare_channel_export, write_channel_export,
    planning_bundle_directory, SUPPORT_DIRECTORY,
)
from probe_planner.rendering.slice_view import SliceWorkspace
from probe_planner.rendering.regions import load_region_meshes, default_hidden_regions, brain_display_region_ids
from probe_planner.rendering.scene import load_display_mesh
from .dialogs import CoordinateDialog, ProbeImportDialog, HeadstageSelector, ProbeLibraryFilter
from .storage_dialog import DataFoldersDialog
from .region_dialog import RegionDialog
from .probe_plane import ProbePlanePanel
from .probe_summary import ProbeSummary
from .probe_selection import ProbeSelector, FavoriteProbesDialog
from .skull_dialog import SkullDialog, CraniotomyDialog
from .drive_dialog import DriveDialog
from .hardware_dialog import HardwareDialog
from probe_planner.implant.drive import DriveMount, MODELS, updated_mount_pose
from probe_planner.probes.mounting import is_acute_package, with_package_base
from .style import STYLE, question, probe_visibility_icon


def guarded(function):
    @wraps(function)
    def call(self, *args, **kwargs):
        try:
            return function(self, *args, **kwargs)
        except Exception as error:
            QMessageBox.critical(self, "Unable to complete action", str(error))
            return False
    return call


class AtlasLoader(QThread):
    loaded = Signal(object, object, object, object)
    failed = Signal(str)
    progress = Signal(str)

    def __init__(self, name, version=None, parent=None):
        super().__init__(parent)
        self.name, self.version = name, version

    def run(self):
        try:
            atlas = load_atlas(self.name, self.version, self.progress.emit)
            outline = load_display_mesh(atlas.root_mesh_path, self.progress.emit, atlas=atlas)
            meshes = load_region_meshes(atlas, self.progress.emit)
            self.progress.emit("Loading skull reference…")
            skull = default_skull(atlas, outline, self.progress.emit)
            self.progress.emit("Preparing atlas sections…")
            self.loaded.emit(atlas, meshes, outline, skull)
        except Exception as error:
            self.failed.emit(str(error))


class ChannelSelector(QThread):
    selected = Signal(object)
    failed = Signal(str)

    def __init__(self, geometry, mapping, roi_id, eligible_sites, parent):
        super().__init__(parent)
        self.geometry, self.mapping, self.eligible_sites = geometry, deepcopy(mapping), set(eligible_sites)
        self.roi_id = roi_id

    def run(self):
        try:
            mapping = (activate_rois_balanced(self.geometry, self.mapping, self.eligible_sites)
                       if self.roi_id is None else
                       activate_roi(self.geometry, self.mapping, self.roi_id, self.eligible_sites))
            self.selected.emit(mapping)
        except Exception as error:
            self.failed.emit(str(error))


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Atlaxis[*]")
        available = self.screen().availableGeometry()
        self.resize(min(1320, available.width() - 40), min(800, available.height() - 60))
        self.setStyleSheet(STYLE)
        self.atlas = self.frame = None
        self.skull = None
        self.hardware = []
        self.reference_skull = None
        self._skull_mesh_key = self._skull_mesh = self._skull_mesh_source = None
        self.probes = []
        self.favorite_probes = FavoriteProbes()
        self.surface_pending_probes = set()
        self.current_probe_id = None
        self.calibration_source = ""
        self.selected_mask_ids = set()
        self.available_region_ids = set()
        self.rows = []
        self.worker = self.pending_plan = None
        self.channel_worker = None
        self.save_path = None
        self.busy = False
        self._history = []
        self._history_index = -1
        self._clean_history_index = -1
        self._restoring_history = False
        toolbar = self.addToolBar("Plan")
        toolbar.setMovable(False)
        self.actions = []
        for label, handler, shortcut in (
            ("Open plan", self.open_project, "Ctrl+O"),
            ("Save && Update", self.save_project, "Ctrl+S"),
            ("Save As Different Plan", lambda checked: self.save_project(checked, save_as=True), "Ctrl+Shift+S"),
        ):
            action = QAction(label, self)
            if shortcut:
                action.setShortcut(shortcut)
            action.triggered.connect(handler)
            toolbar.addAction(action)
            self.actions.append(action)

        self.undo_action = QAction("Undo", self)
        self.undo_action.setShortcut("Ctrl+Z")
        self.undo_action.triggered.connect(self.undo)
        toolbar.addAction(self.undo_action)
        self.redo_action = QAction("Redo", self)
        self.redo_action.setShortcut("Ctrl+Shift+Z")
        self.redo_action.triggered.connect(self.redo)
        toolbar.addAction(self.redo_action)

        self.craniotomy_action = toolbar.addAction("Make craniotomy", self.edit_craniotomy)

        settings_menu = self.menuBar().addMenu("Settings")
        self.skull_action = settings_menu.addAction("Skull…", self.edit_skull)
        self.hardware_action = settings_menu.addAction("Implant hardware…", self.edit_hardware)
        settings_menu.addAction("Use atlas alignment preset", self.use_atlas_alignment_preset)
        self.storage_action = settings_menu.addAction("Data folder…", self.configure_data_folders)
        settings_menu.addAction("Open data folder", lambda: self.open_data_folder(False))
        settings_menu.addAction("Open atlas folder", lambda: self.open_data_folder(True))

        root = QSplitter(Qt.Horizontal)
        left = QWidget()
        left.setMinimumWidth(260)
        left.setMaximumWidth(330)
        layout = QVBoxLayout(left)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(8)
        title = QLabel("Atlaxis")
        title.setObjectName("title")
        layout.addWidget(title)
        atlas_box = QGroupBox("Atlas")
        form = QVBoxLayout(atlas_box)
        self.atlas_name = QLabel("—")
        self.atlas_name.setWordWrap(True)
        form.addWidget(self.atlas_name)
        self.load_button = QPushButton("Load atlas")
        self.load_button.setToolTip("Open the atlas selection window")
        self.load_button.clicked.connect(self.start_atlas)
        form.addWidget(self.load_button)
        self.atlas_info = QLabel("Atlas not loaded")
        self.atlas_info.setToolTip("First load downloads atlas data through BrainGlobe.")
        self.atlas_info.setWordWrap(True)
        form.addWidget(self.atlas_info)
        self.calibrate_button = QPushButton("Bregma settings…")
        self.calibrate_button.setToolTip("AP / ML / DV zero point. The atlas preset is applied automatically; "
                                         "change only for a verified custom registration.")
        self.calibrate_button.clicked.connect(self.calibrate)
        form.addWidget(self.calibrate_button)
        self.calibration_info = QLabel("Bregma preset loads with atlas")
        self.calibration_info.setWordWrap(True)
        form.addWidget(self.calibration_info)
        layout.addWidget(atlas_box)
        probe_box = QGroupBox("Probe")
        probe_layout = QVBoxLayout(probe_box)
        probe_actions = QHBoxLayout()
        probe_actions.setSpacing(6)
        self.add_probe_button = QToolButton()
        self.add_probe_button.setObjectName("addProbe")
        self.add_probe_button.setText("+")
        self.add_probe_button.setFixedSize(22, 22)
        self.add_probe_button.setAccessibleName("Add probe")
        self.add_probe_button.setToolTip("Add probe")
        self.add_probe_button.clicked.connect(self.import_geometry)
        probe_actions.addWidget(self.add_probe_button)
        self.favorites_button = QPushButton("Favorite")
        self.favorites_button.setToolTip("Open the list of registered favorite probes")
        self.favorites_button.clicked.connect(self.show_favorites)
        probe_actions.addWidget(self.favorites_button)
        probe_actions.addStretch()
        self.favorite_star = QToolButton()
        self.favorite_star.setObjectName("favoriteProbe")
        self.favorite_star.setCheckable(True)
        self.favorite_star.setFixedSize(22, 22)
        self.favorite_star.clicked.connect(lambda checked=False: self.toggle_favorite(self.selected_probe))
        probe_actions.addWidget(self.favorite_star)
        probe_layout.addLayout(probe_actions)
        self.probe_selector = ProbeSelector(removable=True)
        self.probe_selector.setAccessibleName("Probe")
        self.probe_selector.currentIndexChanged.connect(self.select_probe)
        self.probe_selector.removeRequested.connect(self.remove_probe)
        selector_row = QHBoxLayout()
        selector_row.addWidget(self.probe_selector, 1)
        self.probe_eye = QToolButton()
        self.probe_eye.setObjectName("probeVisibility")
        self.probe_eye.setCheckable(True)
        self.probe_eye.setFixedSize(27, 27)
        self.probe_eye.setIconSize(QSize(18, 18))
        eye_icon = QIcon()
        for visible, state in ((True, QIcon.On), (False, QIcon.Off)):
            eye_icon.addPixmap(probe_visibility_icon(visible).pixmap(QSize(24, 24)),
                               QIcon.Normal, state)
        self.probe_eye.setIcon(eye_icon)
        self.probe_eye.setAccessibleName("Probe visibility")
        self.probe_eye.clicked.connect(self.toggle_probe_visibility)
        selector_row.addWidget(self.probe_eye)
        probe_layout.addLayout(selector_row)
        self.probe_page = QWidget()
        self.probe_page.setObjectName("probePage")
        page_layout = QVBoxLayout(self.probe_page)
        page_layout.setContentsMargins(8, 10, 8, 8)
        page_layout.setSpacing(8)
        self.headstage_row = QWidget()
        headstage_form = QFormLayout(self.headstage_row)
        headstage_form.setContentsMargins(0, 0, 0, 0)
        self.headstage_selector = HeadstageSelector()
        self.headstage_selector.currentIndexChanged.connect(self.change_headstage)
        self.headstage_label = QLabel("Headstage")
        headstage_form.addRow(self.headstage_label, self.headstage_selector)
        page_layout.addWidget(self.headstage_row)
        self.drive_button = QPushButton("Microdrive / holder…")
        self.drive_button.clicked.connect(self.edit_drive)
        page_layout.addWidget(self.drive_button)
        self.drive_travel_row = QWidget()
        travel_form = QFormLayout(self.drive_travel_row)
        travel_form.setContentsMargins(0, 0, 0, 0)
        self.drive_travel = QDoubleSpinBox()
        self.drive_travel.setDecimals(3)
        self.drive_travel.setSingleStep(.05)
        self.drive_travel.setSuffix(" mm")
        self.drive_travel.setKeyboardTracking(False)
        self.drive_travel.setAccessibleName("Drive travel")
        self.drive_travel.setToolTip("Downward carriage travel from its raised position. Moves the probe and updates insertion depth; the drive body stays fixed.")
        self.drive_travel.valueChanged.connect(self.update_drive_travel)
        travel_form.addRow("Drive travel", self.drive_travel)
        self.drive_travel_slider = QSlider(Qt.Horizontal)
        self.drive_travel_slider.setTracking(False)
        self.drive_travel_slider.setAccessibleName("Drive travel slider")
        self.drive_travel_slider.valueChanged.connect(lambda value: self.drive_travel.setValue(value / 1000))
        travel_form.addRow(self.drive_travel_slider)
        page_layout.addWidget(self.drive_travel_row)
        page_layout.addWidget(QLabel("Reference shank"))
        self.shank_selector = QComboBox()
        self.shank_selector.setMinimumHeight(27)
        self.shank_selector.setToolTip("Coordinate reference and section tip. Switching shanks restores tip following and preserves probe placement.")
        self.shank_selector.currentIndexChanged.connect(self.select_shank)
        page_layout.addWidget(self.shank_selector)
        heading = QLabel("Coordinates")
        heading.setObjectName("muted")
        page_layout.addWidget(heading)
        self.pose_box = QWidget()
        form = QFormLayout(self.pose_box)
        form.setContentsMargins(0, 0, 0, 0)
        form.setVerticalSpacing(6)
        form.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.controls = {}
        controls = [("ap_mm", "AP", -10000, 10000), ("ml_mm", "ML", -10000, 10000),
                    ("dv_mm", "DV (tip)", -1e9, 1e9),
                    ("ap_tilt_deg", "AP tilt", -180, 180), ("ml_tilt_deg", "ML tilt", -90, 90),
                    ("roll_deg", "Roll", -180, 180), ("depth_mm", "Insertion depth", -10000, 10000)]
        for name, label, minimum, maximum in controls:
            spin = QDoubleSpinBox()
            spin.setRange(minimum, maximum)
            spin.setDecimals(2)
            spin.setSingleStep(0.01 if name.endswith("mm") else 1.0)
            spin.setSuffix(" mm" if name.endswith("mm") else " °")
            spin.setKeyboardTracking(False)
            spin.valueChanged.connect(lambda value, name=name: self.update_pose(name, value))
            form.addRow(label, spin)
            self.controls[name] = spin
        page_layout.addWidget(self.pose_box)
        probe_layout.addWidget(self.probe_page)
        layout.addWidget(probe_box)
        layout.addStretch()
        root.addWidget(left)

        canvas = QWidget()
        canvas_layout = QVBoxLayout(canvas)
        canvas_layout.setContentsMargins(4, 6, 4, 0)
        view_controls = QHBoxLayout()
        self.slices = SliceWorkspace()
        self.view_checks = {}
        for name in ("Brain outline", "3D regions", "Coronal", "Sagittal"):
            checkbox = QCheckBox(name)
            checkbox.setChecked(True)
            checkbox.toggled.connect(lambda visible, name=name: self.slices.set_view_visible(name, visible))
            view_controls.addWidget(checkbox)
            self.view_checks[name] = checkbox
        self.skull_check = QCheckBox("Skull")
        self.skull_check.setChecked(False)
        self.skull_check.toggled.connect(self.toggle_skull)
        view_controls.addWidget(self.skull_check)
        self.regions_button = QPushButton("Region mask")
        self.regions_button.clicked.connect(self.select_regions)
        view_controls.addWidget(self.regions_button)
        view_controls.addStretch()
        canvas_layout.addLayout(view_controls)
        opacity_row = QHBoxLayout()
        opacity_row.addWidget(QLabel("Mask opacity"))
        self.mask_opacity = QSlider(Qt.Horizontal)
        self.mask_opacity.setRange(0, 100)
        self.mask_opacity.setValue(25)
        self.mask_opacity.setMaximumWidth(110)
        self.mask_opacity_label = QLabel("25%")
        self.mask_opacity.setToolTip("Opacity of both 2D masks and 3D regions")
        self.mask_opacity_timer = QTimer(self)
        self.mask_opacity_timer.setSingleShot(True)
        self.mask_opacity_timer.setInterval(60)
        self.mask_opacity_timer.timeout.connect(self.update_region_mask)
        self.mask_opacity.valueChanged.connect(self.queue_mask_opacity)
        opacity_row.addWidget(self.mask_opacity)
        opacity_row.addWidget(self.mask_opacity_label)
        opacity_row.addStretch()
        canvas_layout.addLayout(opacity_row)
        self.workspace_tabs = QTabWidget()
        self.workspace_tabs.addTab(self.slices, "3D")
        self.probe_plane = ProbePlanePanel()
        self.probe_plane.blueprintChanged.connect(lambda: self.setWindowModified(True))
        self.probe_plane.generateRequested.connect(self.generate_channels)
        self.probe_plane.generateBalancedRequested.connect(lambda: self.generate_channels(None))
        self.probe_plane.removeRequested.connect(self.remove_selection_roi)
        self.probe_plane.resetRequested.connect(self.reset_channel_selection)
        self.workspace_tabs.addTab(self.probe_plane, "Probe plane")
        self.workspace_tabs.currentChanged.connect(lambda index: self.probe_plane.set_active(index == 1))
        canvas_layout.addWidget(self.workspace_tabs, 1)
        self.slices.set_navigation_speed(1.0)
        root.addWidget(canvas)

        right = QWidget()
        right.setMinimumWidth(220)
        layout = QVBoxLayout(right)
        layout.setContentsMargins(6, 6, 6, 0)
        layout.addWidget(QLabel("Channel regions"))
        self.summary_selector = ProbeSelector()
        self.summary_selector.setAccessibleName("Channel regions probe")
        self.summary_pages = QStackedWidget()
        self.summary_pages.setObjectName("probeSummaryPages")
        self.summary_selector.currentIndexChanged.connect(self.select_summary)
        self.probe_summaries = {}
        layout.addWidget(self.summary_selector)
        layout.addWidget(self.summary_pages, 1)
        root.addWidget(right)
        root.setStretchFactor(1, 1)
        root.setSizes([310, 870, 270])
        self.setCentralWidget(root)
        self.loading_progress = QProgressBar()
        self.loading_progress.setRange(0, 0)
        self.loading_progress.setMaximumWidth(150)
        self.statusBar().addPermanentWidget(self.loading_progress)
        self.loading_progress.hide()
        self.refresh_probe_selector()
        self._reset_history()
        self.statusBar().showMessage("Load an atlas, then use + to import a probe.")

    @property
    def selected_probe(self):
        return next((probe for probe in self.probes if probe.id == self.current_probe_id), None)

    @property
    def geometry(self):
        return self.selected_probe.geometry if self.selected_probe else None

    @property
    def mapping(self):
        return self.selected_probe.channel_map if self.selected_probe else None

    @property
    def pose(self):
        return self.selected_probe.pose if self.selected_probe else ImplantPose()

    @staticmethod
    def _copy_history_state(state):
        probes, frame, skull, selected, pending, calibration, hardware = state
        copies = []
        for probe in probes:
            saved = copy(probe)
            saved.channel_map = deepcopy(probe.channel_map)
            saved.pose = deepcopy(probe.pose)
            saved.drive = deepcopy(probe.drive)
            copies.append(saved)
        saved_skull = copy(skull) if skull is not None else None
        if saved_skull is not None:
            saved_skull.openings = deepcopy(skull.openings)
            saved_skull.landmarks_mm = deepcopy(skull.landmarks_mm)
            saved_skull.reference_info = deepcopy(skull.reference_info)
        return copies, deepcopy(frame), saved_skull, selected, set(pending), calibration, list(hardware)

    def _history_state(self):
        return self._copy_history_state((self.probes, self.frame, self.skull,
                                         self.current_probe_id, self.surface_pending_probes,
                                         self.calibration_source, self.hardware))

    @staticmethod
    def _history_key(state):
        probes, frame, skull, selected, pending, calibration, hardware = state
        probe_key = tuple((probe.id, id(probe.geometry), asdict(probe.channel_map),
                           astuple(probe.pose), probe.selected_shank_id,
                           asdict(probe.drive) if probe.drive else None, probe.visible)
                          for probe in probes)
        skull_key = None if skull is None else (
            id(skull.points_mm), id(skull.triangles), skull.source_name,
            tuple(skull.axes), tuple(skull.rotation_deg), tuple(skull.translation_mm),
            skull.visible, skull.opacity, skull.approximate, skull.scale,
            repr(skull.openings), repr(skull.landmarks_mm), repr(skull.reference_info))
        return probe_key, repr(frame), skull_key, selected, frozenset(pending), calibration, tuple(hardware)

    def _refresh_history_actions(self):
        if hasattr(self, "undo_action"):
            available = not self.busy and self.channel_worker is None
            self.undo_action.setEnabled(available and self._history_index > 0)
            self.redo_action.setEnabled(available and self._history_index < len(self._history) - 1)

    def _reset_history(self, *, clean=True):
        state = self._history_state()
        self._history = [(self._history_key(state), state)]
        self._history_index = 0
        self._clean_history_index = 0 if clean else -1
        self._refresh_history_actions()

    def setWindowModified(self, modified):
        if self._history_index >= 0 and not self._restoring_history:
            if modified:
                state = self._history_state()
                key = self._history_key(state)
                if key != self._history[self._history_index][0]:
                    self._history = self._history[:self._history_index + 1]
                    if self._clean_history_index > self._history_index:
                        self._clean_history_index = -1
                    self._history.append((key, state))
                    if len(self._history) > 100:
                        self._history.pop(0)
                        self._clean_history_index -= 1
                    self._history_index = len(self._history) - 1
            else:
                self._clean_history_index = self._history_index
            modified = self._history_index != self._clean_history_index
        super().setWindowModified(modified)
        self._refresh_history_actions()

    def _restore_history(self, index):
        if self.busy or self.channel_worker is not None or not 0 <= index < len(self._history):
            return
        camera_position = deepcopy(self.slices.plotter.camera_position)
        self._restoring_history = True
        try:
            (self.probes, self.frame, self.skull, self.current_probe_id,
             self.surface_pending_probes, self.calibration_source, self.hardware) = self._copy_history_state(
                 self._history[index][1])
            self._history_index = index
            self.slices.outline.set_hardware(self.hardware, self.frame)
            self.render_skull(self.skull)
            self.sync_skull_controls()
            self.refresh_probe_selector()
            self.update_calibration_label()
            self.slices.plotter.camera_position = camera_position
            self.slices.plotter.render()
            super().setWindowModified(index != self._clean_history_index)
            self._refresh_history_actions()
        finally:
            self._restoring_history = False

    @guarded
    def undo(self, checked=False):
        self._restore_history(self._history_index - 1)

    @guarded
    def redo(self, checked=False):
        self._restore_history(self._history_index + 1)

    def _add_probe(self, geometry, mapping, mark_modified=True):
        number = 1
        ids = {probe.id for probe in self.probes}
        while f"probe_{number}" in ids:
            number += 1
        probe = ProbeInstance(f"probe_{number}", geometry, mapping)
        probe.pose = canonical_pose(geometry, probe.pose, probe.selected_shank_id)
        self.probes.append(probe)
        self.surface_pending_probes.add(probe.id)
        self.place_pending_probes_on_surface()
        self.current_probe_id = probe.id
        self.refresh_probe_selector()
        if mark_modified:
            self.setWindowModified(True)

    @staticmethod
    def probe_label(probe):
        number = probe.id.removeprefix("probe_")
        return f"{number} · {probe.geometry.name}"

    def refresh_probe_selector(self):
        self.probe_selector.blockSignals(True)
        self.summary_selector.blockSignals(True)
        self.probe_selector.clear()
        self.summary_selector.clear()
        # Keep each probe's views and zoom while entries are reordered/removed.
        while self.summary_pages.count():
            self.summary_pages.removeWidget(self.summary_pages.widget(0))
        valid_ids = {probe.id for probe in self.probes}
        for probe_id in list(self.probe_summaries):
            if probe_id not in valid_ids:
                self.probe_summaries.pop(probe_id).deleteLater()
        for index, probe in enumerate(self.probes):
            label = self.probe_label(probe)
            for selector in (self.probe_selector, self.summary_selector):
                selector.addItem(label, probe.id)
                selector.setItemData(index, label, Qt.ToolTipRole)
            if (probe.id not in self.probe_summaries or
                    self.probe_summaries[probe.id].probe.geometry is not probe.geometry):
                old_summary = self.probe_summaries.pop(probe.id, None)
                if old_summary is not None:
                    old_summary.deleteLater()
                summary = ProbeSummary(probe)
                summary.selectRequested.connect(lambda: self.workspace_tabs.setCurrentIndex(1))
                summary.importRequested.connect(self.import_channel_map)
                summary.exportRequested.connect(self.export_channel_map)
                summary.siteToggled.connect(lambda site, active, probe_id=probe.id:
                                            self.set_channel_active(probe_id, site, active))
                self.probe_summaries[probe.id] = summary
            self.summary_pages.addWidget(self.probe_summaries[probe.id])
        index = next((i for i, p in enumerate(self.probes) if p.id == self.current_probe_id),
                     0 if self.probes else -1)
        self.probe_selector.setCurrentIndex(index)
        self.summary_selector.setCurrentIndex(index)
        self.probe_selector.blockSignals(False)
        self.summary_selector.blockSignals(False)
        self.select_probe(index)

    def refresh_probe_eye(self):
        probe = self.selected_probe
        visible = probe.visible if probe else False
        self.probe_eye.blockSignals(True)
        self.probe_eye.setChecked(visible)
        self.probe_eye.setToolTip("Hide selected probe and drive in 3D" if visible else
                                  "Show selected probe and drive in 3D")
        self.probe_eye.blockSignals(False)
        self.probe_eye.setEnabled(probe is not None and not self.busy)

    @guarded
    def toggle_probe_visibility(self, checked=False):
        probe = self.selected_probe
        if probe is None or self.busy:
            self.refresh_probe_eye()
            return
        probe.visible = not probe.visible
        self.refresh_probe_eye()
        self.slices.outline.show_probes(self.probes, probe, self.frame)
        self.setWindowModified(True)

    def refresh_favorite_button(self):
        probe = self.selected_probe
        self.favorite_star.setVisible(probe is not None)
        favorite = probe is not None and self.favorite_probes.contains(probe.geometry)
        self.favorite_star.setChecked(favorite)
        self.favorite_star.setText("★" if favorite else "☆")
        action = "Remove from Favorite probes" if favorite else "Add to Favorite probes"
        self.favorite_star.setToolTip(f"{self.probe_label(probe)}\n{action}" if probe else action)

    @guarded
    def toggle_favorite(self, probe):
        if probe is None:
            return
        try:
            self.favorite_probes.toggle(probe.geometry, probe.channel_map)
        finally:
            self.refresh_favorite_button()

    @guarded
    def show_favorites(self, checked=False):
        dialog = FavoriteProbesDialog(self.favorite_probes.entries, self)
        accepted = dialog.exec() == QDialog.Accepted
        key = dialog.selected_key
        dialog.deleteLater()
        if accepted and key is not None:
            self.import_favorite(key)

    @guarded
    def import_favorite(self, key):
        geometry, mapping = self.favorite_probes.load(key)
        self.confirm_probe_import(geometry, mapping)

    def select_summary(self, index):
        if 0 <= index < len(self.probes):
            self.probe_selector.setCurrentIndex(index)

    @guarded
    def select_probe(self, index=None):
        if index is None:
            index = self.probe_selector.currentIndex()
        probe_id = self.probe_selector.itemData(index)
        previous_id = self.current_probe_id
        self.current_probe_id = probe_id
        self.summary_selector.blockSignals(True)
        self.summary_selector.setCurrentIndex(index if self.probes else -1)
        self.summary_selector.blockSignals(False)
        self.summary_pages.setCurrentIndex(index if self.probes else -1)
        for selector in (self.probe_selector, self.summary_selector):
            selector.setToolTip(selector.currentText())
        self.refresh_favorite_button()
        self.refresh_probe_eye()
        self.shank_selector.blockSignals(True)
        self.shank_selector.clear()
        if self.selected_probe:
            for shank in sorted({contact.shank_id for contact in self.geometry.contacts}):
                self.shank_selector.addItem(f"Shank {shank}", shank)
            self.shank_selector.setCurrentIndex(self.shank_selector.findData(self.selected_probe.selected_shank_id))
        self.refresh_pose_controls()
        self.shank_selector.blockSignals(False)
        self.refresh_headstage()
        self.recompute(fit=True)
        if probe_id != previous_id and self._history_index >= 0 and not self._restoring_history:
            self.setWindowModified(True)

    def refresh_headstage(self):
        probe = self.selected_probe
        self.headstage_selector.set_probe(probe.geometry if probe else None, probe.channel_map if probe else None)
        self.headstage_label.setText(probe.geometry.metadata.get("connection_label", "Headstage") if probe else "Headstage")
        self.headstage_row.setVisible(bool(probe and probe.geometry.metadata.get("headstage_profiles")))

    @guarded
    def change_headstage(self, index):
        probe = self.selected_probe
        if probe is None or self.headstage_selector.itemData(index) == "saved":
            return
        mapping = headstage_map(probe.geometry, self.headstage_selector.itemData(index))
        geometry = with_package_base(probe.geometry, mapping)
        if probe.drive is not None and is_acute_package(geometry):
            self.refresh_headstage()
            raise ValueError("Detach the microdrive before selecting an acute probe package.")
        probe.channel_map = mapping
        probe.geometry = geometry
        self.refresh_headstage()
        self.recompute()
        self.setWindowModified(True)

    def refresh_pose_controls(self):
        probe = self.selected_probe
        mount = probe.drive if probe and isinstance(probe.drive, DriveMount) else None
        self.drive_travel.blockSignals(True)
        self.drive_travel_slider.blockSignals(True)
        maximum = MODELS[mount.model_id].travel_mm if mount else 0
        self.drive_travel.setRange(0, maximum)
        self.drive_travel.setValue(mount.travel_mm if mount else 0)
        self.drive_travel_slider.setRange(0, round(maximum * 1000))
        self.drive_travel_slider.setValue(round(mount.travel_mm * 1000) if mount else 0)
        self.drive_travel.blockSignals(False)
        self.drive_travel_slider.blockSignals(False)
        displayed = (reference_pose(probe.geometry, probe.pose, probe.selected_shank_id)
                     if probe else ImplantPose())
        surface = (shank_surface_reference(probe.geometry, probe.pose, probe.selected_shank_id,
                                           self.atlas, self.frame) if probe else None)
        unavailable = ("Load atlas" if self.atlas is None else
                       "Set Bregma" if self.frame is None else "No surface")
        unavailable_hint = ("Load an atlas to place probes." if self.atlas is None else
                            "Bregma is not set for this atlas. Open Bregma settings."
                            if self.frame is None else
                            "No annotated surface along this shank's axis. Adjust AP/ML or tilt.")
        values = asdict(displayed)
        if surface is not None:
            values["ap_mm"], values["ml_mm"] = surface.entry_mm[:2]
            values["dv_mm"], values["depth_mm"] = surface.dv_mm, surface.depth_mm
        # Controls use left-positive ML; saved poses retain right-positive ML.
        values["ml_mm"] = -values["ml_mm"]
        values["ap_tilt_deg"], values["ml_tilt_deg"], values["roll_deg"] = pose_axis_tilts(displayed)
        for name, control in self.controls.items():
            control.blockSignals(True)
            value = values[name]
            if name in ("dv_mm", "depth_mm"):
                control.setSpecialValueText(unavailable if surface is None else "")
                value = control.minimum() if surface is None else value
                control.setEnabled(surface is not None)
            control.setValue(value)
            control.blockSignals(False)
        self.controls["ap_mm"].setToolTip("Entry coordinate of the reference shank, relative to Bregma")
        self.controls["ml_mm"].setToolTip(
            "Entry coordinate of the reference shank, relative to Bregma: "
            "positive = anatomical left, negative = anatomical right")
        self.controls["dv_mm"].setToolTip(
            "Vertical tip depth from this shank's insertion-axis intersection with the brain surface. "
            "Editing DV adjusts insertion depth along the current axis; positive = ventral."
            if surface is not None else unavailable_hint)
        self.controls["depth_mm"].setToolTip(
            "Distance along this shank's axis from the brain surface: negative before entry, "
            "zero at the surface, positive after entry. Editing moves the whole probe."
            if surface is not None else unavailable_hint)
        self.controls["ap_tilt_deg"].setToolTip("Sagittal tilt: positive = anterior, negative = posterior")
        self.controls["ml_tilt_deg"].setToolTip("Tilt out of the sagittal plane: positive = anatomical left, negative = anatomical right")
        self.controls["roll_deg"].setToolTip("Rotation about the tilted probe axis")

    def entry_surface_dv(self, entry):
        if self.atlas is None or self.frame is None:
            return None
        return brain_surface_dv_mm(self.atlas, self.frame, entry.ap_mm, entry.ml_mm)

    def place_pending_probes_on_surface(self):
        if self.atlas is None or self.frame is None:
            return
        for probe in self.probes:
            if probe.id not in self.surface_pending_probes:
                continue
            entry = reference_pose(probe.geometry, probe.pose, probe.selected_shank_id)
            surface = self.entry_surface_dv(entry)
            if surface is not None:
                entry.dv_mm += surface
                origin = insertion_surface_entry_mm(self.atlas, self.frame,
                    [entry.ap_mm, entry.ml_mm, entry.dv_mm], insertion_direction(entry))
                probe.pose = (canonical_pose(probe.geometry, entry, probe.selected_shank_id) if origin is None else
                              pose_at_shank_insertion(probe.geometry, entry, probe.selected_shank_id,
                                                      origin, entry.depth_mm))
            self.surface_pending_probes.discard(probe.id)

    @guarded
    def select_shank(self, index=None):
        if self.selected_probe and self.shank_selector.currentData() is not None:
            self.selected_probe.selected_shank_id = self.shank_selector.currentData()
            self.refresh_pose_controls()
            self.recompute()
            self.setWindowModified(True)

    @guarded
    def remove_probe(self, index):
        probe_id = self.probe_selector.itemData(index)
        if probe_id is None:
            return
        self.probes = [probe for probe in self.probes if probe.id != probe_id]
        self.surface_pending_probes.discard(probe_id)
        if self.current_probe_id == probe_id:
            self.current_probe_id = self.probes[min(index, len(self.probes) - 1)].id if self.probes else None
        self.refresh_probe_selector()
        self.setWindowModified(True)

    def queue_mask_opacity(self, value):
        self.mask_opacity_label.setText(f"{value}%")
        if not self.mask_opacity_timer.isActive():
            self.mask_opacity_timer.start()

    @guarded
    def select_regions(self, checked=False):
        dialog = RegionDialog(self.atlas.structures, self.selected_mask_ids,
                              self.atlas.name, self, available_ids=self.available_region_ids)
        if dialog.exec() == QDialog.Accepted:
            self.selected_mask_ids = dialog.selected_ids
            self.update_region_mask()
        dialog.deleteLater()

    def update_region_mask(self, *_):
        self.mask_opacity_timer.stop()
        self.slices.outline.select_regions(self.selected_mask_ids)
        self.slices.outline.set_region_opacity(self.mask_opacity.value() / 100)
        self.slices.set_mask(self.selected_mask_ids, True, self.mask_opacity.value() / 100, expand=False)
        self.slices.show_probes(self.atlas, self.frame, self.probes, self.selected_probe)
        self.probe_plane.set_mask(self.slices.mask_colors, self.mask_opacity.value() / 100)

    def refresh_enabled(self):
        self.load_button.setEnabled(not self.busy)
        self.storage_action.setEnabled(not self.busy)
        self.probe_selector.setEnabled(bool(self.probes) and not self.busy)
        self.add_probe_button.setEnabled(not self.busy)
        self.favorites_button.setEnabled(not self.busy)
        self.favorite_star.setEnabled(self.selected_probe is not None and not self.busy)
        self.summary_selector.setEnabled(bool(self.probes) and not self.busy)
        self.shank_selector.setEnabled(self.selected_probe is not None and not self.busy)
        self.calibrate_button.setEnabled(self.atlas is not None and not self.busy)
        self.regions_button.setEnabled(self.atlas is not None and not self.busy)
        self.mask_opacity.setEnabled(self.atlas is not None and not self.busy)
        self.skull_action.setEnabled(self.frame is not None and not self.busy)
        self.hardware_action.setEnabled(self.frame is not None and not self.busy)
        self.craniotomy_action.setEnabled(self.skull is not None and self.frame is not None and not self.busy)
        self.skull_check.setEnabled(self.frame is not None and not self.busy)
        self.skull_check.setToolTip((
            "Load an atlas and set Bregma first." if self.frame is None else
            "Click to import a skull surface." if self.skull is None else
            "CT reference; approximate alignment / scale. Red: Bregma; blue: Lambda."
            if self.skull.reference_info else
            f"{self.skull.source_name}. Approximate shape for placement planning." if self.skull.approximate else
            "Show or hide the skull.") + (
                "\nSome cut faces are unavailable because the source surface has open contours."
                if self.slices.outline.skull_wall_incomplete else ""))
        ready = all(x is not None for x in (self.atlas, self.frame, self.geometry, self.mapping))
        self.pose_box.setEnabled(self.selected_probe is not None and not self.busy)
        acute = self.selected_probe is not None and is_acute_package(self.selected_probe.geometry)
        self.drive_button.setEnabled(self.selected_probe is not None and not self.busy
                                     and (not acute or self.selected_probe.drive is not None))
        self.drive_button.setToolTip("Microdrive mounting is for chronic probe packages." if acute else "")
        self.drive_travel_row.setVisible(self.selected_probe is not None and isinstance(self.selected_probe.drive, DriveMount))
        self.drive_travel_row.setEnabled(not self.busy)
        self.headstage_row.setEnabled(not self.busy)
        self.probe_page.setVisible(self.selected_probe is not None)
        for action in self.actions:
            action.setEnabled(not self.busy)
        for action in self.actions[1:]:
            action.setEnabled(ready and not self.busy)
        for summary in self.probe_summaries.values():
            if is_neuropixels(summary.probe.geometry):
                summary.table.setEnabled(not self.busy and self.channel_worker is None)
        self.refresh_probe_eye()
        self._refresh_history_actions()

    def discard_changes(self):
        if not self.isWindowModified():
            return True
        answer = question(self, "Unsaved plan", "Save changes before continuing?",
            QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Save)
        return answer == QMessageBox.Discard or (answer == QMessageBox.Save and self.save_project())

    @guarded
    def configure_data_folders(self):
        dialog = DataFoldersDialog(saved_paths() or active_paths() or default_paths(), self)
        if dialog.exec() == QDialog.Accepted:
            QMessageBox.information(self, "Data folder saved",
                "Restart Atlaxis to use this folder. The current plan and data have not been moved.")
        dialog.deleteLater()

    @guarded
    def open_data_folder(self, atlas=False):
        paths = active_paths()
        if paths is not None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(paths.atlases if atlas else paths.root)))

    @guarded
    def start_atlas(self, checked=False):
        from .atlas_dialog import AtlasDialog

        current = self.atlas.name if self.atlas is not None else "whs_sd_rat_39um"
        dialog = AtlasDialog(current, self, current_version=self.atlas.version if self.atlas is not None else None)
        accepted = dialog.exec() == QDialog.Accepted
        name = dialog.selected_name
        version = dialog.selected_version
        dialog.deleteLater()
        if not accepted:
            return
        if not name:
            raise ValueError("Enter a BrainGlobe atlas name.")
        if self.atlas is not None and not self.discard_changes():
            return
        self.pending_plan = None
        self.begin_load(name, version)

    def begin_load(self, name, version=None):
        if not name:
            raise ValueError("Enter a BrainGlobe atlas name.")
        self.pre_load_modified = self.isWindowModified()
        self.busy = True
        self.loading_progress.show()
        self.refresh_enabled()
        self.statusBar().showMessage(f"Loading {name}… first download can take several minutes.")
        self.worker = AtlasLoader(name, version, self)
        self.worker.loaded.connect(self.atlas_loaded)
        self.worker.failed.connect(self.atlas_failed)
        self.worker.progress.connect(self.statusBar().showMessage)
        self.worker.finished.connect(self.load_finished)
        self.worker.start()

    @guarded
    def atlas_loaded(self, atlas, meshes, outline, automatic_skull):
        self.reference_skull = automatic_skull
        plan = self.pending_plan
        if plan and (plan.coordinates.orientation != atlas.orientation or
                     not np.array_equal(plan.coordinates.resolution_um, atlas.resolution_um)):
            raise ValueError("Project calibration does not match the loaded atlas coordinate system.")
        same_atlas = (self.atlas is not None and self.atlas.name == atlas.name
                      and self.atlas.version == atlas.version)
        self.atlas = atlas
        self.available_region_ids = set(meshes) & brain_display_region_ids(atlas)
        if not same_atlas:
            self.selected_mask_ids = self.available_region_ids - default_hidden_regions(atlas)
        else:
            self.selected_mask_ids.intersection_update(self.available_region_ids)
        self.slices.set_region_meshes(meshes, atlas.structures)
        self.slices.set_brain_outline(outline)
        if plan:
            self.frame, self.calibration_source = plan.coordinates, "Saved project Bregma"
        elif not same_atlas or self.frame is None:
            self.frame = atlas_default_coordinates(atlas)
            self.calibration_source = (
                "Allen CCF estimated Bregma · skull-level axes" if atlas.name.startswith("allen_mouse_")
                else "Waxholm Bregma preset · landmark-leveled axes") if self.frame else ""
        self.atlas_name.setText(atlas.name)
        resolution = " × ".join(f"{value:g}" for value in atlas.resolution_um)
        missing = sorted(rid for rid, region in atlas.structures.items() if region.get("metadata_missing"))
        notice = f" · {len(missing)} region(s) missing metadata" if missing else ""
        self.atlas_info.setText(f"Loaded · {resolution} µm voxels{notice}")
        self.atlas_info.setToolTip(f"{atlas.name} · v{atlas.version}\n"
                                  f"Shape: {atlas.annotation.shape}\nOrigin: {atlas.orientation}"
                                  + ("\nUnknown region labels: " + ", ".join(map(str, missing))
                                     + "\nOriginal annotation IDs are preserved; anatomical metadata is unavailable."
                                     if missing else ""))
        if plan:
            self.probes = plan.probes
            self.skull = automatic_skull if plan.use_default_skull else plan.skull
            self.hardware = plan.hardware
            self.surface_pending_probes.clear()
            self.current_probe_id = plan.selected_probe_id
            self.save_path = self.pending_path
        else:
            self.save_path = None
            if not same_atlas:
                self.skull = automatic_skull
                self.hardware = []
        self.slices.outline.set_hardware(self.hardware, self.frame)
        self.render_skull(self.skull)
        self.sync_skull_controls()
        self.place_pending_probes_on_surface()
        self.refresh_probe_selector()
        self.update_region_mask()
        self.update_calibration_label()
        dirty = self.pre_load_modified if plan is None else False
        self._reset_history(clean=not dirty)
        super().setWindowModified(dirty)
        self.statusBar().showMessage("Atlas ready · Bregma loaded." if self.frame else
                                     "Atlas loaded. No Bregma preset is available; open Bregma settings.")

    def atlas_failed(self, message):
        self.statusBar().showMessage("Atlas loading failed; previous plan retained.")
        QMessageBox.critical(self, "Atlas loading failed", message)

    def load_finished(self):
        self.worker.deleteLater()
        self.worker = None
        self.pending_plan = None
        self.busy = False
        self.loading_progress.hide()
        self.refresh_enabled()

    @guarded
    def calibrate(self, checked=False):
        if self.frame and self.calibration_source.startswith("Allen CCF"):
            registration_hint = ("The Allen CCF estimated Bregma preset is applied automatically. "
                                 "It is a coordinate estimate, not individual-animal registration. ")
        elif self.frame and self.calibration_source.startswith("Waxholm"):
            registration_hint = "The Waxholm atlas preset is applied automatically, so normally no edit is needed. "
        elif self.frame:
            registration_hint = "This atlas already has a saved or custom Bregma origin. "
        else:
            registration_hint = "This atlas has no automatic Bregma preset; enter a verified landmark position. "
        if self.frame and self.frame.pitch_correction_deg:
            registration_hint += (f"A {self.frame.pitch_correction_deg:g}° skull-level pitch correction is active "
                                  "and is retained when editing the origin. ")
        dialog = CoordinateDialog("Bregma — coordinate origin",
            "Bregma sets atlas registration and the AP/ML origin. The probe's DV is measured "
            "from the local brain surface. " + registration_hint +
            "Change these values only for a verified custom registration. "
            "These are the origin's atlas XYZ positions, not probe coordinates.",
            ["Atlas x (µm)", "Atlas y (µm)", "Atlas z (µm)"],
            self.frame.bregma_atlas_um if self.frame else None, parent=self)
        if dialog.exec() != QDialog.Accepted:
            return
        self.frame = (replace(self.frame, bregma_atlas_um=dialog.values) if self.frame else
                      AtlasCoordinates(self.atlas.resolution_um, self.atlas.orientation, dialog.values))
        self.calibration_source = "Custom Bregma"
        self.place_pending_probes_on_surface()
        self.refresh_pose_controls()
        self.update_calibration_label()
        self.rebuild_probe()
        self.setWindowModified(True)

    def update_calibration_label(self):
        if self.frame:
            position = ", ".join(f"{v:.2f}" for v in um_to_mm(self.frame.bregma_atlas_um))
            self.calibration_info.setText("Bregma: estimated Allen CCF preset" if self.calibration_source.startswith("Allen CCF")
                                          else "Bregma: automatic atlas preset" if self.calibration_source.startswith("Waxholm")
                                          else "Bregma: saved origin" if self.calibration_source.startswith("Saved")
                                          else "Bregma: custom origin")
            if self.frame.pitch_correction_deg:
                self.calibration_info.setText(self.calibration_info.text()
                    + f" · {self.frame.pitch_correction_deg:.2f}° pitch")
            scale = self.frame.in_vivo_scale_ap_ml_dv
            if tuple(scale) != (1., 1., 1.):
                self.calibration_info.setText(self.calibration_info.text() + " · in-vivo scale")
            self.calibration_info.setToolTip(f"{self.calibration_source}\nAtlas x/y/z: {position} mm\n"
                f"Skull-level pitch correction: {self.frame.pitch_correction_deg:g}°\n"
                + "Native AP/ML/DV scale: " + ", ".join(f"{value:g}" for value in scale))
        else:
            self.calibration_info.setText("Bregma not set · open Bregma settings")

    @guarded
    def use_atlas_alignment_preset(self, checked=False):
        if self.atlas is None or self.busy:
            return
        preset = atlas_default_coordinates(self.atlas)
        if preset is None:
            raise ValueError("This atlas has no verified alignment preset.")
        # Preserve the chosen origin and physical probe/drive poses when adopting
        # the current population alignment for an older saved plan.
        self.frame = (replace(self.frame, pitch_correction_deg=preset.pitch_correction_deg,
            in_vivo_scale_ap_ml_dv=preset.in_vivo_scale_ap_ml_dv) if self.frame else preset)
        self.refresh_pose_controls()
        self.update_calibration_label()
        self.render_skull(self.skull)
        self.recompute()
        self.setWindowModified(True)
        self.statusBar().showMessage("Atlas alignment applied · Save & Update to retain it")

    @guarded
    def edit_hardware(self, checked=False):
        dialog = HardwareDialog(self.hardware, self)
        dialog.preview.connect(lambda placements: self.slices.outline.set_hardware(placements, self.frame))
        try:
            if dialog.exec() == QDialog.Accepted:
                placements = dialog.placements()
                if placements != self.hardware:
                    self.hardware = placements
                    self.setWindowModified(True)
        finally:
            self.slices.outline.set_hardware(self.hardware, self.frame)
            dialog.deleteLater()

    def render_skull(self, skull, *, fit=False):
        # Imported source arrays are not edited in place. Keep their owner alive
        # so identity keys cannot be reused during successive import previews.
        key = None if skull is None else (
            id(skull.points_mm), id(skull.triangles), tuple(skull.axes),
            tuple(skull.rotation_deg), tuple(skull.translation_mm), skull.scale)
        if key != self._skull_mesh_key:
            mesh = skull.source_mesh(display=True) if skull is not None else None
            self._skull_mesh_key, self._skull_mesh = key, mesh
            self._skull_mesh_source = skull
        self.slices.outline.set_skull(self._skull_mesh, self.frame,
            visible=skull.visible if skull else False, opacity=skull.opacity if skull else 1.0,
            openings=skull.openings if skull else (), landmarks=skull.landmark_points() if skull else {})
        if fit:
            self.slices.fit_views()

    def sync_skull_controls(self):
        self.skull_check.blockSignals(True)
        self.skull_check.setText("Skull (CT ref.)" if self.skull and self.skull.reference_info else
                                "Skull (approx.)" if self.skull and self.skull.approximate else "Skull")
        self.skull_check.setChecked(self.skull.visible if self.skull else False)
        self.skull_check.blockSignals(False)
        self.refresh_enabled()

    def toggle_skull(self, visible):
        if self.skull is None:
            self.sync_skull_controls()
            if visible and self.frame is not None:
                self.edit_skull()
            return
        self.skull.visible = visible
        actor = self.slices.outline.skull_actor
        if actor is not None:
            actor.visibility = visible
            if self.slices.outline.skull_wall_actor is not None:
                self.slices.outline.skull_wall_actor.visibility = visible
            for marker in self.slices.outline.skull_landmark_actors:
                marker.visibility = visible
            self.slices.plotter.render()
        self.setWindowModified(True)

    @guarded
    def edit_skull(self, checked=False):
        dialog = SkullDialog(self.skull, lambda candidate: self.render_skull(candidate, fit=True), self,
                             reference_skull=self.reference_skull)
        try:
            if dialog.exec() == QDialog.Accepted:
                self.skull = dialog.result_skull
                self.setWindowModified(True)
        finally:
            self.render_skull(self.skull)
            self.sync_skull_controls()
            dialog.deleteLater()

    def apply_craniotomy(self, skull):
        self.skull = skull
        self.render_skull(skull)
        self.sync_skull_controls()
        self.setWindowModified(True)
        self.statusBar().showMessage(
            "Craniotomy applied · Some cut faces are unavailable (open source contours)."
            if self.slices.outline.skull_wall_incomplete else "Craniotomy applied")

    @guarded
    def edit_craniotomy(self, checked=False):
        if self.skull is None:
            return
        self.workspace_tabs.setCurrentWidget(self.slices)
        self.slices.set_view("Top")
        basis = self.frame.stereo_to_display_matrix[:3, :3]
        screen_right = np.cross(basis[:, 0], -basis[:, 2])
        ml_sign = float(np.sign(np.dot(screen_right, basis[:, 1])))
        dialog = CraniotomyDialog(self.skull, self.apply_craniotomy, self, ml_sign=ml_sign)
        try:
            dialog.exec()
        finally:
            # Apply already committed; closing drops only unapplied table edits.
            dialog.deleteLater()

    @guarded
    def update_drive_travel(self, value):
        probe = self.selected_probe
        if probe is None or not isinstance(probe.drive, DriveMount) or self.busy:
            return
        mount = replace(probe.drive, travel_mm=value)
        probe.pose = updated_mount_pose(probe.geometry, probe.pose, probe.drive, mount)
        probe.drive = mount
        self.refresh_pose_controls()
        self.recompute()
        self.setWindowModified(True)

    @guarded
    def edit_drive(self, checked=False):
        probe = self.selected_probe
        if probe is None:
            return

        def apply(mount, geometry=None, align_base=False):
            geometry = geometry if geometry is not None else probe.geometry
            probe.pose = updated_mount_pose(geometry, probe.pose, probe.drive, mount, align_base=align_base)
            probe.geometry = geometry
            probe.drive = mount
            self.refresh_pose_controls()
            self.recompute()
            self.setWindowModified(True)

        dialog = DriveDialog(probe, apply, self)
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    @guarded
    def import_geometry(self, checked=False):
        chooser = QFileDialog(self)
        # The native macOS chooser can restore its last directory instead.
        chooser.setOption(QFileDialog.DontUseNativeDialog, True)
        chooser.setWindowTitle("Import probe geometry")
        chooser.setFileMode(QFileDialog.ExistingFile)
        chooser.setNameFilter("Probe geometry (*.json)")
        library_filter = ProbeLibraryFilter(probe_library_path(), chooser)
        chooser.setProxyModel(library_filter)
        chooser.setDirectory(str(probe_import_path()))
        accepted = chooser.exec() == QDialog.Accepted
        filenames = chooser.selectedFiles() if accepted else []
        chooser.deleteLater()
        if not filenames:
            return
        path = Path(filenames[0])
        if path.suffix.lower() == ".mat":
            dialog = CoordinateDialog("Probe-local frame",
                "Specify the physical tip in the file's local coordinates (µm). "
                "Do not substitute the lowest electrode for the physical tip. "
                "x is lateral; y follows the shaft. Missing z means planar; missing shank means one shank. "
                "chanCoords.channel must contain 1-based acquisition IDs.",
                ["Tip x (µm)", "Tip y (µm)", "Tip z (µm)"], probe=True, parent=self)
            if dialog.exec() != QDialog.Accepted:
                return
            geometry, mapping = load_cellexplorer(path, dialog.values,
                                                   1 if dialog.direction.isChecked() else -1)
        else:
            geometry, mapping = load_geometry_json(path)
        self.confirm_probe_import(geometry, mapping)

    def confirm_probe_import(self, geometry, mapping):
        confirmation = ProbeImportDialog(geometry, mapping, self)
        if confirmation.exec() == QDialog.Accepted:
            self._add_probe(confirmation.geometry, confirmation.mapping)
        confirmation.deleteLater()

    def rebuild_probe(self):
        self.recompute(fit=True)

    @guarded
    def update_pose(self, name, value):
        probe = self.selected_probe
        if name == "ml_mm":
            value = -value
        entry = reference_pose(probe.geometry, probe.pose, probe.selected_shank_id)
        surface = shank_surface_reference(probe.geometry, probe.pose, probe.selected_shank_id,
                                          self.atlas, self.frame)
        depth = entry.depth_mm
        if surface is not None:
            entry = replace(entry, ap_mm=surface.entry_mm[0], ml_mm=surface.entry_mm[1],
                            dv_mm=surface.entry_mm[2], depth_mm=0.0)
            depth = surface.depth_mm
        if name in ("dv_mm", "depth_mm"):
            try:
                if surface is None:
                    raise ValueError("Choose an AP/ML and tilt whose insertion axis meets the annotated brain.")
                depth = value
                if name == "dv_mm":
                    vertical = insertion_direction(entry)[2]
                    if abs(vertical) <= 8 * np.finfo(float).eps:
                        if value != 0:
                            raise ValueError("A horizontal probe cannot change DV by insertion. Change the tilt first.")
                        depth = 0.0
                    else:
                        depth = value / vertical
                if not self.controls["depth_mm"].minimum() <= depth <= self.controls["depth_mm"].maximum():
                    raise ValueError("This DV exceeds the insertion depth limits for the current tilt.")
            except ValueError:
                self.refresh_pose_controls()
                raise
            edited = entry
        elif name in ("ap_tilt_deg", "ml_tilt_deg", "roll_deg"):
            angles = dict(zip(("ap_tilt_deg", "ml_tilt_deg", "roll_deg"), pose_axis_tilts(entry)))
            angles[name] = value
            edited = pose_with_axis_tilts(entry, angles["ap_tilt_deg"], angles["ml_tilt_deg"], angles["roll_deg"])
        else:
            values = asdict(entry)
            values[name] = value
            edited = ImplantPose(**values)
        if name in ("ap_mm", "ml_mm"):
            new_surface = self.entry_surface_dv(edited)
            if new_surface is not None:
                edited.dv_mm = new_surface
        origin = [edited.ap_mm, edited.ml_mm, edited.dv_mm]
        if name not in ("dv_mm", "depth_mm") and self.atlas is not None and self.frame is not None:
            # The new axis can cross a different voxel boundary even when its
            # pivot was on the old surface. Preserve signed travel from the new entry.
            new_origin = insertion_surface_entry_mm(self.atlas, self.frame, origin, insertion_direction(edited))
            if new_origin is not None:
                origin = new_origin
        probe.pose = pose_at_shank_insertion(probe.geometry, edited, probe.selected_shank_id,
                                             origin, depth)
        self.refresh_pose_controls()
        self.recompute()
        self.setWindowModified(True)

    def recompute(self, fit=False):
        self.rows = []
        if self.frame and self.atlas:
            for probe in self.probes:
                self.rows.extend(map_contacts(probe.geometry, probe.channel_map, probe.pose,
                                              self.atlas, self.frame, probe.id))
        self.slices.show_probes(self.atlas, self.frame, self.probes, self.selected_probe, fit=fit)
        selected_rows = [row for row in self.rows if row["probe"] == self.current_probe_id]
        self.probe_plane.set_context(self.atlas, self.frame, self.selected_probe, selected_rows,
                                     available_ids=self.available_region_ids)
        for probe in self.probes:
            rows = [row for row in self.rows if row["probe"] == probe.id]
            self.probe_summaries[probe.id].update_probe(probe, rows)
        self.refresh_enabled()
        if self.rows:
            outside = sum(row["region_id"] == -1 for row in self.rows)
            self.statusBar().showMessage(f"{len(self.rows)} sites · {outside} outside atlas")
        elif self.atlas:
            self.statusBar().showMessage("Atlas ready · + to import." if not self.probes else
                                        "Set Bregma to place probes in this atlas.")

    @guarded
    def reset_channel_selection(self):
        probe = self.selected_probe
        if probe is None or not is_neuropixels(probe.geometry) or self.channel_worker is not None:
            return
        probe.channel_map = ChannelMap(n_channels=384)
        self.recompute()
        self.probe_plane.reset_view()
        self.probe_summaries[probe.id].reset_view()
        self.slices.follow_tip()
        self.slices.set_view("Oblique")
        self.slices.plotter.render()
        self.setWindowModified(True)

    @guarded
    def remove_selection_roi(self, roi_id):
        probe = self.selected_probe
        if probe is None or self.channel_worker is not None:
            return
        probe.channel_map = remove_roi(probe.geometry, probe.channel_map, roi_id)
        self.recompute()
        self.setWindowModified(True)
        self.probe_plane.status.setText("ROI removed. Other channel assignments are unchanged.")

    @guarded
    def set_channel_active(self, probe_id, site, active):
        probe = next((probe for probe in self.probes if probe.id == probe_id), None)
        if probe is None:
            return
        if self.busy or self.channel_worker is not None:
            self.probe_summaries[probe_id].fill_table()
            return
        try:
            probe.channel_map = set_site_active(probe.geometry, probe.channel_map, site, active)
        except Exception:
            self.probe_summaries[probe_id].fill_table()
            raise
        self.recompute()
        self.setWindowModified(True)

    @guarded
    def import_channel_map(self):
        probe = self.selected_probe
        if probe is None or not is_neuropixels(probe.geometry):
            return
        filename, _ = QFileDialog.getOpenFileName(self, "Import Neuropixels channel selection", "",
            "Channel maps (*.imro *.json);;IMRO (*.imro);;Atlaxis selection (*.json)")
        if filename:
            path = Path(filename)
            source = path.read_text(encoding="utf-8")
            probe.channel_map = (import_selection(probe.geometry, source) if path.suffix.lower() == ".json"
                else import_imro(probe.geometry, source, probe.channel_map.blueprint))
            self.recompute()
            self.setWindowModified(True)

    @guarded
    def export_channel_map(self):
        probe = self.selected_probe
        if probe is None:
            return
        export_directory = planning_bundle_directory(self.save_path) if self.save_path else planning_path()
        if not is_neuropixels(probe.geometry):
            filename, _ = QFileDialog.getSaveFileName(self, "Export probe coordinates",
                str(export_directory / SUPPORT_DIRECTORY / f"{probe.id}.csv"), "Probe coordinates CSV (*.csv)")
            if filename:
                path = Path(filename)
                if not path.suffix:
                    path = path.with_suffix(".csv")
                self.check_export_destination([path])
                if self.save_path and not self.save_project():
                    return
                path.parent.mkdir(parents=True, exist_ok=True)
                export_contacts(path, [row for row in self.rows if row["probe"] == probe.id])
                self.statusBar().showMessage(f"Exported {path.name}")
            return
        filename, selected_filter = QFileDialog.getSaveFileName(self, "Export Neuropixels channel selection",
            str(export_directory / f"{probe.id}.imro"),
            "IMRO + selection (*.imro);;Selection JSON (*.json);;All channels CSV (*.csv)")
        if not filename:
            return
        suffix = ".json" if "JSON" in selected_filter else ".csv" if "CSV" in selected_filter else ".imro"
        path = Path(filename)
        if not path.suffix:
            path = path.with_suffix(suffix)
        if path.suffix.lower() != suffix:
            raise ValueError(f"Use the {suffix} extension for the selected export format.")
        if suffix == ".imro":
            path = planning_bundle_directory(path) / path.name
        active = active_site_ids(probe.geometry, probe.channel_map)
        files = prepare_channel_export(path, probe, self.rows)
        self.check_export_destination(files)
        companions_exist = any(file.exists() for file in files if file != path)
        if (suffix == ".imro" and len(active) < 384) or companions_exist:
            message = f"Selected targets: {len(active)}/384.\n"
            if suffix == ".imro":
                message += (f"IMRO will record {384 - len(active)} additional channels to fill 384 slots.\n"
                    "CSV includes all 384 channels; is_target marks your ROI selection.\n"
                    "Selection JSON restores only your chosen targets.\n")
            message += "Export updates these files together:\n" + "\n".join(file.name for file in files)
            if self.save_path:
                message += "\nThe open plan and its README will also be saved with the current selection."
            if question(self, "Export channel selection", message,
                    QMessageBox.Ok | QMessageBox.Cancel, QMessageBox.Cancel) != QMessageBox.Ok:
                return
        if self.save_path and not self.save_project():
            return
        write_channel_export(files)
        count = 384 if suffix in (".imro", ".csv") else len(active)
        self.statusBar().showMessage(f"Exported {count} channels · {len(active)} targets · {path.name}")

    def check_export_destination(self, paths):
        if self.save_path is None:
            return
        directory = planning_bundle_directory(self.save_path)
        reserved = {self.save_path.resolve()} | {
            (directory / name).resolve() for name in
            ("bundle_manifest.json", "README.txt", "planned_coordinates.csv", "channel_index.csv", "probes.xml",
             f"{directory.name}.xml", "channelmap.mat", "chanMap.mat", "anatomical_map.csv")}
        reserved.update((directory / SUPPORT_DIRECTORY / name).resolve() for name in
                        ("bundle_manifest.json", "README.txt", "planned_coordinates.csv", "channel_index.csv"))
        reserved.update((directory / folder / f"probe_{number}.{suffix}").resolve()
                        for folder in ("", SUPPORT_DIRECTORY)
                        for number in range(1, len(self.probes) + 1)
                        for suffix in ("channels.xml", "chanCoords.channelInfo.mat"))
        if any(path.resolve() in reserved for path in paths):
            raise ValueError("Choose an export filename that does not replace a saved-plan file.")

    @guarded
    def generate_channels(self, roi_id):
        probe = self.selected_probe
        if probe is None or not is_neuropixels(probe.geometry) or self.channel_worker is not None:
            return
        if self.atlas is None or self.frame is None:
            raise ValueError("Load an atlas before selecting channels from brain regions.")
        existing = active_site_ids(probe.geometry, probe.channel_map)
        rois = [roi for roi in probe.channel_map.rois if roi.registered and not roi.assigned_sites
                and (roi_id is None or roi.id == roi_id)]
        if not rois:
            return
        if len(existing) == 384:
            self.probe_plane.status.setText("All 384 channels are assigned. Remove an ROI or Reset all to free channels.")
            return
        sites = {site for roi in rois for site in roi.sites}
        if not sites - existing:
            self.probe_plane.status.setText("These ROIs contain no new sites. Existing channels are unchanged.")
            return
        allowed_regions = brain_region_ids(self.atlas.structures)
        eligible = {row["contact_id"] for row in self.rows
                    if row["probe"] == probe.id and row["region_id"] in allowed_regions}
        if not (eligible & sites) - existing:
            self.probe_plane.status.setText("No new ROI sites are inside annotated tissue. Existing channels are unchanged.")
            return
        self.channel_previous_active = len(existing)
        self.channel_roi_snapshot = [asdict(roi) for roi in probe.channel_map.rois]
        self.channel_activation_ids = [roi.id for roi in rois]
        self.channel_target = (probe.id, id(probe.geometry), astuple(probe.pose), id(self.atlas),
                               repr(self.frame), id(probe.channel_map))
        self.channel_worker = ChannelSelector(probe.geometry, probe.channel_map, roi_id, eligible, self)
        message = ("Sharing free channels equally across ROIs; existing channels are locked…" if roi_id is None else
                   "Adding ROI channels with NeuroCarto; existing channels are locked…")
        self.channel_progress = QProgressDialog(message, "", 0, 0, self)
        self.channel_progress.setWindowTitle("Channel selection")
        self.channel_progress.setCancelButton(None)
        self.channel_progress.setWindowModality(Qt.WindowModal)
        self.channel_progress.show()
        self.channel_worker.selected.connect(self.channels_selected)
        self.channel_worker.failed.connect(lambda message: QMessageBox.critical(self, "Channel selection", message))
        self.channel_worker.finished.connect(self.channel_selection_finished)
        self.channel_worker.start()
        self.refresh_enabled()

    @guarded
    def channels_selected(self, mapping):
        probe = next((p for p in self.probes if p.id == self.channel_target[0]), None)
        if probe is None or self.channel_target != (probe.id, id(probe.geometry), astuple(probe.pose),
                                                    id(self.atlas), repr(self.frame), id(probe.channel_map)):
            return  # Never apply an obsolete result to another pose or atlas.
        if [asdict(roi) for roi in probe.channel_map.rois] != self.channel_roi_snapshot:
            return
        probe.channel_map = mapping
        self.recompute()
        self.setWindowModified(True)
        count = len(active_site_ids(probe.geometry, mapping))
        added = count - self.channel_previous_active
        counts = ", ".join(f"{roi.name}: {len(roi.assigned_sites)}" for roi in mapping.rois
                           if roi.id in self.channel_activation_ids)
        self.probe_plane.status.setText(f"Added {added} · {counts}. Existing channels preserved. " +
            ("No free hardware channels match these ROIs." if added == 0 else
             "Counts depend on available sites, density and shared hardware channels."))

    def channel_selection_finished(self):
        self.channel_progress.close()
        self.channel_progress.deleteLater()
        self.channel_worker.deleteLater()
        self.channel_worker = None
        self.refresh_enabled()

    @guarded
    def save_project(self, checked=False, *, save_as=False):
        if not all(x is not None for x in (self.atlas, self.frame, self.geometry, self.mapping)):
            raise ValueError("Load an atlas and geometry, then calibrate Bregma before saving a plan.")
        path = self.save_path
        if path is None or save_as:
            current_directory = planning_bundle_directory(path) if path else None
            parent = current_directory.parent if current_directory else planning_path()
            title = "Save As Different Plan" if save_as else "Save Planning Bundle"
            parent_name = QFileDialog.getExistingDirectory(self,
                f"{title} - Choose parent folder", str(parent))
            if not parent_name:
                return False
            name = f"{current_directory.name}_copy" if current_directory else "implant_plan"
            name, accepted = QInputDialog.getText(self, title, "New plan folder name:", text=name)
            if not accepted:
                return False
            name = name.strip()
            if not name or name in {".", ".."} or Path(name).name != name:
                raise ValueError("Enter a folder name without a path.")
            directory = Path(parent_name) / name
            if save_as and current_directory is not None and directory.resolve() == current_directory.resolve():
                raise ValueError("Choose a new folder name to save a different plan.")
            path = directory / "plan.json"
            if directory.exists() and any(directory.iterdir()):
                if save_as:
                    raise ValueError("This plan folder already contains files. Choose a new folder name.")
                if question(self, "Replace planning bundle",
                        f"Update the plan and companion outputs in {directory}?",
                        QMessageBox.Save | QMessageBox.Cancel, QMessageBox.Cancel) != QMessageBox.Save:
                    return False
        self.save_path = save_planning_bundle(path,
            Plan.from_instances(self.atlas, self.frame, self.probes, self.current_probe_id,
                                skull=self.skull, hardware=self.hardware), self.atlas, self.rows)
        self.setWindowModified(False)
        self.statusBar().showMessage(f"Saved planning bundle · {planning_bundle_directory(self.save_path)}")
        manifest = json.loads((self.save_path.parent / "bundle_manifest.json").read_text(encoding="utf-8"))
        if manifest["channelmap_issues"]:
            QMessageBox.warning(self, "Channelmap unavailable",
                "The plan and anatomical CSV were saved, but channelmap.mat could not be generated:\n\n"
                + "\n".join(manifest["channelmap_issues"])
                + "\n\nSelect confirmed wiring for every hardware input to export the channelmap.")
        return True

    @guarded
    def open_project(self, checked=False):
        filename, _ = QFileDialog.getOpenFileName(self, "Open implantation plan",
            str(planning_path()), "Plan (plan.json)")
        if not filename:
            return
        plan = load_plan(Path(filename))
        if not self.discard_changes():
            return
        # Reject clipping; editing one control preserves all other stored values.
        if any(abs(getattr(probe.pose, field.name)) > 10000
               for probe in plan.probes for field in fields(ImplantPose)):
            raise ValueError("Project pose exceeds the supported numerical control range.")
        self.pending_plan, self.pending_path = plan, Path(filename)
        self.begin_load(plan.atlas_name, plan.atlas_version)

    def reset_camera(self, checked=False):
        self.slices.fit_views()

    def closeEvent(self, event):
        if self.busy or self.channel_worker is not None:
            self.statusBar().showMessage("Background work is still running. Close after it completes.")
            event.ignore()
        elif self.probe_plane.worker is not None:
            self.probe_plane.set_active(False)
            self.probe_plane.worker.finished.connect(self.close)
            self.statusBar().showMessage("Stopping the section worker…")
            event.ignore()
        else:
            self.probe_plane.set_active(False)
            if self.discard_changes():
                self.slices.plotter.close()
                event.accept()
            else:
                self.probe_plane.set_active(self.workspace_tabs.currentIndex() == 1)
                event.ignore()
