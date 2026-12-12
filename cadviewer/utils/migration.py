"""Carrying over data from the program's earlier name ("CAD Viewer" → "Oko3D").

On the first start under the new name, the settings (window layout, theme, language,
recent files and all other preferences) and the per-user data folder (sidecars of
models in read-only folders, thumbnails of recent files) are copied from the old
location. This happens once; afterwards only the new location is used. The old data
is never changed or deleted.
"""

from __future__ import annotations

import logging
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QCoreApplication, QSettings, QStandardPaths

from cadviewer.app_info import LEGACY_APP_NAME, LEGACY_ORG_NAME

log = logging.getLogger(__name__)

#: Set in the new settings once the migration has run (with or without old data).
DONE_KEY = "migration/legacy_checked"
#: Data folders that are not copied: logs belong to the old program, caches are rebuilt.
SKIPPED_FOLDERS = {"logs", "theme-cache"}


@dataclass
class MigrationResult:
    """What :func:`migrate` did."""

    ran: bool = False  # False when it had already run before
    settings: int = 0  # number of settings copied
    files: int = 0  # number of data files copied


def _app_data_location(org: str, app: str) -> Optional[Path]:
    """The per-user data folder Qt uses for a given organisation and program name."""
    old_org, old_app = QCoreApplication.organizationName(), QCoreApplication.applicationName()
    try:
        QCoreApplication.setOrganizationName(org)
        QCoreApplication.setApplicationName(app)
        location = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
    finally:
        QCoreApplication.setOrganizationName(old_org)
        QCoreApplication.setApplicationName(old_app)
    return Path(location) if location else None


def copy_settings(old: QSettings, new: QSettings) -> int:
    """Copy every value of ``old`` into ``new`` that ``new`` does not have yet."""
    count = 0
    for key in old.allKeys():
        if not new.contains(key):
            new.setValue(key, old.value(key))
            count += 1
    new.sync()
    return count


def copy_data_folder(old: Path, new: Path) -> int:
    """Copy the files of ``old`` into ``new`` without overwriting anything."""
    if not old.is_dir() or old.resolve() == new.resolve():
        return 0
    count = 0
    for source in old.rglob("*"):
        relative = source.relative_to(old)
        if relative.parts and relative.parts[0] in SKIPPED_FOLDERS:
            continue
        target = new / relative
        if source.is_dir() or target.exists():
            continue
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
            count += 1
        except OSError:
            log.warning("Could not copy %s", source, exc_info=True)
    return count


def migrate(
    new_settings: QSettings,
    old_settings: QSettings,
    old_data: Optional[Path],
    new_data: Optional[Path],
) -> MigrationResult:
    """Copy old settings and data once; does nothing if it has run before."""
    if new_settings.value(DONE_KEY, False) in (True, "true", "1", 1):
        return MigrationResult()
    result = MigrationResult(ran=True)
    try:
        result.settings = copy_settings(old_settings, new_settings)
        if old_data is not None and new_data is not None:
            result.files = copy_data_folder(old_data, new_data)
    except Exception:  # never stop the program from starting because of this
        log.exception("Carrying over the old settings failed")
    new_settings.setValue(DONE_KEY, True)
    new_settings.sync()
    return result


def migrate_legacy_data() -> MigrationResult:
    """Run :func:`migrate` with the real locations of the old and the new program name.

    Call after ``QCoreApplication.setOrganizationName``/``setApplicationName``.
    """
    new_settings = QSettings()
    if new_settings.value(DONE_KEY, False) in (True, "true", "1", 1):
        return MigrationResult()
    old_settings = QSettings(LEGACY_ORG_NAME, LEGACY_APP_NAME)
    old_data = _app_data_location(LEGACY_ORG_NAME, LEGACY_APP_NAME)
    location = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
    return migrate(new_settings, old_settings, old_data, Path(location) if location else None)
