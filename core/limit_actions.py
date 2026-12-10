"""What the plugin offers when the online elevation service refuses for a limit: use a local DEM (primary) or open Velorona Map in the browser
(secondary). The plugin only opens the address: it sends nothing, and it uses no Map key or quota."""

from __future__ import annotations

from qgis.core import Qgis
from qgis.PyQt.QtCore import QUrl
from qgis.PyQt.QtGui import QDesktopServices
from qgis.PyQt.QtWidgets import QPushButton

MAP_URL = "https://map.velorona.ai/"
DEM_LABEL = "Use a local DEM"
MAP_LABEL = "Open Velorona Map"
DEM_HOW = "To use a local DEM, add an elevation raster layer to the project, then choose it as the elevation source."


def open_map() -> bool:
    return bool(QDesktopServices.openUrl(QUrl(MAP_URL)))


def reopen_batch() -> None:
    from qgis import processing
    processing.execAlgorithmDialog("velorona:terrain_clearance_batch", {})


def push_warning(iface, text: str, offer_dem: bool) -> None:
    """A message-bar warning that stays until dismissed; with the two actions when the cause is a service limit."""
    bar = iface.messageBar()
    if not offer_dem:
        bar.pushMessage("Velorona", text, level=Qgis.MessageLevel.Warning, duration=0)
        return
    item = bar.createMessage("Velorona", text)
    for label, action in ((DEM_LABEL, reopen_batch), (MAP_LABEL, open_map)):
        button = QPushButton(label, item)
        button.clicked.connect(lambda _checked=False, run=action: run())
        item.layout().addWidget(button)
    bar.pushWidget(item, Qgis.MessageLevel.Warning, 0)
