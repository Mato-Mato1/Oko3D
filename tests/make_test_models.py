"""Generate the small test models used by the unit tests and for manual testing.

Run from the project folder:

    python tests/make_test_models.py

All models are written to ``tests/data``. Every model is created with exactly known
dimensions so the tests can check measured values against hand-calculated results.

Models (all dimensions in millimetres):

* ``cube``: a 20 x 20 x 20 cube with one corner at the origin; its top face is red
  in the STEP file (tests per-face colours).
  Volume 8000 mm3, surface area 2400 mm2.
* ``cylinder_hole``: cylinder diameter 30, height 40, with a through hole diameter 10
  along its axis (Z). Volume 8000*pi mm3, area 2000*pi mm2.
* ``cylinder_hole_modified``: the same part with a 6 x 6 x 3 boss added on top, at
  x = 8..14, y = -3..3, z = 40..43. Volume grows by 108 mm3.
* ``assembly``: assembly "TestAssembly" with
  - ``Block_A``: box 40 x 20 x 20 at (0, 0, 0)
  - ``Block_B``: box 40 x 20 x 20 at (30, 0, 0): overlaps Block_A by 10 x 20 x 20 = 4000 mm3
  - sub-assembly ``PinGroup`` with two instances of part ``Pin`` (cylinder diameter 6,
    height 20) standing on top of Block_A at (10, 10, 20) and on top of Block_B at
    (60, 10, 20): both pins touch a block but do not overlap it.

Each model is written as STEP (with names, colours and assembly structure) and as
binary STL. The STEP files use millimetres.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

from OCC.Core.BRep import BRep_Builder
from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
from OCC.Core.BRepMesh import BRepMesh_IncrementalMesh
from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec
from OCC.Core.IFSelect import IFSelect_RetDone
from OCC.Core.Interface import Interface_Static
from OCC.Core.Quantity import Quantity_Color, Quantity_TOC_sRGB
from OCC.Core.STEPCAFControl import STEPCAFControl_Writer
from OCC.Core.STEPControl import STEPControl_AsIs
from OCC.Core.StlAPI import StlAPI_Writer
from OCC.Core.TDataStd import TDataStd_Name
from OCC.Core.TDocStd import TDocStd_Document
from OCC.Core.TopLoc import TopLoc_Location
from OCC.Core.TopoDS import TopoDS_Compound, TopoDS_Shape
from OCC.Core.XCAFDoc import XCAFDoc_ColorGen, XCAFDoc_ColorSurf, XCAFDoc_DocumentTool

DATA_DIR = Path(__file__).resolve().parent / "data"

# Exact reference values used by the tests.
CUBE_SIZE = 20.0
CYL_R, CYL_HOLE_R, CYL_H = 15.0, 5.0, 40.0
BOSS = (8.0, -3.0, 40.0, 6.0, 6.0, 3.0)  # x, y, z, dx, dy, dz
BLOCK = (40.0, 20.0, 20.0)
BLOCK_B_X = 30.0
PIN_R, PIN_H = 3.0, 20.0
PIN_POSITIONS = ((10.0, 10.0, 20.0), (60.0, 10.0, 20.0))


def make_cube() -> TopoDS_Shape:
    """A 20 mm cube with one corner at the origin."""
    return BRepPrimAPI_MakeBox(CUBE_SIZE, CUBE_SIZE, CUBE_SIZE).Shape()


def make_cylinder_hole() -> TopoDS_Shape:
    """Cylinder D30 x 40 with a D10 through hole on the Z axis."""
    outer = BRepPrimAPI_MakeCylinder(CYL_R, CYL_H).Shape()
    hole = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0, 0, -1), gp_Dir(0, 0, 1)), CYL_HOLE_R, CYL_H + 2).Shape()
    return BRepAlgoAPI_Cut(outer, hole).Shape()


def make_cylinder_hole_modified() -> TopoDS_Shape:
    """The cylinder with hole plus a small rectangular boss on the top face."""
    x, y, z, dx, dy, dz = BOSS
    boss = BRepPrimAPI_MakeBox(gp_Pnt(x, y, z), dx, dy, dz).Shape()
    return BRepAlgoAPI_Fuse(make_cylinder_hole(), boss).Shape()


def _translation(x: float, y: float, z: float) -> TopLoc_Location:
    trsf = gp_Trsf()
    trsf.SetTranslation(gp_Vec(x, y, z))
    return TopLoc_Location(trsf)


def _colour(r: float, g: float, b: float) -> Quantity_Color:
    return Quantity_Color(r, g, b, Quantity_TOC_sRGB)


def _new_doc() -> TDocStd_Document:
    return TDocStd_Document("cadviewer-test-doc")


def _name(label, text: str) -> None:
    TDataStd_Name.Set(label, text)


def write_step_doc(doc: TDocStd_Document, path: Path) -> None:
    """Write an XCAF document to STEP in millimetres."""
    Interface_Static.SetCVal("write.step.unit", "MM")
    Interface_Static.SetCVal("write.step.schema", "AP214IS")
    writer = STEPCAFControl_Writer()
    writer.SetColorMode(True)
    writer.SetNameMode(True)
    writer.Transfer(doc, STEPControl_AsIs)
    if writer.Write(str(path)) != IFSelect_RetDone:
        raise RuntimeError(f"Could not write {path}")


def write_single_part_step(
    shape: TopoDS_Shape, name: str, colour: tuple, path: Path, top_face_colour: tuple | None = None
) -> None:
    """Write one named, coloured part to STEP (optionally with a coloured top face)."""
    doc = _new_doc()
    shape_tool = XCAFDoc_DocumentTool.ShapeTool(doc.Main())
    colour_tool = XCAFDoc_DocumentTool.ColorTool(doc.Main())
    label = shape_tool.AddShape(shape, False)
    _name(label, name)
    colour_tool.SetColor(label, _colour(*colour), XCAFDoc_ColorGen)
    if top_face_colour is not None:
        top = _top_face(shape)
        sub = shape_tool.AddSubShape(label, top)
        colour_tool.SetColor(sub, _colour(*top_face_colour), XCAFDoc_ColorSurf)
    write_step_doc(doc, path)


def _top_face(shape: TopoDS_Shape) -> TopoDS_Shape:
    """The face with the highest centre (used to colour the cube's top face)."""
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer

    best, best_z = None, -1e300
    exp = TopExp_Explorer(shape, TopAbs_FACE)
    while exp.More():
        props = GProp_GProps()
        brepgprop.SurfaceProperties(exp.Current(), props)
        z = props.CentreOfMass().Z()
        if z > best_z:
            best, best_z = exp.Current(), z
        exp.Next()
    return best


def write_assembly_step(path: Path) -> None:
    """Write the two-block test assembly with a pin sub-assembly."""
    doc = _new_doc()
    st = XCAFDoc_DocumentTool.ShapeTool(doc.Main())
    ct = XCAFDoc_DocumentTool.ColorTool(doc.Main())

    block = BRepPrimAPI_MakeBox(*BLOCK).Shape()
    pin = BRepPrimAPI_MakeCylinder(PIN_R, PIN_H).Shape()

    block_a = st.AddShape(block, False)
    _name(block_a, "Block_A")
    ct.SetColor(block_a, _colour(0.85, 0.35, 0.25), XCAFDoc_ColorGen)

    # Block_B is its own part (separate prototype) so the BOM lists two blocks.
    block_b = st.AddShape(BRepPrimAPI_MakeBox(*BLOCK).Shape(), False)
    _name(block_b, "Block_B")
    ct.SetColor(block_b, _colour(0.25, 0.5, 0.85), XCAFDoc_ColorGen)

    pin_label = st.AddShape(pin, False)
    _name(pin_label, "Pin")
    ct.SetColor(pin_label, _colour(0.75, 0.75, 0.75), XCAFDoc_ColorGen)

    pin_group = st.NewShape()
    _name(pin_group, "PinGroup")
    for i, (x, y, z) in enumerate(PIN_POSITIONS, start=1):
        comp = st.AddComponent(pin_group, pin_label, _translation(x, y, z))
        _name(comp, f"Pin:{i}")

    root = st.NewShape()
    _name(root, "TestAssembly")
    comp_a = st.AddComponent(root, block_a, TopLoc_Location())
    _name(comp_a, "Block_A")
    comp_b = st.AddComponent(root, block_b, _translation(BLOCK_B_X, 0, 0))
    _name(comp_b, "Block_B")
    comp_g = st.AddComponent(root, pin_group, TopLoc_Location())
    _name(comp_g, "PinGroup")
    st.UpdateAssemblies()
    write_step_doc(doc, path)


def write_stl(shape: TopoDS_Shape, path: Path, deflection: float = 0.01) -> None:
    """Tessellate finely and write binary STL."""
    BRepMesh_IncrementalMesh(shape, deflection, False, 0.1, True)
    writer = StlAPI_Writer()
    writer.SetASCIIMode(False)
    if not writer.Write(shape, str(path)):
        raise RuntimeError(f"Could not write {path}")


def assembly_compound() -> TopoDS_Shape:
    """All assembly parts at their final positions in one compound (for STL)."""
    builder = BRep_Builder()
    comp = TopoDS_Compound()
    builder.MakeCompound(comp)
    builder.Add(comp, BRepPrimAPI_MakeBox(*BLOCK).Shape())
    builder.Add(comp, BRepPrimAPI_MakeBox(gp_Pnt(BLOCK_B_X, 0, 0), *BLOCK).Shape())
    for x, y, z in PIN_POSITIONS:
        builder.Add(
            comp,
            BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(x, y, z), gp_Dir(0, 0, 1)), PIN_R, PIN_H).Shape(),
        )
    return comp


