"""
Standalone smoke test for BMKGAdapter's JSON/XML parsing logic, run against
local fixtures (sample_forecast.json, sample_cap_alert.xml,
sample_cap_alert_jakarta_severe.xml) rather than live network calls — this
verifies the *parsing* logic against the confirmed response shape
documented in bmkg_adapter.py's module docstring, independent of whether
this sandbox currently has egress to bmkg.go.id.

Two corrections vs. the originally handed-off version of this script:
  1. has_high_severity_jakarta_alert() is a module-level function in
     bmkg_adapter.py, not a method on BMKGAdapter — the original script's
     `adapter.has_high_severity_jakarta_alert([alert])` call would raise
     AttributeError. Fixed to call it as
     `has_high_severity_jakarta_alert([alert])`.
  2. BMKGAdapter() requires base_url and alert_base_url (see its __init__
     and the base IngestionAdapter.__init__) — the original script's
     `BMKGAdapter()` with no arguments would raise TypeError. Fixed to
     construct it with dummy URLs, which is safe here since this test
     only exercises _parse_forecast_response()/_parse_cap_alert()
     (pure parsing, no network calls).
"""
import json
import xml.etree.ElementTree as ET
from pathlib import Path

from app.ml.data.adapters.bmkg_adapter import BMKGAdapter, has_high_severity_jakarta_alert

# Fixtures live in tests/fixtures/, resolved relative to this file so the
# test works regardless of the working directory it's invoked from (e.g.
# `python3 test_bmkg_parser.py` from within tests/, or a future pytest
# invocation from the repo root).
_FIXTURES_DIR = Path(__file__).parent / "fixtures"


def run_tests():
    # Dummy URLs: this test never calls fetch_forecast_window() or
    # fetch_active_alerts() (which would actually hit the network) — only
    # the pure-parsing helper methods, so the URLs themselves don't matter.
    adapter = BMKGAdapter(
        base_url="https://api.bmkg.go.id/publik",
        alert_base_url="https://www.bmkg.go.id",
    )

    # 1. Test Forecast Parsing
    with open(_FIXTURES_DIR / "sample_forecast.json", "r") as f:
        data = json.load(f)
    # _parse_forecast_response returns {date: (temp_max, rainfall_sum)},
    # not a single object — matches fetch_forecast_window()'s per-adm4
    # aggregation step (see bmkg_adapter.py).
    parsed = adapter._parse_forecast_response(data, kecamatan_id="kemayoran", adm4="31.71.03.1001")
    assert parsed is not None, "Expected parsed forecast dict, got None"
    assert len(parsed) > 0, "Expected at least one date in parsed forecast"
    for record_date, (temp_max, rainfall_sum) in parsed.items():
        assert temp_max > 0, f"Expected temp_max > 0 for {record_date}, got {temp_max}"
        assert rainfall_sum >= 0, f"Expected rainfall_sum >= 0 for {record_date}, got {rainfall_sum}"
    print(f"✅ Forecast parse test passed ({len(parsed)} date(s) parsed).")

    # 2. Test CAP Parsing (Normal, non-Jakarta, Moderate severity)
    with open(_FIXTURES_DIR / "sample_cap_alert.xml", "r") as f:
        xml_text = f.read()
    root = ET.fromstring(xml_text)
    alert = adapter._parse_cap_alert(root)
    assert alert is not None, "Expected a parsed RawWeatherAlert, got None"
    assert alert.severity.strip().lower() == "moderate"
    assert alert.is_relevant_to_jakarta is False, "This fixture describes Jawa Barat, not Jakarta"
    print("✅ CAP parse test (normal) passed.")

    # 3. Test Jakarta Severity Logic (Jakarta-relevant, Severe severity)
    with open(_FIXTURES_DIR / "sample_cap_alert_jakarta_severe.xml", "r") as f:
        xml_text = f.read()
    root = ET.fromstring(xml_text)
    jakarta_alert = adapter._parse_cap_alert(root)
    assert jakarta_alert is not None, "Expected a parsed RawWeatherAlert, got None"
    assert jakarta_alert.is_relevant_to_jakarta is True
    assert jakarta_alert.severity.strip().lower() == "severe"
    # has_high_severity_jakarta_alert is a module-level function (see
    # bmkg_adapter.py) — NOT a method on the adapter instance.
    assert has_high_severity_jakarta_alert([jakarta_alert]) is True
    # Also confirm the negative case: the non-Jakarta Moderate alert from
    # test #2 should NOT trip the high-severity-Jakarta flag on its own.
    assert has_high_severity_jakarta_alert([alert]) is False
    # And a mixed list should still detect the one that qualifies.
    assert has_high_severity_jakarta_alert([alert, jakarta_alert]) is True
    print("✅ Jakarta severity logic test passed.")


if __name__ == "__main__":
    run_tests()
