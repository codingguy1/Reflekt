"""The model library: three starter models, so a first-time user is not faced with
a catalogue. Everything else comes in through Import model.

The backend can replace CATALOGUE with whatever it finds on disk. The UI needs
an id, a name, a category, a line of detail and a mesh (see meshes.py).
"""

import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import meshes

LIBRARY = Path(__file__).parent / "library"


@dataclass
class Model:
    id: str
    name: str
    category: str
    detail: str
    favourite: bool = False
    tris: np.ndarray = field(default=None, repr=False)
    normals: np.ndarray = field(default=None, repr=False)
    height: float = 1.0


def _size(n_bytes):
    return f"{n_bytes / 1e6:.1f} MB" if n_bytes >= 1e6 else f"{max(1, round(n_bytes / 1e3))} KB"


def _count(n):
    return f"{n / 1000:.3g}k" if n >= 1000 else str(n)


def from_path(path, name=None, category="Imported", up=None, turn=0.0):
    """Read a model file. Raises ValueError or OSError if it can't be read.

    Printing files (.stl) are usually drawn with z up, the rest with y up.
    """
    path = Path(path)
    up = up or ("z" if path.suffix.lower() == ".stl" else "y")
    tris, normals = meshes.load(path)
    if len(tris) == 0:
        raise ValueError("The file has no triangles in it.")
    tris, normals, height = meshes.stand(tris, normals, up=up, turn=turn)
    detail = f"{_count(len(tris))} triangles, {_size(path.stat().st_size)}"
    name = name or path.stem.replace("_", " ").replace("-", " ").strip().capitalize() or "Model"
    taken = {m.id for m in CATALOGUE}
    ident = base = path.stem.lower()
    n = 2
    while ident in taken:
        ident, n = f"{base}-{n}", n + 1
    return Model(ident, name, category, detail, False, tris, normals, height)


def _from_file(file, name, category, up="y", turn=0.0):
    return from_path(LIBRARY / file, name, category, up, turn)


def _reflekt_k():
    """The Reflekt K: stem as the mirror, arm and leg as the two rays."""
    stem = [(-0.5, -0.8), (-0.24, -0.8), (-0.24, 0.8), (-0.5, 0.8)]
    arm = [(-0.24, -0.16), (-0.24, 0.16), (0.36, 0.8), (0.66, 0.8)]
    leg = [(-0.1, -0.01), (0.1, 0.2), (0.66, -0.8), (0.36, -0.8)]
    tris, normals, height = meshes.stand(*meshes.prisms([stem, arm, leg], 0.3))
    return Model("reflekt-k", "Reflekt K", "Brand", f"{len(tris)} triangles, built in", False, tris, normals, height)


CATALOGUE = []
CATALOGUE += [
    _from_file("3DBenchy.stl", "Benchy", "Test prints", up="z", turn=math.pi),
    _reflekt_k(),
    _from_file("teapot.obj", "Utah teapot", "Classics", turn=math.pi),
]

CATEGORIES = ["All", "Favourites", "Imported"] + sorted({m.category for m in CATALOGUE})
