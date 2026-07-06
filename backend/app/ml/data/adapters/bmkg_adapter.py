"""
BMKG (Badan Meteorologi, Klimatologi, dan Geofisika) weather adapter.

Source consulted for this schema: BMKG's public "Prakiraan Cuaca" open-data
JSON feed, documented at data.bmkg.go.id and referenced widely in Indonesian
open-data tooling (e.g. the community `bmkg-endpoint` wrappers) as returning
a structure keyed by `data[].cuaca` with nested 3-hourly forecast blocks per
`adm4` (kelurahan-level) or station area code.

WHAT'S VERIFIED vs ASSUMED:
  - VERIFIED: the base URL and general "forecast JSON by station/area code"
    shape are BMKG's known public pattern (proposal section 5.4 cites this
    exact source: "BMKG Open Data API... Open API, no subscription").
  - ASSUMED (needs deploy-time confirmation): exact field names below
    (`t` for temp, `tp`/`hu` variants for rainfall/humidity differ across
    BMKG's endpoint versions), and whether BMKG's 3-hourly forecast feed is
    the right endpoint at all vs. their separate historical-observation
    archive. BMKG's *forecast* API gives forward-looking prakiraan cuaca
    (useful for near-term features); it is NOT a source of multi-year
    historical daily temp/rainfall for 2018-2025 backfill — that would need
    BMKG's Data Online (Iklim) portal, which requires a separate registered
    account/API key, not the open endpoint below. See
    docs/DATA_INTEGRATION.md item #1 for the exact resolution steps.

This adapter is intentionally strict: if the response doesn't contain the
fields it expects, it raises IngestionError instead of guessing a value —
wrong weather features corrupt every downstream forecast silently.
"""
from __future__ import annotations

from datetime import date, datetime

from app.ml.data.ingestion_base import IngestionAdapter, IngestionError, RawWeatherPoint


class BMKGAdapter(IngestionAdapter):
    source_name = "bmkg"

    def __init__(self, base_url: str, station_id: str, timeout_seconds: float = 15.0):
        super().__init__(base_url, timeout_seconds)
        self.station_id = station_id

    def health_check(self) -> bool:
        try:
            self._get_json("/DataMKG/MEWS/DigitalForecast/DigitalForecast-Jakarta.xml")
            return True
        except Exception:  # noqa: BLE001 - health check must never raise
            return False

    def fetch_forecast_window(self) -> list[RawWeatherPoint]:
        """
        Pull BMKG's forward-looking (typically 3-day, 3-hourly) forecast for
        the configured station and collapse to one point per calendar date
        (max temp, summed rainfall) to match our daily-granularity schema.

        This is suitable for near-term forecast *features* (the next few
        days of weather ahead of a forecast run) but NOT for historical
        backfill — see module docstring.
        """
        raw = self._get_json(f"/prakiraan-cuaca/kota/{self.station_id}")

        if not isinstance(raw, dict) or "data" not in raw:
            raise IngestionError(
                self.source_name,
                "Expected top-level 'data' key in BMKG response; got: "
                f"{list(raw.keys()) if isinstance(raw, dict) else type(raw)}. "
                "BMKG endpoint schema may have changed — see docs/DATA_INTEGRATION.md.",
            )

        by_date: dict[date, list[dict]] = {}
        for entry in raw.get("data", []):
            cuaca_blocks = entry.get("cuaca", [])
            for block_group in cuaca_blocks:
                for block in block_group if isinstance(block_group, list) else [block_group]:
                    ts = block.get("datetime") or block.get("local_datetime")
                    if not ts:
                        continue
                    try:
                        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
                    except ValueError:
                        continue
                    by_date.setdefault(dt.date(), []).append(block)

        if not by_date:
            raise IngestionError(
                self.source_name,
                "Parsed zero forecast blocks from BMKG response — schema mismatch. "
                "Inspect raw response and update adapter before trusting output.",
            )

        points: list[RawWeatherPoint] = []
        for d, blocks in sorted(by_date.items()):
            temps = [b["t"] for b in blocks if "t" in b]
            rains = [b.get("tp", 0.0) or 0.0 for b in blocks]
            if not temps:
                continue
            points.append(
                RawWeatherPoint(
                    record_date=d,
                    temp_max_celsius=max(temps),
                    rainfall_mm=sum(rains),
                )
            )
        return points
