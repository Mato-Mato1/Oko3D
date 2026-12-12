"""Make the demo model used for the screenshots in the README.

Writes a small bearing-block assembly (base plate, housing with two covers, shaft
and four bolts) as STEP, and the housing alone plus a modified copy with an extra
lubrication boss for the comparison picture.

Usage: python tools/make_demo_model.py [output folder]   (default: build/demo)
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from OCC.Core.BRepAdaptor import BRepAdaptor_Curve  # noqa: E402
from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse  # noqa: E402
from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon  # noqa: E402
from OCC.Core.BRepFilletAPI import BRepFilletAPI_MakeFillet  # noqa: E402
from OCC.Core.BRepPrimAPI import (  # noqa: E402
    BRepPrimAPI_MakeBox,
    BRepPrimAPI_MakeCylinder,
    BRepPrimAPI_MakePrism,
)
from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Vec  # noqa: E402
from OCC.Core.TopAbs import TopAbs_EDGE  # noqa: E402
from OCC.Core.TopExp import TopExp_Explorer  # noqa: E402
from OCC.Core.TopLoc import TopLoc_Location  # noqa: E402
from OCC.Core.TopoDS import TopoDS_Shape, topods  # noqa: E402
from OCC.Core.XCAFDoc import XCAFDoc_ColorGen, XCAFDoc_DocumentTool  # noqa: E402

from tests.make_test_models import (  # noqa: E402
    _colour,
    _name,
    _new_doc,
    _translation,
    write_single_part_step,
    write_step_doc,
)

PLATE = (140.0, 70.0, 12.0)
HOLES = [(sx * 55.0, sy * 22.0) for sx in (-1, 1) for sy in (-1, 1)]
AXIS_Z = 58.0  # height of the shaft axis
BORE_R = 15.0


def _cut(a: TopoDS_Shape, b: TopoDS_Shape) -> TopoDS_Shape:
    return BRepAlgoAPI_Cut(a, b).Shape()


def _fuse(a: TopoDS_Shape, b: TopoDS_Shape) -> TopoDS_Shape:
    return BRepAlgoAPI_Fuse(a, b).Shape()


def _y_cylinder(r: float, y0: float, length: float, z: float = AXIS_Z) -> TopoDS_Shape:
    return BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0, y0, z), gp_Dir(0, 1, 0)), r, length).Shape()


def _z_cylinder(r: float, x: float, y: float, z0: float, h: float) -> TopoDS_Shape:
    return BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(x, y, z0), gp_Dir(0, 0, 1)), r, h).Shape()


def _round_vertical_edges(shape: TopoDS_Shape, radius: float) -> TopoDS_Shape:
    fillet = BRepFilletAPI_MakeFillet(shape)
    exp = TopExp_Explorer(shape, TopAbs_EDGE)
    while exp.More():
        edge = topods.Edge(exp.Current())
        curve = BRepAdaptor_Curve(edge)
        a, b = curve.Value(curve.FirstParameter()), curve.Value(curve.LastParameter())
        if abs(a.X() - b.X()) < 1e-6 and abs(a.Y() - b.Y()) < 1e-6 and abs(a.Z() - b.Z()) > 1e-6:
            fillet.Add(radius, edge)
        exp.Next()
    return fillet.Shape()


def base_plate() -> TopoDS_Shape:
    """Plate with rounded corners and four bolt holes."""
    sx, sy, sz = PLATE
    plate = BRepPrimAPI_MakeBox(gp_Pnt(-sx / 2, -sy / 2, 0), sx, sy, sz).Shape()
    plate = _round_vertical_edges(plate, 8.0)
    for x, y in HOLES:
        plate = _cut(plate, _z_cylinder(4.5, x, y, -1, sz + 2))
    return plate


def housing(lubrication_boss: bool = False) -> TopoDS_Shape:
    """Pillow-block housing with a through bore along Y."""
    body = BRepPrimAPI_MakeBox(gp_Pnt(-32, -22, PLATE[2]), 64, 44, AXIS_Z - PLATE[2]).Shape()
    body = _fuse(body, _y_cylinder(32.0, -22, 44))
    foot = BRepPrimAPI_MakeBox(gp_Pnt(-44, -22, PLATE[2]), 88, 44, 10).Shape()
    body = _fuse(body, foot)
    if lubrication_boss:
        body = _fuse(body, _z_cylinder(6.0, 0, 0, AXIS_Z + 28, 10))
    return _cut(body, _y_cylinder(BORE_R, -30, 60))


def cover() -> TopoDS_Shape:
    """Ring that closes the bore on one side."""
    ring = _y_cylinder(26.0, 0, 4)
    return _cut(ring, _y_cylinder(BORE_R + 0.5, -1, 6))


def shaft() -> TopoDS_Shape:
    return _y_cylinder(BORE_R - 0.1, -80, 160)


def bolt() -> TopoDS_Shape:
    """M8-like bolt with a hexagonal head; the head sits at z = 0..6, the shank below."""
    poly = BRepBuilderAPI_MakePolygon()
    for i in range(6):
        a = math.radians(60 * i + 30)
        poly.Add(gp_Pnt(7.5 * math.cos(a), 7.5 * math.sin(a), 0))
    poly.Close()
    head = BRepPrimAPI_MakePrism(BRepBuilderAPI_MakeFace(poly.Wire()).Face(), gp_Vec(0, 0, 6)).Shape()
    shank = _z_cylinder(4.0, 0, 0, -20, 20)
    return _fuse(head, shank)


def write_demo_assembly(path: Path) -> None:
    doc = _new_doc()
    st = XCAFDoc_DocumentTool.ShapeTool(doc.Main())
    ct = XCAFDoc_DocumentTool.ColorTool(doc.Main())

    def part(shape: TopoDS_Shape, name: str, rgb: tuple):
        label = st.AddShape(shape, False)
        _name(label, name)
        ct.SetColor(label, _colour(*rgb), XCAFDoc_ColorGen)
        return label

    plate = part(base_plate(), "Base_Plate", (0.36, 0.40, 0.46))
    body = part(housing(), "Housing", (0.95, 0.56, 0.17))
    ring = part(cover(), "Cover", (0.20, 0.22, 0.25))
    axle = part(shaft(), "Shaft", (0.80, 0.82, 0.85))
    screw = part(bolt(), "Bolt_M8", (0.55, 0.57, 0.60))

    housing_group = st.NewShape()
    _name(housing_group, "Housing_Assembly")
    _name(st.AddComponent(housing_group, body, TopLoc_Location()), "Housing")
    _name(st.AddComponent(housing_group, ring, _translation(0, 22, 0)), "Cover:1")
    _name(st.AddComponent(housing_group, ring, _translation(0, -26, 0)), "Cover:2")

    bolt_group = st.NewShape()
    _name(bolt_group, "Bolts")
    for i, (x, y) in enumerate(HOLES, start=1):
        _name(st.AddComponent(bolt_group, screw, _translation(x, y, PLATE[2])), f"Bolt_M8:{i}")

    root = st.NewShape()
    _name(root, "Bearing_Block")
    _name(st.AddComponent(root, plate, TopLoc_Location()), "Base_Plate")
    _name(st.AddComponent(root, housing_group, TopLoc_Location()), "Housing_Assembly")
    _name(st.AddComponent(root, axle, TopLoc_Location()), "Shaft")
    _name(st.AddComponent(root, bolt_group, TopLoc_Location()), "Bolts")
    st.UpdateAssemblies()
    write_step_doc(doc, path)


def main(out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    files = [out_dir / "bearing_block.step", out_dir / "housing.step", out_dir / "housing_modified.step"]
    write_demo_assembly(files[0])
    write_single_part_step(housing(), "Housing", (0.95, 0.56, 0.17), files[1])
    write_single_part_step(housing(True), "Housing", (0.95, 0.56, 0.17), files[2])
    return files


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "build" / "demo"
    for f in main(target):
        print(f)
