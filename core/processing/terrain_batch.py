"""Processing algorithm: terrain clearance for many Fixed Service links ("velorona:terrain_clearance_batch").

A thin adapter. The calculation, the per-row statuses and the CSV are core/batch.py, which runs every link through exactly the code a single selected link uses; this file
only reads features (reprojecting endpoints to EPSG:4326), reports progress, honours cancel, and writes the result table. It has NOT been run in a real QGIS in the change that
added it: tests/qgis_batch_e2e.py is the runtime test (needs QGIS 4; see tests/README.md). The enum names follow the QGIS 3.36+/4 scoped style used elsewhere in this plugin.
"""

from __future__ import annotations

from qgis.core import (
    NULL,
    Qgis,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsFeature,
    QgsFeatureSink,
    QgsField,
    QgsFields,
    QgsGeometry,
    QgsPointXY,
    QgsProcessingAlgorithm,
    QgsProcessingException,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterFeatureSource,
    QgsProcessingParameterFile,
    QgsProcessingParameterFileDestination,
    QgsProcessingParameterNumber,
    QgsProcessingParameterRasterLayer,
)
from qgis.PyQt.QtCore import QVariant

from .. import batch as batchmod
from .. import local_dem
from .. import limit_actions

INPUT, MAX_LINKS, FALLBACK_FREQUENCY, PAUSE, OUTPUT, CSV = "INPUT", "MAX_LINKS", "FALLBACK_FREQUENCY_GHZ", "PAUSE_SECONDS", "OUTPUT", "CSV"
DEM = "DEM"                      # 2.1.0: elevation from a raster of your own, as single-link analysis offers
INPUT_CSV = "INPUT_CSV"        # 2.0.1: Velorona Map's link_template.csv, read directly (no line layer needed)
WGS84 = QgsCoordinateReferenceSystem("EPSG:4326")

_INT = {"batch_index", "source_fid", "elevation_samples", "source_row"}
_BOOL = {"transient", "near_threshold"}
_DOUBLE = {"distance_km", "bearing_deg", "frequency_ghz", "site_a_height_m", "site_b_height_m", "first_fresnel_radius_m", "required_clearance_m", "available_clearance_m",
           "margin_m", "clearance_ratio", "percent_fresnel_clear", "critical_distance_from_a_km"}


def _qvariant(column: str):
    return QVariant.Int if column in _INT else QVariant.Bool if column in _BOOL else QVariant.Double if column in _DOUBLE else QVariant.String


def _py(value):
    """A QGIS NULL is not a Python None; the engine code treats both as absent."""
    return None if value is None or value == NULL else value


