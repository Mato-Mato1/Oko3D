"""Registers the built-in file formats. Imported once by :mod:`cadviewer.core.io.base`."""

from cadviewer.core.io.base import register_importer
from cadviewer.core.io.brep import BrepImporter
from cadviewer.core.io.dxf import DxfImporter
from cadviewer.core.io.mesh import mesh_importers
from cadviewer.core.io.xcaf import IgesImporter, StepImporter

register_importer(StepImporter())
register_importer(IgesImporter())
register_importer(BrepImporter())
for _imp in mesh_importers():
    register_importer(_imp)
register_importer(DxfImporter())

from cadviewer.core.io.export import register_builtin_exporters  # noqa: E402

register_builtin_exporters()
