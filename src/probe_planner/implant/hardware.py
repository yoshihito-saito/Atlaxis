"""Rigid placement of packaged NP2 hardware in skull-level coordinates."""

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
import pyvista as pv
from scipy.spatial.transform import Rotation


FIXED_HOLDERS = {
    "np2_holder_resin": "NP2 fixed holder (resin)",
    "np2_holder_metal": "NP2 fixed holder (metal)",
}
HEADCAPS = {
    "mouse_headcap_folding": "Mouse headcap (folding)",
    "mouse_headcap_hinged": "Mouse headcap (pin hinge)",
    # The v15 meshes share the original mouse datum so the same pose preserves the rear edge.
    "mouse_headcap_folding_v15": "Mouse v15 (folding)",
    "mouse_headcap_hinged_v15": "Mouse v15 (pin hinge)",
    "rat_headcap_open": "Rat headcap (open top)",
}
MODELS = {**FIXED_HOLDERS, **HEADCAPS}


@dataclass(frozen=True)
class HardwarePlacement:
    model: str
    position_mm: tuple[float, float, float] = (0., 0., 0.)
    rotation_deg: tuple[float, float, float] = (0., 0., 0.)
    visible: bool = True

    def __post_init__(self):
        if self.model not in MODELS:
            raise ValueError(f"Unknown implant hardware model: {self.model}")
        if type(self.visible) is not bool:
            raise ValueError("Hardware visibility must be boolean.")
        for name in ("position_mm", "rotation_deg"):
            vector = np.asarray(getattr(self, name), dtype=float)
            if vector.shape != (3,) or not np.isfinite(vector).all():
                raise ValueError(f"Hardware {name} requires three finite values.")
            object.__setattr__(self, name, tuple(map(float, vector)))

    def display_matrix(self, frame):
        # Mesh coordinates are AP / right-positive ML / ventral-positive DV in mm.
        rigid = np.eye(4)
        rigid[:3, :3] = Rotation.from_euler("xyz", self.rotation_deg, degrees=True).as_matrix() * 1000.
        rigid[:3, 3] = np.asarray(self.position_mm) * 1000.
        return frame.stereo_to_display_matrix @ rigid


@lru_cache(maxsize=len(MODELS))
def hardware_mesh(model):
    if model not in MODELS:
        raise ValueError(f"Unknown implant hardware model: {model}")
    return pv.read(Path(__file__).resolve().parents[1] / "data" / "hardware" / f"{model}.vtp")
