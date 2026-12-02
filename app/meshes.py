"""Reads .stl and .obj files into triangles, and stands them on the floor.

A mesh is two float32 arrays of shape (triangles, 3, 3): corner positions and
corner normals. Files that share vertices between faces (most .obj) come out
smooth; files that do not (.stl) come out faceted, which suits printed parts.
"""

from pathlib import Path

import numpy as np


def load(path):
    path = Path(path)
    if path.suffix.lower() == ".stl":
        return _flat(_read_stl(path))
    if path.suffix.lower() == ".obj":
        return _read_obj(path)
    raise ValueError(f"Can't read {path.suffix} files yet. Use .stl or .obj.")


def _read_stl(path):
    data = path.read_bytes()
    count = int(np.frombuffer(data, "<u4", 1, 80)[0]) if len(data) >= 84 else 0
    if len(data) == 84 + count * 50:
        record = np.dtype([("normal", "<f4", 3), ("corners", "<f4", (3, 3)), ("extra", "<u2")])
        return np.frombuffer(data, record, count, 84)["corners"].astype(np.float32)
    # Text .stl: every "vertex x y z" line is one corner.
    corners = [line.split()[1:4] for line in data.decode("ascii", "replace").splitlines()
               if line.lstrip().startswith("vertex")]
    return np.array(corners, np.float32).reshape(-1, 3, 3)


def _read_obj(path):
    points, faces = [], []
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            if line.startswith("v "):
                points.append(line.split()[1:4])
            elif line.startswith("f "):
                ids = [int(part.split("/")[0]) for part in line.split()[1:]]
                ids = [i - 1 if i > 0 else len(points) + i for i in ids]
                for k in range(1, len(ids) - 1):   # fan out anything bigger than a triangle
                    faces.append((ids[0], ids[k], ids[k + 1]))
    points = np.array(points, np.float32)
    faces = np.array(faces, np.int64)
    tris = points[faces]
    # Smooth normals: each vertex takes the area-weighted average of its faces.
    face_normals = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    at_vertex = np.zeros_like(points)
    for corner in range(3):
        np.add.at(at_vertex, faces[:, corner], face_normals)
    return tris, _unit(at_vertex)[faces]


def _flat(tris):
    normals = _unit(np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0]))
    return tris, np.repeat(normals[:, None, :], 3, axis=1)


def _unit(v):
    length = np.linalg.norm(v, axis=-1, keepdims=True)
    return (v / np.where(length == 0, 1, length)).astype(np.float32)


def stand(tris, normals, up="y", turn=0.0):
    """Turn the mesh upright (y up), face it by `turn` radians, centre it over the
    origin with its lowest point on y = 0, and scale it to fit a can 1.8 tall and
    0.95 in radius. Returns (tris, normals, height).
    """
    def rotate(a):
        if up == "z":
            a = np.stack([a[..., 0], a[..., 2], -a[..., 1]], axis=-1)
        c, s = np.cos(turn), np.sin(turn)
        return np.stack([a[..., 0] * c - a[..., 2] * s, a[..., 1], a[..., 0] * s + a[..., 2] * c], axis=-1)

    tris, normals = rotate(tris), rotate(normals)
    flat = tris.reshape(-1, 3)
    low, high = flat.min(axis=0), flat.max(axis=0)
    tris = tris - np.array([(low[0] + high[0]) / 2, low[1], (low[2] + high[2]) / 2], np.float32)
    radius = np.hypot(tris[..., 0], tris[..., 2]).max()
    scale = min(1.8 / (high[1] - low[1]), 0.95 / radius)
    return (tris * scale).astype(np.float32), normals.astype(np.float32), float((high[1] - low[1]) * scale)


def prisms(outlines, depth):
    """Flat outlines in the xy plane (convex, any order of corners) pushed out to
    solid prisms `depth` thick. Used for the Reflekt K."""
    tris = []
    for outline in outlines:
        front = [(x, y, -depth / 2) for x, y in outline]
        back = [(x, y, depth / 2) for x, y in outline]
        n = len(outline)
        for k in range(1, n - 1):
            tris.append((front[0], front[k], front[k + 1]))
            tris.append((back[0], back[k + 1], back[k]))
        for k in range(n):
            a, b = k, (k + 1) % n
            tris.append((front[a], back[a], back[b]))
            tris.append((front[a], back[b], front[b]))
    return _flat(np.array(tris, np.float32))
