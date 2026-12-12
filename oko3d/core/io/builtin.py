"""Registers the built-in file formats. Imported once by :mod:`oko3d.core.io.base`."""

from oko3d.core.io.base import register_importer
from oko3d.core.io.brep import BrepImporter
from oko3d.core.io.dxf import DxfImporter
from oko3d.core.io.mesh import mesh_importers
from oko3d.core.io.xcaf import IgesImporter, StepImporter

register_importer(StepImporter())
register_importer(IgesImporter())
register_importer(BrepImporter())
for _imp in mesh_importers():
    register_importer(_imp)
register_importer(DxfImporter())

from oko3d.core.io.export import register_builtin_exporters  # noqa: E402

register_builtin_exporters()
