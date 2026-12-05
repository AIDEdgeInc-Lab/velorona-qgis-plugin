def classFactory(iface):
    # 2.0.0: the aei-* libraries and skyfield ship inside the plugin (_vendor/, see vendor_bootstrap.py and tools/vendor.lock). They are put on
    # sys.path once, before anything imports them, so a clean QGIS needs no pip install.
    from . import vendor_bootstrap

    vendor_bootstrap.activate()
    try:
        from .plugin import VeloronaPlugin
    except ImportError as exc:
        # Should not happen on a clean install (numpy/pandas missing from QGIS's Python, or a damaged plugin folder). Load a stub that
        # explains it instead of aborting QGIS's plugin loading with a traceback.
        _log_sources(vendor_bootstrap)
        return _MissingDependenciesPlugin(iface, exc)

    _log_sources(vendor_bootstrap)
    return VeloronaPlugin(iface)


def _log_sources(vendor_bootstrap):
    try:
        vendor_bootstrap.log_sources()
    except Exception as exc:  # noqa: BLE001 - the source report is diagnosis only and must never stop the plugin from loading
        vendor_bootstrap.log_info(f"Library source report not written ({type(exc).__name__}: {exc}); the plugin loads normally")


class _MissingDependenciesPlugin:
    """Loads in place of the real plugin when an import fails, so QGIS shows
    what is missing rather than a bare load error."""

    def __init__(self, iface, error):
        from .core.dependencies import install_message, missing_requirements

        self.iface = iface
        self.message = install_message(missing_requirements(), detail=str(error))

    def initGui(self):
        from qgis.core import Qgis, QgsMessageLog

        QgsMessageLog.logMessage(self.message, "Velorona", Qgis.MessageLevel.Critical)
        self.iface.messageBar().pushMessage(
            "Velorona", self.message, level=Qgis.MessageLevel.Critical, duration=0
        )

    def unload(self):
        pass
