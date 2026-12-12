"""Similarity check: align two models and measure how far their surfaces are apart.

Works on triangle meshes, so any two models can be compared (STEP against STL,
for example). B-rep models additionally get exact volume and area and a topology
comparison (bodies, faces, edges, holes).

How it works:

1. Both surfaces are sampled evenly (``samples`` points each, area weighted).
2. Model B is aligned onto model A (A never moves):

   * ``auto``: coarse alignment by centre and principal axes (all 24 axis
     orientations are tried, plus "as is"), then refined with ICP (Iterative
     Closest Point) against the exact triangles of A,
   * ``points``: three or more matching point pairs picked by the user
     (least-squares rigid fit), optionally refined with ICP,
   * ``none``: both models already share one coordinate system.

3. For every sample point of A the distance to B is computed, and from B to A.
   The sign says on which side the point lies (outside = material that the other
   model does not have).
4. **Similarity score** = percentage of all sample points (of A and of B) whose
   distance to the other model is within the tolerance. Identical models score
   100 %.
5. Sample points outside the tolerance are grouped into regions, so areas that
   exist only in one model can be listed and highlighted.

All lengths are millimetres. Matrices are 4 x 4 and map points of B onto A.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Optional, Sequence

import numpy as np

from cadviewer.core import geometry
from cadviewer.core.i18n import QT_TRANSLATE_NOOP, Text
from cadviewer.core.jobs import JobError

AUTO, POINTS, NONE = "auto", "points", "none"
ONLY_A, ONLY_B, DIFFERS = "only_a", "only_b", "differs"

#: Default number of sample points per model.
DEFAULT_SAMPLES = 20000
#: The colour map splits triangles to about 1/MAP_DIVISIONS of the model size.
MAP_DIVISIONS = 40
#: At most this many colour-map triangles get an exact distance; above it a subset
#: is computed and the rest takes the value of the nearest computed triangle.
EXACT_MAP_LIMIT = 150000
#: Never make more colour-map triangles than this (very large meshes stay as they are).
MAP_TRIANGLE_LIMIT = 400000

# colour map: within tolerance, then yellow to red
GREEN = (0.235, 0.796, 0.498)
YELLOW = (0.961, 0.827, 0.227)
RED = (0.941, 0.314, 0.290)


# ---------------------------------------------------------------------------- input
@dataclass
class SurfaceInput:
    """One model to compare.

    Attributes:
        name: Shown in the report.
        vertices, faces: Triangles of all visible parts in global coordinates (mm).
        shapes: B-rep shapes (global) for exact properties and topology; empty for meshes.
        closed: Whether every part is a closed solid or closed mesh (the sign of the
            distance, i.e. added or removed material, is only reliable then).
    """

    name: str
    vertices: np.ndarray
    faces: np.ndarray
    shapes: list = field(default_factory=list)
    closed: bool = True

    @property
    def is_brep(self) -> bool:
        """True for exact (B-rep) models."""
        return bool(self.shapes)


def document_parts(document) -> list[tuple]:
    """The parts of a model document as picklable ``(shape, vertices, faces)`` tuples.

    B-rep parts carry their shape (vertices and faces None); mesh parts their
    arrays (shape None). Used to send a model to the comparison job.
    """
    parts = []
    for node in document.leaf_nodes():
        if node.mesh is not None:
            parts.append((None, np.asarray(node.mesh.vertices, float), np.asarray(node.mesh.faces, np.int64)))
        elif node.shape is not None:
            parts.append((node.shape, None, None))
    return parts


def surface_from_parts(name: str, parts: Sequence[tuple]) -> SurfaceInput:
    """Collect triangles (and B-rep shapes) from :func:`document_parts`."""
    verts: list[np.ndarray] = []
    tris: list[np.ndarray] = []
    shapes = []
    offset = 0
    closed = True
    meshes_only = True
    for shape, v, f in parts:
        if shape is not None:
            v, f = geometry.triangulation_arrays(shape)
            if not len(f):
                continue  # wires and points (e.g. 2D drawings) have no surface
            shapes.append(shape)
            meshes_only = False
            closed = closed and bool(geometry.solids(shape))
        if v is None or not len(f):
            continue
        verts.append(v)
        tris.append(f + offset)
        offset += len(v)
    if not verts:
        return SurfaceInput(name, np.zeros((0, 3)), np.zeros((0, 3), np.int64), [], False)
    vertices, faces = np.vstack(verts), np.vstack(tris)
    if meshes_only:
        import trimesh

        closed = bool(trimesh.Trimesh(vertices, faces, process=False).is_watertight)
    return SurfaceInput(name, vertices, faces, shapes, closed)


def surface_from_document(document, name: Optional[str] = None) -> SurfaceInput:
    """Collect the triangles (and B-rep shapes) of all parts of a model document."""
    return surface_from_parts(name or document.name, document_parts(document))


@dataclass
class CompareOptions:
    """Settings of a comparison.

    Attributes:
        alignment: :data:`AUTO`, :data:`POINTS` or :data:`NONE`.
        points_a, points_b: Matching points for :data:`POINTS` (same order, at least 3).
        refine: Refine a point alignment with ICP.
        tolerance: Deviations up to this count as equal (mm).
        samples: Sample points per model.
        seed: Random seed (results are repeatable).
    """

    alignment: str = AUTO
    points_a: Sequence[Sequence[float]] = ()
    points_b: Sequence[Sequence[float]] = ()
    refine: bool = True
    tolerance: float = 0.1
    samples: int = DEFAULT_SAMPLES
    seed: int = 1


# ---------------------------------------------------------------------------- results
@dataclass
class ModelFacts:
    """Size and topology of one model (B aligned onto A for the bounding box)."""

    volume: Optional[float] = None
    area: float = 0.0
    size: tuple[float, float, float] = (0.0, 0.0, 0.0)
    bodies: Optional[int] = None
    faces: Optional[int] = None
    edges: Optional[int] = None
    holes: Optional[int] = None
    triangles: int = 0
    is_brep: bool = False


@dataclass
class Region:
    """A group of neighbouring sample points outside the tolerance.

    Attributes:
        kind: :data:`ONLY_A` (material only in A, i.e. removed in B),
            :data:`ONLY_B` (added in B) or :data:`DIFFERS` (side unknown).
        area: Approximate surface area (mm²).
        center: Centre (mm, in A's coordinates).
        size: Bounding box size of the region (mm).
        max_deviation: Largest distance in the region (mm).
    """

    kind: str
    area: float
    center: tuple[float, float, float]
    size: tuple[float, float, float]
    max_deviation: float


@dataclass
class DeviationStats:
    """Distances of one direction (or of both together)."""

    maximum: float = 0.0
    mean: float = 0.0
    rms: float = 0.0
    within: float = 100.0  # percent of the samples within tolerance


@dataclass
class ComparisonResult:
    """Everything a comparison found.

    Attributes:
        transform: 4 x 4 matrix placing B onto A.
        alignment: Method used.
        alignment_rms: RMS distance after alignment (mm, of the inlier points).
        tolerance: Tolerance used (mm).
        score: Similarity score in percent.
        a_to_b, b_to_a, total: Deviation statistics.
        facts_a, facts_b: Size and topology.
        regions: Areas outside the tolerance, largest first.
        a_map, b_map: Colour-map triangles (n, 3, 3) of A and of B (aligned): the
            model's triangles split into small pieces so that local differences
            show even on large flat faces.
        a_map_dev, b_map_dev: Distance of each colour-map triangle (its centre) to
            the other model.
        samples: Sample points per model.
        signed: Whether added/removed material could be told apart.
        a_samples, a_sample_dev, b_samples, b_sample_dev: Sample points (B aligned)
            and their signed distances, kept so the tolerance can be changed
            without comparing again (see :func:`apply_tolerance`).
        area_a, area_b: Surface areas of the triangle meshes (mm²).
    """

    transform: np.ndarray
    alignment: str
    alignment_rms: float
    tolerance: float
    score: float
    a_to_b: DeviationStats
    b_to_a: DeviationStats
    total: DeviationStats
    facts_a: ModelFacts
    facts_b: ModelFacts
    regions: list[Region]
    a_map: np.ndarray
    a_map_dev: np.ndarray
    b_map: np.ndarray
    b_map_dev: np.ndarray
    samples: int
    signed: bool
    a_samples: np.ndarray = field(default_factory=lambda: np.zeros((0, 3), np.float32))
    a_sample_dev: np.ndarray = field(default_factory=lambda: np.zeros(0, np.float32))
    b_samples: np.ndarray = field(default_factory=lambda: np.zeros((0, 3), np.float32))
    b_sample_dev: np.ndarray = field(default_factory=lambda: np.zeros(0, np.float32))
    area_a: float = 0.0
    area_b: float = 0.0

    @property
    def max_deviation(self) -> float:
        """Largest distance found (Hausdorff distance), mm."""
        return self.total.maximum


# ---------------------------------------------------------------------------- transforms
def transform_points(matrix: np.ndarray, points: np.ndarray) -> np.ndarray:
    """Apply a 4 x 4 rigid transform to (n, 3) points."""
    points = np.asarray(points, float)
    return points @ matrix[:3, :3].T + matrix[:3, 3]


def _matrix(rotation: np.ndarray, translation: np.ndarray) -> np.ndarray:
    m = np.eye(4)
    m[:3, :3] = rotation
    m[:3, 3] = translation
    return m


def rigid_from_pairs(
    source: np.ndarray, target: np.ndarray, weights: Optional[np.ndarray] = None
) -> np.ndarray:
    """Least-squares rotation and translation moving ``source`` points onto ``target`` (Kabsch).

    Raises:
        ValueError: fewer than 3 pairs, or the points are (nearly) on one line.
    """
    src, dst = np.asarray(source, float), np.asarray(target, float)
    if len(src) < 3 or len(src) != len(dst):
        raise ValueError("At least three matching point pairs are needed")
    w = np.ones(len(src)) if weights is None else np.asarray(weights, float)
    w = w / w.sum()
    cs, cd = w @ src, w @ dst
    s, d = src - cs, dst - cd
    extent = max(np.linalg.norm(s, axis=1).max(), 1e-12)
    h = (s * w[:, None]).T @ d
    u, sv, vt = np.linalg.svd(h)
    if len(src) == 3 and sv[1] < 1e-9 * extent**2:
        raise ValueError("The points lie on one line")
    sign = np.sign(np.linalg.det(vt.T @ u.T)) or 1.0
    rot = vt.T @ np.diag([1.0, 1.0, sign]) @ u.T
    return _matrix(rot, cd - rot @ cs)


def _axis_rotations() -> list[np.ndarray]:
    """The 24 rotations that map coordinate axes onto coordinate axes."""
    result = []
    for perm in ((0, 1, 2), (1, 2, 0), (2, 0, 1), (0, 2, 1), (2, 1, 0), (1, 0, 2)):
        for signs in np.ndindex(2, 2, 2):
            m = np.zeros((3, 3))
            for row, (col, s) in enumerate(zip(perm, signs)):
                m[row, col] = -1.0 if s else 1.0
            if np.linalg.det(m) > 0:
                result.append(m)
    return result


def _principal_frame(points: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Centre and principal axes (columns, largest spread first, right handed)."""
    center = points.mean(axis=0)
    cov = np.cov((points - center).T)
    values, vectors = np.linalg.eigh(cov)
    axes = vectors[:, np.argsort(values)[::-1]]
    if np.linalg.det(axes) < 0:
        axes[:, 2] *= -1
    return center, axes


# ---------------------------------------------------------------------------- sampling and distances
def _mesh(surface: SurfaceInput):
    import trimesh

    return trimesh.Trimesh(vertices=surface.vertices, faces=surface.faces, process=False, validate=False)


def sample_surface(mesh, count: int, seed: int) -> tuple[np.ndarray, np.ndarray]:
    """``count`` evenly distributed random points on a mesh and their triangle indices."""
    areas = mesh.area_faces
    total = float(areas.sum())
    if total <= 0 or count <= 0:
        return np.zeros((0, 3)), np.zeros(0, dtype=np.int64)
    rng = np.random.default_rng(seed)
    tri = rng.choice(len(areas), size=count, p=areas / total)
    r1, r2 = rng.random(count), rng.random(count)
    flip = r1 + r2 > 1
    r1[flip], r2[flip] = 1 - r1[flip], 1 - r2[flip]
    corners = mesh.triangles[tri]
    points = (
        corners[:, 0]
        + r1[:, None] * (corners[:, 1] - corners[:, 0])
        + r2[:, None] * (corners[:, 2] - corners[:, 0])
    )
    return points, tri


def _split_long_triangles(
    triangles: np.ndarray, normals: np.ndarray, max_edge: float, limit: int = 2_000_000
) -> tuple[np.ndarray, np.ndarray]:
    """Halve triangles at their longest edge until no edge is longer than ``max_edge``.

    Halving the longest edge keeps the pieces compact (long thin triangles of
    cylinders become short ones), which keeps the closest-point search fast.
    """
    done_t, done_n = [], []
    tri, nrm = triangles, normals
    for _ in range(64):
        lengths = np.linalg.norm(tri - np.roll(tri, -1, axis=1), axis=2)  # edge k: corner k -> k+1
        longest = lengths.argmax(axis=1)
        split = lengths[np.arange(len(tri)), longest] > max_edge
        if sum(len(t) for t in done_t) + len(tri) + split.sum() > limit:
            split[:] = False
        done_t.append(tri[~split])
        done_n.append(nrm[~split])
        if not split.any():
            break
        t, n = tri[split], nrm[split]
        order = (longest[split][:, None] + np.arange(3)) % 3
        t = t[np.arange(len(t))[:, None], order]
        mid = 0.5 * (t[:, 0] + t[:, 1])
        tri = np.concatenate(
            [np.stack([t[:, 0], mid, t[:, 2]], axis=1), np.stack([mid, t[:, 1], t[:, 2]], axis=1)]
        )
        nrm = np.concatenate([n, n])
    return np.concatenate(done_t), np.concatenate(done_n)


class _Distances:
    """Exact closest points on a triangle mesh.

    Long triangles are split for the search (so a spatial index of triangle
    centres finds every candidate quickly); the result is exact on the original
    surface. Points whose closest point is on an edge or corner get their side
    from the summed normals of all triangles meeting there, which keeps the
    inside/outside decision right at sharp edges.
    """

    def __init__(self, mesh) -> None:
        from scipy.spatial import cKDTree

        triangles = np.asarray(mesh.triangles, float)
        normals = np.asarray(mesh.face_normals, float)
        lo, hi = triangles.reshape(-1, 3).min(axis=0), triangles.reshape(-1, 3).max(axis=0)
        extent = float(np.linalg.norm(hi - lo)) or 1.0
        # aim for at most ~300k search triangles: split only what is longer than needed
        area = float(mesh.area) or 1.0
        self.triangles, self.normals = _split_long_triangles(
            triangles, normals, max(extent / 30.0, math.sqrt(2.0 * area / 300000.0))
        )
        centers = self.triangles.mean(axis=1)
        self.reach = float(np.linalg.norm(self.triangles - centers[:, None, :], axis=2).max())
        self.tree = cKDTree(centers)
        self.lo = self.triangles.min(axis=1)
        self.hi = self.triangles.max(axis=1)
        self.scale = extent

    def _query(self, points: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Closest point, distance and side (+1 outside, -1 inside) for each point."""
        import trimesh

        points = np.asarray(points, float)
        n = len(points)
        k = min(96, len(self.triangles))
        reach = self.reach + 1e-9 * self.scale
        eps = 1e-7 * self.scale
        near_dist, near = self.tree.query(points, k=k)
        near, near_dist = near.reshape(n, k), near_dist.reshape(n, k)
        # distance to each candidate's bounding box: a cheap lower bound
        box = self._box_distance(points[:, None, :], near)
        # exact distance to the 3 candidates with the nearest boxes: an upper bound
        top = np.argsort(box, axis=1)[:, :3]
        top_tri = np.take_along_axis(near, top, axis=1).ravel()
        top_owner = np.repeat(np.arange(n), top.shape[1])
        top_closest = trimesh.triangles.closest_point(self.triangles[top_tri], points[top_owner])
        bound = np.linalg.norm(top_closest - points[top_owner], axis=1).reshape(n, -1).min(axis=1)
        # a triangle outside the k nearest centres is at least (k-th centre distance - reach)
        # away, so the k nearest are enough when that is farther than the best found
        enough = bound + reach < near_dist[:, -1]
        keep = (box <= bound[:, None] + eps) & enough[:, None]
        tri_parts = [near[keep]]
        owner_parts = [np.nonzero(keep)[0]]
        rest = np.flatnonzero(~enough)
        if len(rest):
            lists = self.tree.query_ball_point(points[rest], bound[rest] + reach, return_sorted=False)
            counts = np.fromiter((len(c) for c in lists), dtype=np.int64, count=len(rest))
            extra = np.fromiter((t for c in lists for t in c), dtype=np.int64, count=int(counts.sum()))
            extra_owner = np.repeat(rest, counts)
            ok = self._box_distance(points[extra_owner], extra) <= bound[extra_owner] + eps
            tri_parts.append(extra[ok])
            owner_parts.append(extra_owner[ok])
        tri, owner = np.concatenate(tri_parts), np.concatenate(owner_parts)
        closest = trimesh.triangles.closest_point(self.triangles[tri], points[owner])
        dist = np.linalg.norm(closest - points[owner], axis=1)
        best = np.full(n, np.inf)
        np.minimum.at(best, owner, dist)
        tie = dist <= best[owner] + 1e-7 * self.scale
        # closest point of each point: the first pair that reaches the minimum
        order = np.flatnonzero(dist <= best[owner])
        chosen = np.empty(n, dtype=np.int64)
        chosen[owner[order[::-1]]] = order[::-1]
        normal_sum = np.zeros((n, 3))
        np.add.at(normal_sum, owner[tie], self.normals[tri[tie]])
        c = closest[chosen]
        side = np.einsum("ij,ij->i", points - c, normal_sum)
        return c, best, np.where(side < 0, -1.0, 1.0)

    def _box_distance(self, points: np.ndarray, tri: np.ndarray) -> np.ndarray:
        """Distance from points to the bounding boxes of triangles (broadcasting)."""
        gap = np.maximum(np.maximum(self.lo[tri] - points, points - self.hi[tri]), 0.0)
        return np.sqrt(np.einsum("...i,...i->...", gap, gap))

    def signed(self, points: np.ndarray, progress=None, chunk: int = 5000) -> np.ndarray:
        """Distance of each point to the mesh; positive = outside (on the normal side)."""
        out = np.zeros(len(points))
        for start in range(0, len(points), chunk):
            _, dist, side = self._query(points[start : start + chunk])
            out[start : start + chunk] = dist * side
            if progress is not None:
                progress(min(start + chunk, len(points)) / max(len(points), 1))
        return out

    def closest(self, points: np.ndarray) -> np.ndarray:
        """Closest points on the mesh."""
        return self._query(points)[0]


def colour_map(
    vertices: np.ndarray, faces: np.ndarray, target: _Distances, progress, seed: int
) -> tuple[np.ndarray, np.ndarray]:
    """Small triangles covering a model and the distance of each to the other model."""
    from scipy.spatial import cKDTree

    triangles = np.asarray(vertices, float)[np.asarray(faces, np.int64)]
    lo, hi = vertices.min(axis=0), vertices.max(axis=0)
    size = float(np.linalg.norm(hi - lo)) or 1.0
    map_tris, _ = _split_long_triangles(
        triangles, np.zeros((len(triangles), 3)), size / MAP_DIVISIONS, limit=MAP_TRIANGLE_LIMIT
    )
    centers = map_tris.mean(axis=1)
    if len(centers) <= EXACT_MAP_LIMIT:
        dev = np.abs(target.signed(centers, progress))
    else:
        rng = np.random.default_rng(seed)
        subset = rng.choice(len(centers), EXACT_MAP_LIMIT, replace=False)
        values = np.abs(target.signed(centers[subset], progress))
        _, nearest = cKDTree(centers[subset]).query(centers)
        dev = values[nearest]
    return map_tris.astype(np.float32), dev.astype(np.float32)


# ---------------------------------------------------------------------------- alignment
def _icp_tree(source: np.ndarray, target: np.ndarray, start: np.ndarray, iterations: int, tree=None):
    """Point-to-point ICP against a point cloud; returns (matrix, trimmed rms)."""
    from scipy.spatial import cKDTree

    tree = tree or cKDTree(target)
    m = start.copy()
    rms = math.inf
    for _ in range(iterations):
        moved = transform_points(m, source)
        dist, idx = tree.query(moved)
        keep = dist <= max(3.0 * np.median(dist), 1e-9)
        if keep.sum() < 3:
            break
        step = rigid_from_pairs(moved[keep], target[idx[keep]])
        m = step @ m
        new_rms = float(np.sqrt(np.mean(dist[keep] ** 2)))
        if abs(rms - new_rms) < 1e-7 * (1 + new_rms):
            rms = new_rms
            break
        rms = new_rms
    moved = transform_points(m, source)
    dist, _ = tree.query(moved)
    keep = dist <= max(3.0 * np.median(dist), 1e-9)
    return m, float(np.sqrt(np.mean(dist[keep] ** 2))) if keep.any() else math.inf


def _icp_exact(source: np.ndarray, target: _Distances, start: np.ndarray, iterations: int, floor: float):
    """ICP against the exact triangles of the target; returns (matrix, rms of inliers).

    The first half of the iterations uses the closest 90 % of the points (so faces
    that start slightly off still take part and pull the model into place); the
    second half only the points near the surface (so real differences, like an
    added boss, do not pull the result).
    """
    m = start.copy()
    rms = math.inf
    for phase, count in ((0, max(iterations // 2, 1)), (1, iterations)):
        rms = math.inf
        for _ in range(count):
            moved = transform_points(m, source)
            closest = target.closest(moved)
            dist = np.linalg.norm(moved - closest, axis=1)
            if phase == 0:
                keep = dist <= np.quantile(dist, 0.9)
            else:
                keep = dist <= max(3.0 * np.median(dist), floor)
            if keep.sum() < 3:
                break
            new_rms = float(np.sqrt(np.mean(dist[keep] ** 2)))
            if new_rms < floor * 1e-3 or abs(rms - new_rms) < 1e-6 * (1 + new_rms):
                rms = min(rms, new_rms)
                break
            rms = new_rms
            m = rigid_from_pairs(moved[keep], closest[keep]) @ m
    return m, rms


def align(
    a_points: np.ndarray, b_points: np.ndarray, a_dist: _Distances, options: CompareOptions, report=None
) -> tuple[np.ndarray, float]:
    """Matrix placing B onto A, and the RMS distance of the aligned inlier points."""
    from scipy.spatial import cKDTree

    diag = float(np.linalg.norm(a_points.max(axis=0) - a_points.min(axis=0))) or 1.0
    floor = max(options.tolerance, diag * 1e-4)
    rng = np.random.default_rng(options.seed)

    def pick(points: np.ndarray, n: int) -> np.ndarray:
        return points if len(points) <= n else points[rng.choice(len(points), n, replace=False)]

    if options.alignment == NONE:
        return np.eye(4), 0.0
    fine = pick(b_points, 1000)
    if options.alignment == POINTS:
        start = rigid_from_pairs(np.asarray(options.points_b, float), np.asarray(options.points_a, float))
        if not options.refine:
            moved = transform_points(start, np.asarray(options.points_b, float))
            return start, float(np.sqrt(np.mean(np.sum((moved - np.asarray(options.points_a)) ** 2, axis=1))))
        return _icp_exact(fine, a_dist, start, 40, floor)

    # automatic: try "as is" and 24 orientations of the principal axes
    coarse_b = pick(b_points, 1500)
    tree = cKDTree(pick(a_points, 6000))
    target = tree.data
    ca, axes_a = _principal_frame(a_points)
    cb, axes_b = _principal_frame(b_points)
    starts = [np.eye(4)]
    for rot in _axis_rotations():
        r = axes_a @ rot @ axes_b.T
        starts.append(_matrix(r, ca - r @ cb))
    coarse_a = tree.data[: min(len(tree.data), 1500)]
    cap = 0.1 * diag

    def fit(m: np.ndarray) -> float:
        """Mean clipped distance in both directions: every point counts, so a fit that
        matches most of the surface but puts some features in the wrong place loses."""
        moved = transform_points(m, coarse_b)
        d_ba, _ = tree.query(moved)
        d_ab, _ = cKDTree(moved).query(coarse_a)
        return float(np.minimum(d_ba, cap).mean() + np.minimum(d_ab, cap).mean())

    scored = []
    for n, start in enumerate(starts):
        if report is not None:
            report.progress(
                0.05 + 0.15 * n / len(starts), Text(QT_TRANSLATE_NOOP("core", "Aligning the models"))
            )
        m, _ = _icp_tree(coarse_b, target, start, 12, tree)
        scored.append((fit(m), n, m))
    scored.sort(key=lambda item: item[0])
    refined = [_icp_tree(coarse_b, target, m, 40, tree)[0] for _, _, m in scored[:5]]
    m = min(refined, key=fit)
    best = _icp_exact(fine, a_dist, m, 20, floor)

    # keep "as is" if it is just as good (avoids moving models that already match)
    def exact_fit(m: np.ndarray) -> float:
        return float(np.minimum(np.abs(a_dist.signed(transform_points(m, fine))), cap).mean())

    if exact_fit(np.eye(4)) <= exact_fit(best[0]) + floor * 0.01:
        return np.eye(4), _icp_exact(fine, a_dist, np.eye(4), 1, floor)[1]
    return best


# ---------------------------------------------------------------------------- facts
def count_holes(shape) -> int:
    """Number of cylindrical holes: concave cylinder faces, grouped by axis and radius."""
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepGProp import BRepGProp_Face
    from OCC.Core.GeomAbs import GeomAbs_Cylinder
    from OCC.Core.gp import gp_Pnt, gp_Vec
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    keys = set()
    exp = TopExp_Explorer(shape, TopAbs_FACE)
    while exp.More():
        face = topods.Face(exp.Current())
        exp.Next()
        surf = BRepAdaptor_Surface(face, True)
        if surf.GetType() != GeomAbs_Cylinder:
            continue
        cyl = surf.Cylinder()
        axis = cyl.Axis()
        u = 0.5 * (surf.FirstUParameter() + surf.LastUParameter())
        v = 0.5 * (surf.FirstVParameter() + surf.LastVParameter())
        pnt, normal = gp_Pnt(), gp_Vec()
        BRepGProp_Face(face).Normal(u, v, pnt, normal)
        loc, d = axis.Location(), axis.Direction()
        p = np.array([pnt.X(), pnt.Y(), pnt.Z()])
        o = np.array([loc.X(), loc.Y(), loc.Z()])
        direction = np.array([d.X(), d.Y(), d.Z()])
        radial = (p - o) - direction * np.dot(p - o, direction)
        if np.dot(radial, [normal.X(), normal.Y(), normal.Z()]) >= 0:
            continue  # outward normal: a boss, not a hole
        if direction[np.argmax(np.abs(direction))] < 0:
            direction = -direction
        foot = o - direction * np.dot(o, direction)
        keys.add(tuple(np.round(np.concatenate([direction, foot, [cyl.Radius()]]), 3)))
    return len(keys)


def _exact_size(shapes: list, matrix: Optional[np.ndarray]) -> Optional[tuple[float, float, float]]:
    """Tight bounding box size of B-rep shapes placed by ``matrix`` (None if it fails)."""
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.gp import gp_Trsf
    from OCC.Core.TopLoc import TopLoc_Location

    box = Bnd_Box()
    loc = None
    if matrix is not None and not np.allclose(matrix, np.eye(4)):
        trsf = gp_Trsf()
        trsf.SetValues(*matrix[0, :4].tolist(), *matrix[1, :4].tolist(), *matrix[2, :4].tolist())
        loc = TopLoc_Location(trsf)
    try:
        for shape in shapes:
            brepbndlib.AddOptimal(shape.Moved(loc) if loc is not None else shape, box, False, False)
    except Exception:  # noqa: BLE001 - fall back to the triangles
        return None
    if box.IsVoid():
        return None
    x0, y0, z0, x1, y1, z1 = box.Get()
    return (x1 - x0, y1 - y0, z1 - z0)


def model_facts(
    surface: SurfaceInput, vertices: np.ndarray, matrix: Optional[np.ndarray] = None
) -> ModelFacts:
    """Volume, area, size and topology of a model.

    The size is the bounding box of the model placed by ``matrix`` (exact for
    B-rep models, from ``vertices`` for meshes).
    """
    from cadviewer.core.properties import brep_properties, combine, mesh_properties

    facts = ModelFacts(triangles=len(surface.faces), is_brep=surface.is_brep)
    if len(vertices):
        facts.size = tuple(float(v) for v in vertices.max(axis=0) - vertices.min(axis=0))  # type: ignore[assignment]
    if surface.is_brep:
        exact = _exact_size(surface.shapes, matrix)
        if exact is not None:
            facts.size = exact
        props = combine(brep_properties(s) for s in surface.shapes)
        facts.bodies = props.solids
        facts.faces = props.faces
        facts.edges = props.edges
        facts.holes = sum(count_holes(s) for s in surface.shapes)
    else:
        props = mesh_properties(surface.vertices, surface.faces)
    facts.volume = props.volume
    facts.area = props.area
    return facts


# ---------------------------------------------------------------------------- regions
def _stats(dist: np.ndarray, tolerance: float) -> DeviationStats:
    if not len(dist):
        return DeviationStats()
    d = np.abs(dist)
    return DeviationStats(
        maximum=float(d.max()),
        mean=float(d.mean()),
        rms=float(np.sqrt(np.mean(d**2))),
        within=float(np.mean(d <= tolerance) * 100.0),
    )


def find_regions(
    a_points: np.ndarray,
    a_dist: np.ndarray,
    a_area: float,
    b_points: np.ndarray,
    b_dist: np.ndarray,
    b_area: float,
    tolerance: float,
    signed: bool,
    limit: int = 20,
) -> list[Region]:
    """Group sample points outside the tolerance into regions (B points already aligned)."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    from scipy.spatial import cKDTree

    out_a, out_b = np.abs(a_dist) > tolerance, np.abs(b_dist) > tolerance
    points = np.vstack([a_points[out_a], b_points[out_b]])
    if not len(points):
        return []
    dist = np.concatenate([np.abs(a_dist[out_a]), np.abs(b_dist[out_b])])
    from_a = np.concatenate([np.ones(out_a.sum(), bool), np.zeros(out_b.sum(), bool)])
    if signed:
        # outside A's surface on B's side means B has material there, and vice versa
        positive = np.concatenate([a_dist[out_a] > 0, b_dist[out_b] > 0])
        kinds = np.where(from_a == positive, 0, 1)  # 0: only in A, 1: only in B
    else:
        kinds = np.zeros(len(points), int)
    spacing_a = math.sqrt(a_area / max(len(a_points), 1))
    spacing_b = math.sqrt(b_area / max(len(b_points), 1))
    radius = 3.0 * max(spacing_a, spacing_b)
    regions: list[Region] = []
    for kind in np.unique(kinds):
        sel = np.flatnonzero(kinds == kind)
        pts = points[sel]
        pairs = cKDTree(pts).query_pairs(radius, output_type="ndarray")
        graph = coo_matrix((np.ones(len(pairs)), (pairs[:, 0], pairs[:, 1])), shape=(len(pts), len(pts)))
        count, labels = connected_components(graph, directed=False)
        for label in range(count):
            members = sel[labels == label]
            if len(members) < 3:
                continue  # isolated points are noise, not a region
            n_a = int(from_a[members].sum())
            area = max(
                n_a * a_area / max(len(a_points), 1), (len(members) - n_a) * b_area / max(len(b_points), 1)
            )
            p = points[members]
            lo, hi = p.min(axis=0), p.max(axis=0)
            name = (ONLY_A, ONLY_B)[kind] if signed else DIFFERS
            regions.append(
                Region(
                    name,
                    float(area),
                    tuple(float(v) for v in (lo + hi) / 2),  # type: ignore[arg-type]
                    tuple(float(v) for v in hi - lo),  # type: ignore[arg-type]
                    float(dist[members].max()),
                )
            )
    regions.sort(key=lambda r: -r.area)
    return regions[:limit]


# ---------------------------------------------------------------------------- job
def compare_models(report, a: SurfaceInput, b: SurfaceInput, options: CompareOptions) -> ComparisonResult:
    """Job function (see :mod:`cadviewer.core.jobs`): align B onto A and measure the deviation."""
    if not len(a.faces) or not len(b.faces):
        raise JobError(Text(QT_TRANSLATE_NOOP("core", "One of the models has no surfaces to compare.")))
    report.progress(0.0, Text(QT_TRANSLATE_NOOP("core", "Sampling the surfaces")))
    mesh_a, mesh_b = _mesh(a), _mesh(b)
    n = max(int(options.samples), 100)
    a_pts, _ = sample_surface(mesh_a, n, options.seed)
    b_pts, _ = sample_surface(mesh_b, n, options.seed + 1)
    if not len(a_pts) or not len(b_pts):
        raise JobError(Text(QT_TRANSLATE_NOOP("core", "One of the models has no surfaces to compare.")))
    dist_a = _Distances(mesh_a)
    try:
        matrix, rms = align(a_pts, b_pts, dist_a, options, report)
    except ValueError as exc:
        raise JobError(
            Text(
                QT_TRANSLATE_NOOP("core", "The picked points cannot be used for alignment: {reason}"),
                reason=str(exc),
            )
        ) from exc

    b_vertices = transform_points(matrix, b.vertices)
    mesh_b_aligned = _mesh(SurfaceInput(b.name, b_vertices, b.faces))
    dist_b = _Distances(mesh_b_aligned)
    b_pts = transform_points(matrix, b_pts)

    def stage(start: float, length: float, message: str):
        text = Text(message)
        return lambda f: report.progress(start + length * f, text)

    a_dev = dist_b.signed(
        a_pts, stage(0.2, 0.2, QT_TRANSLATE_NOOP("core", "Measuring distances from A to B"))
    )
    b_dev = dist_a.signed(
        b_pts, stage(0.4, 0.2, QT_TRANSLATE_NOOP("core", "Measuring distances from B to A"))
    )
    tol = float(options.tolerance)
    a_stats, b_stats = _stats(a_dev, tol), _stats(b_dev, tol)
    total = _stats(np.concatenate([a_dev, b_dev]), tol)
    signed = a.closed and b.closed
    report.progress(0.6, Text(QT_TRANSLATE_NOOP("core", "Finding areas that differ")))
    regions = find_regions(a_pts, a_dev, mesh_a.area, b_pts, b_dev, mesh_b.area, tol, signed)
    a_map, a_map_dev = colour_map(
        a.vertices,
        a.faces,
        dist_b,
        stage(0.65, 0.15, QT_TRANSLATE_NOOP("core", "Colouring model A")),
        options.seed,
    )
    b_map, b_map_dev = colour_map(
        b_vertices,
        b.faces,
        dist_a,
        stage(0.8, 0.15, QT_TRANSLATE_NOOP("core", "Colouring model B")),
        options.seed,
    )
    report.progress(0.95, Text(QT_TRANSLATE_NOOP("core", "Comparing volume and topology")))
    facts_a, facts_b = model_facts(a, a.vertices), model_facts(b, b_vertices, matrix)
    report.progress(1.0, "")
    return ComparisonResult(
        transform=matrix,
        alignment=options.alignment,
        alignment_rms=float(rms),
        tolerance=tol,
        score=total.within,
        a_to_b=a_stats,
        b_to_a=b_stats,
        total=total,
        facts_a=facts_a,
        facts_b=facts_b,
        regions=regions,
        a_map=a_map,
        a_map_dev=a_map_dev,
        b_map=b_map,
        b_map_dev=b_map_dev,
        samples=n,
        signed=signed,
        a_samples=a_pts.astype(np.float32),
        a_sample_dev=a_dev.astype(np.float32),
        b_samples=b_pts.astype(np.float32),
        b_sample_dev=b_dev.astype(np.float32),
        area_a=float(mesh_a.area),
        area_b=float(mesh_b.area),
    )


def compare_parts(
    report, a_name: str, a_parts: list, b_name: str, b_parts: list, options: CompareOptions
) -> ComparisonResult:
    """Job function: like :func:`compare_models`, starting from :func:`document_parts`."""
    report.progress(-1, Text(QT_TRANSLATE_NOOP("core", "Preparing the models")))
    a = surface_from_parts(a_name, a_parts)
    b = surface_from_parts(b_name, b_parts)
    return compare_models(report, a, b, options)


def apply_tolerance(result: ComparisonResult, tolerance: float) -> ComparisonResult:
    """The same comparison evaluated with another tolerance (score, statistics, regions)."""
    from dataclasses import replace

    tol = float(tolerance)
    a_dev, b_dev = result.a_sample_dev.astype(float), result.b_sample_dev.astype(float)
    total = _stats(np.concatenate([a_dev, b_dev]), tol)
    return replace(
        result,
        tolerance=tol,
        a_to_b=_stats(a_dev, tol),
        b_to_a=_stats(b_dev, tol),
        total=total,
        score=total.within,
        regions=find_regions(
            result.a_samples.astype(float),
            a_dev,
            result.area_a,
            result.b_samples.astype(float),
            b_dev,
            result.area_b,
            tol,
            result.signed,
        ),
    )


# ---------------------------------------------------------------------------- colour map
def color_bins(deviation: np.ndarray, tolerance: float, maximum: float, steps: int = 16) -> np.ndarray:
    """Colour step of each value: 0 = within tolerance, 1..steps from just above it to ``maximum``."""
    d = np.abs(np.asarray(deviation, float))
    span = max(maximum - tolerance, 1e-12)
    t = np.clip((d - tolerance) / span, 0.0, 1.0)
    bins = 1 + np.minimum((t * steps).astype(np.int64), steps - 1)
    return np.where(d <= tolerance, 0, bins)


def bin_color(index: int, steps: int = 16) -> tuple[float, float, float]:
    """RGB of a colour step from :func:`color_bins`."""
    if index <= 0:
        return GREEN
    t = (index - 0.5) / steps if steps > 1 else 1.0
    return tuple(float((1 - t) * y + t * r) for y, r in zip(YELLOW, RED))  # type: ignore[return-value]


def deviation_colors(deviation: np.ndarray, tolerance: float, maximum: float) -> np.ndarray:
    """RGB (0..1) per value: green within tolerance, then yellow up to red at ``maximum``."""
    d = np.abs(np.asarray(deviation, float))
    colors = np.empty((len(d), 3))
    colors[:] = GREEN
    out = d > tolerance
    if out.any():
        span = max(maximum - tolerance, 1e-12)
        t = np.clip((d[out] - tolerance) / span, 0.0, 1.0)[:, None]
        colors[out] = (1 - t) * np.array(YELLOW) + t * np.array(RED)
    return colors
