"""Batch rows carry a US record's licence expiry and review flags, as the single-link export does (2.1.2)."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from core import batch as B  # noqa: E402

US = {"id": "fcc-link-1-1", "authorization_number": "WAAA001-1", "country": "US", "source": "FCC ULS", "expiration_date": "2020-01-01",
      "flags": "unusual_frequency", "source_file_updated": "2026-12-13"}


def rows(attrs):
    return B.run_batch([B.BatchLink(attrs=attrs, site_a=None, site_b=None)], build_params=lambda a: None, analyze=lambda *a: None)


def test_us_row_keeps_expiry_and_flags_even_without_a_result():
    row = rows(US).rows[0]
    assert row.licence_expiry_date == "2020-01-01"
    assert "has passed" in row.licence_review and "outside the usual" in row.licence_review
    out = B.batch_to_csv(rows(US))
    assert "not a sign of whether the link is operating" in out and "2020-01-01" in out


def test_other_records_have_empty_cells_and_no_note():
    batch = rows({"id": "x", "authorization_number": "010", "source": "ISED Fixed Service", "expiration_date": "2020-01-01"})
    assert batch.rows[0].licence_expiry_date is None and batch.rows[0].licence_review is None
    assert "licence_review:" not in B.batch_to_csv(batch)


def test_new_columns_are_appended():
    assert B.COLUMNS[-3:] == ["source_row", "licence_expiry_date", "licence_review"]