def main(out_dir: Path = DATA_DIR) -> list[Path]:
    """Create all test models in ``out_dir`` and return the written paths."""
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    parts = {
        "cube": (make_cube(), "Cube", (0.6, 0.7, 0.8)),  # top face red, see below
        "cylinder_hole": (make_cylinder_hole(), "CylinderWithHole", (0.8, 0.6, 0.3)),
        "cylinder_hole_modified": (
            make_cylinder_hole_modified(),
            "CylinderWithHole_Modified",
            (0.8, 0.6, 0.3),
        ),
    }
    for stem, (shape, name, colour) in parts.items():
        top = (0.9, 0.1, 0.1) if stem == "cube" else None
        write_single_part_step(shape, name, colour, out_dir / f"{stem}.step", top)
        write_stl(shape, out_dir / f"{stem}.stl")
        written += [out_dir / f"{stem}.step", out_dir / f"{stem}.stl"]
    write_assembly_step(out_dir / "assembly.step")
    write_stl(assembly_compound(), out_dir / "assembly.stl")
    written += [out_dir / "assembly.step", out_dir / "assembly.stl"]
    return written


# Reference values for the tests (mm, mm2, mm3).
EXPECTED = {
    "cube": {"volume": CUBE_SIZE**3, "area": 6 * CUBE_SIZE**2},
    "cylinder_hole": {
        "volume": math.pi * (CYL_R**2 - CYL_HOLE_R**2) * CYL_H,
        "area": 2 * math.pi * (CYL_R + CYL_HOLE_R) * CYL_H + 2 * math.pi * (CYL_R**2 - CYL_HOLE_R**2),
    },
    "assembly_overlap_volume": (BLOCK[0] - BLOCK_B_X) * BLOCK[1] * BLOCK[2],
}
EXPECTED["cylinder_hole_modified"] = {
    "volume": EXPECTED["cylinder_hole"]["volume"] + BOSS[3] * BOSS[4] * BOSS[5],
}

if __name__ == "__main__":
    for p in main(Path(sys.argv[1]) if len(sys.argv) > 1 else DATA_DIR):
        print(p)
