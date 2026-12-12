"""Exploded view: how far each part moves away from the assembly centre.

Automatic mode works level by level. Every sub-assembly moves away from the centre
of its parent assembly, and the parts inside a sub-assembly move away from the
sub-assembly's centre, so the structure of the assembly stays recognisable.
Bodies of one part always move together. Manual offsets (parts dragged by the
user) are added on top.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable, Optional, Sequence

import numpy as np

from cadviewer.core.geometry import bounding_box
from cadviewer.core.model import ModelDocument, ModelNode, NodeKind

Vec3 = tuple[float, float, float]
#: (document index, node uid) of a part.
PartKey = tuple[int, str]

#: At 100 % a part is moved 1.5 times its distance from the assembly centre.
SPREAD = 1.5


def key_to_str(key: PartKey) -> str:
    """ "doc:uid" form used in JSON files."""
    return f"{key[0]}:{key[1]}"


def key_from_str(text: str) -> PartKey:
    """Inverse of :func:`key_to_str`."""
    doc, _, uid = text.partition(":")
    return int(doc), uid


def _centre(shapes: Sequence[object]) -> Optional[np.ndarray]:
    box = bounding_box(shapes) if shapes else None
    if box is None:
        return None
    return (np.asarray(box[0], float) + np.asarray(box[1], float)) / 2.0


class ExplodePlan:
    """Explode directions of all parts of a set of documents (computed once)."""

    def __init__(self, directions: dict[PartKey, np.ndarray]) -> None:
        self.directions = directions

    @classmethod
    def build(cls, documents: Iterable[ModelDocument]) -> "ExplodePlan":
        """Compute the explode direction (offset at 100 %) of every part."""
        docs = list(documents)
        centres: dict[int, Optional[np.ndarray]] = {}

        def centre_of(node: ModelNode) -> Optional[np.ndarray]:
            if id(node) not in centres:
                centres[id(node)] = _centre([n.shape for n in node.leaves()])
            return centres[id(node)]

        directions: dict[PartKey, np.ndarray] = {}
        scene_centre = _centre([n.shape for d in docs for n in d.root.leaves()])

        def visit(doc_index: int, node: ModelNode, offset: np.ndarray, spread_children: bool) -> None:
            if node.shape is not None:
                directions[(doc_index, node.uid)] = offset
            here = centre_of(node)
            # children of assemblies move apart; bodies of a part stay together
            spread = spread_children and (node.kind == NodeKind.ASSEMBLY or node.shape is None)
            spread = spread and node.kind not in (NodeKind.PART, NodeKind.BODY)
            for child in node.children:
                child_offset = offset
                c = centre_of(child)
                if spread and here is not None and c is not None:
                    child_offset = offset + (c - here)
                visit(doc_index, child, child_offset, spread_children)

        for i, doc in enumerate(docs):
            start = np.zeros(3)
            c = centre_of(doc.root)
            if len(docs) > 1 and scene_centre is not None and c is not None:
                start = c - scene_centre  # several models in one tab move apart too
            visit(i, doc.root, start, True)
        return cls(directions)

    def offsets(
        self, factor: float, manual: Optional[dict[PartKey, Sequence[float]]] = None
    ) -> dict[PartKey, Vec3]:
        """Displacement of every part at ``factor`` (0..1) plus manual offsets."""
        manual = manual or {}
        result: dict[PartKey, Vec3] = {}
        for key, direction in self.directions.items():
            v = direction * (SPREAD * factor)
            if key in manual:
                v = v + np.asarray(manual[key], float)
            result[key] = (float(v[0]), float(v[1]), float(v[2]))
        return result

    def direction(self, key: PartKey) -> Optional[np.ndarray]:
        """Unit explode direction of a part (None if it does not move automatically)."""
        d = self.directions.get(key)
        if d is None:
            return None
        n = float(np.linalg.norm(d))
        return d / n if n > 1e-9 else None


@dataclass
class ExplodeState:
    """Exploded state of a tab (stored in saved views).

    Attributes:
        factor: Slider position 0..1 (0 = assembled, 1 = fully exploded).
        manual: Extra displacement of parts dragged by hand, mm.
    """

    factor: float = 0.0
    manual: dict[PartKey, Vec3] = field(default_factory=dict)

    @property
    def is_exploded(self) -> bool:
        """True if any part is moved."""
        return self.factor > 1e-9 or any(any(abs(c) > 1e-12 for c in v) for v in self.manual.values())

    def to_dict(self) -> dict[str, Any]:
        """JSON-friendly form."""
        return {"factor": self.factor, "manual": {key_to_str(k): list(v) for k, v in self.manual.items()}}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ExplodeState":
        """Inverse of :meth:`to_dict`."""
        manual = {}
        for k, v in (data.get("manual") or {}).items():
            try:
                manual[key_from_str(k)] = tuple(float(x) for x in v)
            except (TypeError, ValueError):
                continue
        return cls(factor=float(data.get("factor", 0.0)), manual=manual)
