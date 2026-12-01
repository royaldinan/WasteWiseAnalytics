"""
Shared ingestion primitives.

Every live-data adapter (BMKG, SIPSN) implements the IngestionAdapter
interface below so the ingestion job (app/ml/data/ingestion.py) and the
retrain scheduler can treat them uniformly, and so swapping in a corrected
adapter later never requires touching calling code.

VERIFICATION STATUS (updated in this pass — see each adapter's own
docstring for the full detail):
  - BMKG (bmkg_adapter.py): both endpoints (prakiraan-cuaca forecast JSON,
    alerts/nowcast CAP XML) were fetched LIVE and their real response
    schemas confirmed directly — this is no longer "assumed." The 44
    kecamatan -> adm4 (kelurahan) code mapping used to query per-kecamatan
    forecasts was built from the cahyadsn/wilayah open dataset (itself
    sourced from Kepmendagri No 100.1.1-6117 Tahun 2022, the exact decree
    BMKG's own docs cite), cross-checked against every one of our 44
    kecamatan names by exact match with zero ambiguous cases — see
    docs/DATA_INTEGRATION.md item #1 for the full methodology and the
    residual risk (the *codes* are verified; not every one of the 44 was
    individually round-tripped against a live BMKG response due to
    web-fetch caching behavior encountered during this pass — the adapter
    is written to fail loud per-kecamatan rather than silently drop or
    fabricate a point if any single code turns out to be wrong).
  - SIPSN (sipsn_adapter.py): unchanged by this pass — still a dashboard
    with downloadable summary tables, not a JSON API. See that file's
    docstring.
  - data.jakarta.go.id: removed entirely as a live-adapter target (see
    docs/DATA_INTEGRATION.md) — its one real dataset was already folded
    into seed_data.py's baseline calibration and is not a per-kecamatan
    daily source no matter how it's parsed.

USE_LIVE_DATA_SOURCES still defaults to False: even with BMKG's schema now
verified, flipping this in a real deployment should be a deliberate human
decision (rate-limit behavior, SIPSN's manual-download cadence, and
production credentials are all still deploy-time concerns) — see
docs/DATA_INTEGRATION.md.
"""
from __future__ import annotations

import logging
import xml.etree.ElementTree as ET
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

logger = logging.getLogger("wastewise.ingestion")


class IngestionError(RuntimeError):
    """
    Raised when a live source responds but not in the shape we expect, or
    is unreachable after retries. Callers (ingestion.py) MUST catch this,
    log it clearly, and fail the ingestion run rather than silently
    falling back to synthetic data mid-pipeline — a silent fallback would
    let a broken adapter masquerade as a working live integration.
    """

    def __init__(self, source: str, message: str, *, status_code: int | None = None):
        self.source = source
        self.status_code = status_code
        super().__init__(f"[{source}] {message}")


@dataclass
class RawWeatherPoint:
    record_date: date
    temp_max_celsius: float
    rainfall_mm: float


@dataclass
class RawWeatherAlert:
    """
    One BMKG nowcast severe-weather alert (CAP 1.2 standard), covering a
    0-6h short-range warning window — a fundamentally different shape from
    RawWeatherPoint (which is a daily temp/rainfall point for the forecast
    feature pipeline). Alerts are event-based (severity/urgency/certainty +
    affected-area description), not a per-date measurement, so this is
    intentionally a separate dataclass rather than an extension of
    RawWeatherPoint.
    """
    identifier: str
    sent: str  # ISO 8601 string, kept as-is rather than parsed to preserve original tz offset
    event: str
    urgency: str
    severity: str
    certainty: str
    effective: str | None
    expires: str | None
    headline: str
    area_desc: str | None
    is_relevant_to_jakarta: bool


@dataclass
class RawWasteRecord:
    record_date: date
    kecamatan_id: str
    volume_tonnes: float


@dataclass
class RawEventRecord:
    event_date: date
    event_type: str
    name: str
    location: str | None
    estimated_footfall: int | None


def _default_retry():
    """Shared retry policy: 3 attempts, exponential backoff, only on network/5xx."""
    return retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
        retry=retry_if_exception_type((httpx.TransportError, httpx.HTTPStatusError)),
        reraise=True,
    )