class TerrainClearanceBatch(QgsProcessingAlgorithm):
    def name(self):
        return "terrain_clearance_batch"

    def displayName(self):
        return "Terrain clearance for many Fixed Service links"

    def group(self):
        return "Velorona"

    def groupId(self):
        return "velorona"

    _warning = ""
    _limit_hit = False
    _dem = None

    def prepareAlgorithm(self, parameters, context, feedback):
        """Main thread: the raster provider clones the layer's data provider here, before the worker thread starts."""
        self._dem = None
        layer = self.parameterAsRasterLayer(parameters, DEM, context)
        if layer is None and parameters.get(DEM) not in (None, ""):
            raise QgsProcessingException(f"The elevation raster could not be opened: {parameters.get(DEM)}")
        if layer is not None:
            try:
                self._dem = local_dem.make_provider(layer)
            except Exception as exc:
                raise QgsProcessingException(f"The chosen elevation raster cannot be used. Nothing was computed. {exc}")
            feedback.pushInfo(f"Elevation from the raster '{layer.name()}': no online elevation requests, no pause between links.")
        return True

    def postProcessAlgorithm(self, context, feedback):
        """Runs on the main thread (processAlgorithm does not), so this is where the message bar can be touched. No iface under qgis_process."""
        if self._warning:
            from qgis.utils import iface
            if iface is not None:
                limit_actions.push_warning(iface, self._warning, offer_dem=self._limit_hit)
        return {}

    def createInstance(self):
        return TerrainClearanceBatch()

    def shortHelpString(self):
        return (
            "Runs Terrestrial Path Clearance for every link of a Fixed Service link layer (or only its selected features), or for every row of a "
            "link_template.csv file (the same file as Velorona Map's batch), one row per link. Give either the layer or the CSV file.\n\n"
            "CSV file: columns link_id, site_a_lat, site_a_lon, site_a_height_m, site_b_lat, site_b_lon, site_b_height_m, frequency_ghz (degrees WGS84, "
            "metres above ground, GHz). Each row's own heights and frequency are used and typed Assumed (your data, never Observed); its link_id and row "
            "number are kept. A row that is not usable (not a number, coordinate out of range, Site A = Site B, repeated link_id) is NO DATA with the reason.\n\n"
            "Each row is the same calculation as selecting that link and running Analyze: Terrestrial Path Clearance with the pre-filled values: the record's own highest published "
            "frequency (Observed) and the record's own antenna heights where it carries them (Observed), otherwise the row is NO DATA: no height is assumed.\n\n"
            "Status per link: CLEAR, WATCH, AT RISK, CRITICAL (terrain result; WATCH below a provisional 1.3 clearance ratio); NO DATA (a required input is missing or invalid, or "
            "elevation data could not be retrieved -- the reason is in the table; nothing is guessed); ERROR (unexpected failure for that link); NOT RUN (over the limit or cancelled). "
            "One link failing never stops the others.\n\n"
            "A record that publishes no usable frequency is NO DATA unless you enter a fallback frequency (then it is typed Assumed). On a layer that is not a Velorona Fixed "
            "Service layer, a link_id column names the link and a frequency_ghz column gives each link its own frequency; site_a_height_m / site_b_height_m columns are used. "
            "All of these are your data and are typed Assumed, never Observed.\n\n"
            "Limits: each link requests 50 to 500 terrain points (about one every 200 m; Open-Meteo, 90 m surface model that may include canopy and rooftops). A run is capped "
            "(default 100 links) and pauses 5 s between links by default. "
            "A 5 s pause suits short links (under 10 km); long links use up the allowance far sooner. With a local elevation raster no online elevation is requested. When the provider answers HTTP 429 (too many requests) a link is NO DATA "
            "(transient), never a result, and a warning at the end says how many: " + batchmod.LIMIT_WARNING + " Heights already fetched are cached while QGIS stays open. Terrain only: no weather exposure in this algorithm. Not an outage prediction.\n\n"
            "Input geometry is read, never modified; endpoints are reprojected to EPSG:4326. The result layer keeps each link's geometry and adds the row's fields; the optional CSV carries "
            "the same rows with the product, library and convention header."
        )

    def initAlgorithm(self, config=None):
        self.addParameter(QgsProcessingParameterFeatureSource(INPUT, "Fixed Service links (line layer; only selected features if you choose so)",
                                                              [Qgis.ProcessingSourceType.VectorLine], optional=True))
        self.addParameter(QgsProcessingParameterFile(INPUT_CSV, "Or: a link_template.csv file (Velorona Map's batch file)", Qgis.ProcessingFileParameterBehavior.File,
                                                     extension="csv", optional=True))
        self.addParameter(QgsProcessingParameterNumber(MAX_LINKS, "Most links to analyse in one run", Qgis.ProcessingNumberParameterType.Integer,
                                                       defaultValue=batchmod.DEFAULT_MAX_LINKS, minValue=1, maxValue=batchmod.HARD_MAX_LINKS))
        self.addParameter(QgsProcessingParameterNumber(FALLBACK_FREQUENCY, "Fallback frequency (GHz) for records that publish none (typed Assumed; leave empty for NO DATA)",
                                                       Qgis.ProcessingNumberParameterType.Double, optional=True, minValue=0.1, maxValue=100.0))
        self.addParameter(QgsProcessingParameterRasterLayer(DEM, "Local elevation raster (DEM, heights in metres); leave empty for the online service", optional=True))
        self.addParameter(QgsProcessingParameterNumber(PAUSE, "Pause between links (seconds): the elevation provider limits terrain points per minute (HTTP 429); long links need a much longer pause or a re-run",
                                                       Qgis.ProcessingNumberParameterType.Double, defaultValue=batchmod.DEFAULT_PAUSE_S, minValue=0.0, maxValue=30.0))
        self.addParameter(QgsProcessingParameterFeatureSink(OUTPUT, "Terrain clearance (batch)", Qgis.ProcessingSourceType.VectorLine))
        self.addParameter(QgsProcessingParameterFileDestination(CSV, "CSV export (optional)", "CSV files (*.csv)", optional=True, createByDefault=False))

    def _csv_path(self, parameters, context):
        path = self.parameterAsFile(parameters, INPUT_CSV, context) if parameters.get(INPUT_CSV) not in (None, "") else ""
        return path or None

    def checkParameterValues(self, parameters, context):
        csv_path = self._csv_path(parameters, context)
        source = self.parameterAsSource(parameters, INPUT, context) if parameters.get(INPUT) not in (None, "") else None
        if csv_path and source is not None:
            return False, "Give either a link layer or a link_template.csv file, not both."
        if csv_path:
            return True, ""
        if source is None:
            return False, "Choose a link layer, or a link_template.csv file."
        limit = self.parameterAsInt(parameters, MAX_LINKS, context)
        count = source.featureCount()
        if count > limit:
            return False, (f"The input has {count} links, over the limit of {limit} for one run. Select fewer links, or raise the limit (at most {batchmod.HARD_MAX_LINKS}); "
                           "each link requests up to 500 terrain points and the provider rate-limits.")
        return True, ""

    def _links(self, source, context, feedback):
        transform = None
        if source.sourceCrs() != WGS84:
            transform = QgsCoordinateTransform(source.sourceCrs(), WGS84, context.transformContext())
        features, links = [], []
        for feature in source.getFeatures():
            if feedback.isCanceled():
                break
            attrs = {f.name(): _py(feature[f.name()]) for f in feature.fields()}
            a = b = None
            try:
                geom = feature.geometry()
                if geom is not None and not geom.isEmpty():
                    line = geom.asMultiPolyline()[0] if geom.isMultipart() else geom.asPolyline()
                    if len(line) >= 2:
                        pa, pb = QgsPointXY(line[0]), QgsPointXY(line[-1])
                        if transform is not None:
                            pa, pb = transform.transform(pa), transform.transform(pb)
                        a, b = (pa.y(), pa.x()), (pb.y(), pb.x())
            except Exception:   # an unreadable geometry is NO DATA for that link, with the reason, not a failed run
                a = b = None
            features.append(feature)
            links.append(batchmod.BatchLink(attrs=attrs, site_a=a, site_b=b, fid=feature.id()))
        return features, links

    def _process_csv(self, csv_path, parameters, context, feedback, max_links, pause):
        try:
            with open(csv_path, encoding="utf-8-sig") as fh:
                text = fh.read()
        except (OSError, UnicodeDecodeError) as exc:
            raise QgsProcessingException(f"Could not read {csv_path}: {exc}")
        try:
            links, _ = batchmod.links_from_csv(text)
        except batchmod.CsvInputError as exc:
            raise QgsProcessingException(f"{csv_path}: {exc}")
        ends = {str(link.attrs["link_id"]): (link.site_a, link.site_b) for link in links}
        feedback.pushInfo(f"{len(links)} usable row(s) read from {csv_path}.")
        fields = QgsFields()
        for column in batchmod.COLUMNS:
            fields.append(QgsField(column, _qvariant(column)))
        sink, dest_id = self.parameterAsSink(parameters, OUTPUT, context, fields, Qgis.WkbType.LineString, WGS84)
        if sink is None:
            raise QgsProcessingException(self.invalidSinkError(parameters, OUTPUT))
        total = max(len(links), 1)

        def progress(done, _n, row):
            feedback.setProgress(100.0 * done / total)
            if row.status in (batchmod.NO_DATA, batchmod.STATUS_ERROR):
                feedback.pushInfo(f"{row.link_id}: {row.status} -- {row.reason}")

        result = batchmod.run_csv_batch(text, max_links=max_links, progress=progress, is_canceled=feedback.isCanceled, pause_s=pause, elevation_provider=self._dem)
        for row in result.rows:
            out = QgsFeature(fields)
            a_b = ends.get(row.link_id) if row.source_row is not None and row.batch_index < len(links) else None
            if a_b:
                (la, oa), (lb, ob) = a_b
                out.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(oa, la), QgsPointXY(ob, lb)]))
            d = row.as_dict()
            out.setAttributes([d[c] for c in batchmod.COLUMNS])
            sink.addFeature(out, QgsFeatureSink.Flag.FastInsert)
        for row in result.rows:
            if row.batch_index >= len(links):
                feedback.pushInfo(f"{row.link_id}: {row.status} -- {row.reason}")
        return result, dest_id

    def processAlgorithm(self, parameters, context, feedback):
        max_links = self.parameterAsInt(parameters, MAX_LINKS, context)
        fallback = self.parameterAsDouble(parameters, FALLBACK_FREQUENCY, context) if parameters.get(FALLBACK_FREQUENCY) not in (None, "") else None
        pause = 0.0 if self._dem is not None else self.parameterAsDouble(parameters, PAUSE, context)
        csv_path = self._csv_path(parameters, context)
        if csv_path:
            result, dest_id = self._process_csv(csv_path, parameters, context, feedback, max_links, pause)
            return self._finish(result, dest_id, parameters, context, feedback)
        source = self.parameterAsSource(parameters, INPUT, context)
        if source is None:
            raise QgsProcessingException(self.invalidSourceError(parameters, INPUT))

        features, links = self._links(source, context, feedback)
        feedback.pushInfo(f"{len(links)} link(s) read from the input.")
        if not links:
            feedback.pushInfo("Nothing to analyse: the input has no features (or only none are selected).")

        fields = QgsFields()
        for column in batchmod.COLUMNS:
            fields.append(QgsField(column, _qvariant(column)))
        sink, dest_id = self.parameterAsSink(parameters, OUTPUT, context, fields, source.wkbType(), source.sourceCrs())
        if sink is None:
            raise QgsProcessingException(self.invalidSinkError(parameters, OUTPUT))

        total = max(len(links), 1)

        def progress(done, _n, row):
            feedback.setProgress(100.0 * done / total)
            if row.status in (batchmod.NO_DATA, batchmod.STATUS_ERROR):
                feedback.pushInfo(f"{row.link_id}: {row.status} -- {row.reason}")

        result = batchmod.run_batch(links, fallback_frequency_ghz=fallback, max_links=max_links, progress=progress, is_canceled=feedback.isCanceled, pause_s=pause,
                                    elevation_provider=self._dem)

        for feature, row in zip(features, result.rows):
            out = QgsFeature(fields)
            out.setGeometry(feature.geometry())
            d = row.as_dict()
            out.setAttributes([d[c] for c in batchmod.COLUMNS])
            sink.addFeature(out, QgsFeatureSink.Flag.FastInsert)
        return self._finish(result, dest_id, parameters, context, feedback)

    def _finish(self, result, dest_id, parameters, context, feedback):
        counts = result.counts()
        feedback.pushInfo("Done: " + ", ".join(f"{s} {counts[s]}" for s in batchmod.ALL_STATUSES if counts[s]) + (" (cancelled)" if result.canceled else ""))
        self._warning = batchmod.transient_warning(result)
        self._limit_hit = batchmod.hit_limit(result)
        if self._warning:
            feedback.pushWarning(self._warning)

        outputs = {OUTPUT: dest_id}
        csv_path = self.parameterAsFileOutput(parameters, CSV, context) if parameters.get(CSV) not in (None, "") else None
        if csv_path:
            with open(csv_path, "w", encoding="utf-8", newline="") as fh:
                fh.write(batchmod.batch_to_csv(result))
            outputs[CSV] = csv_path
            feedback.pushInfo(f"CSV written to {csv_path}")
        return outputs
