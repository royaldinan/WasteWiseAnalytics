"""
SIPSN (Sistem Informasi Pengelolaan Sampah Nasional) adapter.

Source consulted: sipsn.kemenlh.go.id, cited in the proposal (section 5.4)
as providing "National MSW statistics by region, updated annually by KLHK."

WHAT'S VERIFIED vs ASSUMED:
  - VERIFIED: SIPSN is a real, public KLHK portal for national waste
    statistics; the proposal's own evidence section (1.3) cites it
    correctly for the "321 of 514 kabupaten/kota submitted data in 2022"
    figure — that's aggregate reporting-compliance data, not a
    machine-readable timeseries API.
  - ASSUMED / IMPORTANT CAVEAT: as of the proposal's own research, SIPSN's
    public interface is presented as a *reporting dashboard with
    downloadable summary tables* (annual/regional aggregates), not a
    stable REST/JSON API with a documented endpoint contract. This adapter
    is written defensively against that reality: it does NOT assume a
    specific JSON schema exists at a guessable path. Instead it exposes
    `fetch_regional_summary()` which attempts a JSON fetch and raises
    IngestionError immediately with a clear message if SIPSN returns HTML
    (i.e. a dashboard page, not an API) rather than silently parsing
    garbage. If that happens, the DATA_INTEGRATION.md checklist directs
    the operator to SIPSN's CSV/XLS download links instead, which is the
    correct integration path for this specific source in that case (a
    scheduled scrape+parse step, not a REST call).
  - SIPSN's granularity is regional/annual, not Jakarta-kecamatan/daily —
    it is best used as a slow-moving validation/calibration signal (does
    our forecast total roughly track SIPSN's reported provincial annual
    volume?) rather than a per-kecamatan daily feature. This adapter
    reflects that: it returns an annual regional total, not daily rows.

This is the least "click-and-go" of the three sources; treat it as the
lowest-priority integration and confirm scope with DLH Jakarta directly
before investing engineering time here (see docs/DATA_INTEGRATION.md).
"""
from __future__ import annotations

from app.ml.data.ingestion_base import IngestionAdapter, IngestionError


class SIPSNAdapter(IngestionAdapter):
    source_name = "sipsn"

    def health_check(self) -> bool:
        try:
            resp = self._client.get("/", timeout=10.0)
            return resp.status_code < 500
        except Exception:  # noqa: BLE001
            return False

    def fetch_regional_summary(self, province: str = "DKI Jakarta", year: int = 2025) -> dict:
        """
        Attempt to fetch a machine-readable regional summary.

        Raises IngestionError with an actionable message if SIPSN responds
        with HTML instead of JSON — the expected outcome until someone
        confirms SIPSN's actual public data-export mechanism (API vs.
        scheduled CSV scrape) per docs/DATA_INTEGRATION.md.
        """
        resp = self._client.get(
            "/api/v1/regional-summary",
            params={"province": province, "year": year},
        )
        content_type = resp.headers.get("content-type", "")
        if "html" in content_type.lower():
            raise IngestionError(
                self.source_name,
                "SIPSN returned HTML, not JSON — this confirms SIPSN does not "
                "expose the guessed REST path as a JSON API. Use the CSV/XLS "
                "download flow documented in docs/DATA_INTEGRATION.md item #2 "
                "instead of this method.",
                status_code=resp.status_code,
            )
        try:
            return resp.json()
        except ValueError as exc:
            raise IngestionError(
                self.source_name, f"Could not parse SIPSN response as JSON: {exc}"
            ) from exc