class IngestionAdapter(ABC):
    """Common contract for a live external data source."""

    source_name: str

    def __init__(self, base_url: str, timeout_seconds: float = 15.0):
        self.base_url = base_url.rstrip("/")
        self._client = httpx.Client(base_url=self.base_url, timeout=timeout_seconds)

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "IngestionAdapter":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    @abstractmethod
    def health_check(self) -> bool:
        """Cheap reachability probe used by /api/v1/system/data-sources."""
        raise NotImplementedError

    def _get_json(self, path: str, *, params: dict | None = None) -> dict | list:
        @_default_retry()
        def _do() -> dict | list:
            resp = self._client.get(path, params=params)
            if resp.status_code >= 500:
                # Let tenacity retry on server errors
                resp.raise_for_status()
            if resp.status_code >= 400:
                raise IngestionError(
                    self.source_name,
                    f"HTTP {resp.status_code} calling {path}: {resp.text[:300]}",
                    status_code=resp.status_code,
                )
            try:
                return resp.json()
            except ValueError as exc:
                raise IngestionError(
                    self.source_name, f"Non-JSON response from {path}: {exc}"
                ) from exc

        try:
            return _do()
        except httpx.TransportError as exc:
            raise IngestionError(
                self.source_name, f"Network error calling {path} after retries: {exc}"
            ) from exc
        except httpx.HTTPStatusError as exc:
            raise IngestionError(
                self.source_name,
                f"HTTP {exc.response.status_code} calling {path} after retries",
                status_code=exc.response.status_code,
            ) from exc

    def _get_xml(self, path: str, *, base_url: str | None = None, params: dict | None = None) -> ET.Element:
        """
        Like _get_json but for XML/RSS responses (BMKG's nowcast alert
        feed). base_url overrides self._client's base_url for this one
        call — needed when an adapter talks to two different domains (e.g.
        BMKG's forecast API and alert feed are on different hosts) without
        instantiating two separate httpx.Client objects.

        Returns the parsed root Element. Raises IngestionError on network
        failure, non-2xx status, or unparseable XML — same fail-loud
        philosophy as _get_json, since a silently-mis-parsed alert feed is
        as dangerous as a silently-mis-parsed forecast response.

        If `path` is itself already a fully-qualified absolute URL (e.g. a
        <link> pulled straight out of an RSS feed), it's used verbatim —
        base_url is NOT prepended in that case. This matters because a
        naive unconditional f-string concat would otherwise produce a
        broken URL like "https://api.bmkg.go.id/publikhttps://www.bmkg.go.id/..."
        when a caller passes an already-absolute link.
        """
        if path.startswith("http://") or path.startswith("https://"):
            url = path
        else:
            url = f"{(base_url or self.base_url).rstrip('/')}{path}"

        @_default_retry()
        def _do() -> str:
            # Passing an absolute URL here deliberately overrides
            # self._client's configured base_url (httpx resolves relative
            # to the client's base_url only when the given URL is itself
            # relative) — this is what lets a single BMKGAdapter instance
            # call both api.bmkg.go.id (forecast) and www.bmkg.go.id
            # (alerts) without a second httpx.Client.
            resp = self._client.get(url, params=params)
            if resp.status_code >= 500:
                resp.raise_for_status()
            if resp.status_code >= 400:
                raise IngestionError(
                    self.source_name,
                    f"HTTP {resp.status_code} calling {url}: {resp.text[:300]}",
                    status_code=resp.status_code,
                )
            return resp.text

        try:
            raw_text = _do()
        except httpx.TransportError as exc:
            raise IngestionError(
                self.source_name, f"Network error calling {url} after retries: {exc}"
            ) from exc
        except httpx.HTTPStatusError as exc:
            raise IngestionError(
                self.source_name,
                f"HTTP {exc.response.status_code} calling {url} after retries",
                status_code=exc.response.status_code,
            ) from exc

        try:
            return ET.fromstring(raw_text)
        except ET.ParseError as exc:
            raise IngestionError(
                self.source_name, f"Non-XML/unparseable response from {url}: {exc}"
            ) from exc
