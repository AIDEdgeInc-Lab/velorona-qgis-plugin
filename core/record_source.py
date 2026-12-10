"""Where a link record came from, and what that means for provenance. Pure stdlib -- runs without QGIS.

One place for the rules that must be identical for every country's records:

* the highest published frequency on a record is the frequency used (rain attenuation rises with frequency; CARRIED OVER from 1.1.4, and
  the Velorona Map's ``frequencyGhzFromRecord``);
* a value is **Observed** only if it is the record's own; a value the user typed or changed is **Assumed** (spec F.1, owner-approved P9);
* wording that names the register (ISED / FCC ULS) follows the record's own source -- Canadian text is unchanged.

``frequency_origin`` is the "frequency-origin channel": the terrain flow used to type the frequency Assumed because it never knew whether the
number came from a record. It now receives the record's value and the value actually used, and decides from those two.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional, Tuple

# The frequency the analysis dialog pre-fills when there is no record value (engines/terrestrial.py PARAM_SPEC).
DIALOG_DEFAULT_GHZ = 7.0

# Two frequencies are "the same value" when they agree to well below anything the dialog can express (it shows 1-3 decimals of GHz).
SAME_GHZ_TOLERANCE = 1e-9


def frequency_ghz_from_record(frequencies_mhz) -> Tuple[Optional[float], str]:
    """(GHz, provenance note) from a record's published frequency list (comma separated MHz), or (None, reason). The highest published
    frequency on the authorization is used: rain attenuation rises with frequency, so it is the conservative choice, and it is a value
    from the record -- never invented."""
    if not frequencies_mhz:
        return None, "No frequency published on this authorization."
    values = []
    for chunk in str(frequencies_mhz).split(","):
        try:
            value = float(chunk.strip())
        except ValueError:
            continue
        if math.isfinite(value):
            values.append(value)
    if not values:
        return None, "Published frequency could not be parsed from this record."
    top = max(values)
    note = (f"Highest of {len(values)} published frequencies on this authorization "
            f"({top:.1f} MHz); rain attenuation rises with frequency.")
    return top / 1000.0, note


@dataclass(frozen=True)
class RecordLabels:
    code: str                 # "ISED" | "FCC"
    record_prefix: str        # prefix of the Source text for a record-sourced value (Map: "ISED record" / "FCC ULS record")
    extract: str              # how the source register is named in sentences
    authorization: str        # how one record is named
    interpretation_register: str


_ISED = RecordLabels("ISED", "ISED record", "ISED Fixed Service extract", "ISED Fixed Service authorization", "ISED's Fixed Service extract")
_FCC = RecordLabels("FCC", "FCC ULS record", "FCC ULS microwave records (l_micro)", "FCC ULS licence", "the FCC ULS microwave records")


def is_fcc(attrs) -> bool:
    attrs = attrs or {}
    return str(attrs.get("country") or "").upper() == "US" or "FCC" in str(attrs.get("source") or "")


def is_licence_record(attrs) -> bool:
    """True when the attributes are a licence record from a register Velorona reads (ISED Fixed Service, FCC ULS). Only such a record can
    carry Observed values. A layer of the user's own (a CSV turned into lines, a planning layer) is user-supplied data, whatever its column
    names: its values are used, but typed Assumed (same rule as Velorona Map's batch: "User-provided ... -- not a sourced observation")."""
    attrs = attrs or {}
    return is_fcc(attrs) or "ISED" in str(attrs.get("source") or "").upper()


def user_provided_source(where: str) -> str:
    """Source text for a value the user supplied (Velorona Map's wording for its batch input file)."""
    return f"User-provided ({where}) -- not a sourced observation"


def record_labels(attrs) -> RecordLabels:
    return _FCC if is_fcc(attrs) else _ISED


def frequency_origin(record_ghz: Optional[float], record_note: str, used_ghz: float, labels: RecordLabels = _ISED,
                     user_ghz: Optional[float] = None, user_where: str = "") -> Tuple[str, str]:
    """('Observed' | 'Assumed', note) for the frequency actually used in an analysis.

    * no record value (analysis not bound to a record, or the record publishes none) -> Assumed
    * used == the record's own value                                             -> Observed (it IS the record's value)
    * used differs (the user overrode it)                                        -> Assumed, and the note says what the record said
    """
    if record_ghz is None:
        if user_ghz is not None and abs(float(used_ghz) - float(user_ghz)) <= SAME_GHZ_TOLERANCE:
            return "Assumed", user_provided_source(user_where or "your data")
        if abs(float(used_ghz) - DIALOG_DEFAULT_GHZ) <= SAME_GHZ_TOLERANCE:      # the pre-filled value was never given by anyone (the Map says so)
            return "Assumed", "Default 7.0 GHz in the analysis dialog -- not licensed data, illustrative only"
        return "Assumed", "Entered by you in the analysis dialog -- not sourced from license data"
    if abs(float(used_ghz) - float(record_ghz)) <= SAME_GHZ_TOLERANCE:
        return "Observed", f"{labels.record_prefix} -- {record_note}"
    return ("Assumed",
            f"Entered by you in the analysis dialog: the {labels.record_prefix}'s own value is {record_ghz:g} GHz ({record_note}); "
            f"{used_ghz:g} GHz was entered instead.")


# How a height the person typed in the analysis dialog is described (also how the outcome line knows to say "(your antenna heights)").
TYPED_HEIGHT_PREFIXES = ("User-provided (entered by you", "User override via analysis dialog")


def height_origin(record_m: Optional[float], used_m: float, record_source: str = "", user_m: Optional[float] = None,
                  user_where: str = "") -> Tuple[str, str]:
    """('Observed' | 'Assumed', source text) for an antenna height actually used in an analysis.

    Same rule as the frequency (spec F.2: "antenna height Observed only if the record carries it, else Assumed"; F.1: overridden by the user it
    becomes Assumed). ``record_m`` is a height from a LICENCE record only (see is_licence_record). A height from the user's own data
    (``user_m``, e.g. a layer column) is Assumed, user-provided. A record that carries no height has no default: the user enters one."""
    if record_m is None:
        if user_m is not None and abs(float(used_m) - float(user_m)) <= SAME_GHZ_TOLERANCE:
            return "Assumed", user_provided_source(user_where or "your data")
        return "Assumed", "User-provided (entered by you in the analysis dialog)"
    if abs(float(used_m) - float(record_m)) <= SAME_GHZ_TOLERANCE:      # the tolerance is far below a centimetre in either unit
        note = "; exactly 6.1 m is a possible form default: verify" if float(record_m) == 6.1 and "FCC" in record_source else ""
        return "Observed", (record_source or "Record") + note
    return ("Assumed", f"User override via analysis dialog: the record's own value is {record_m:g} m ({record_source or 'record'}); "
                       f"{used_m:g} m was entered instead.")
