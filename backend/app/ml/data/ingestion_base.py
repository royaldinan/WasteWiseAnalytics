"""
Shared ingestion primitives.

Every live-data adapter (BMKG, SIPSN, data.jakarta.go.id) implements the
IngestionAdapter interface below so the ingestion job (app/ml/data/ingestion.py)
and the retrain scheduler can treat them uniformly, and so swapping in a
corrected adapter later (e.g. if a portal's real response schema differs
from what's assumed here) never requires touching calling code.

IMPORTANT — read before flipping USE_LIVE_DATA_SOURCES to True:
These adapters were written against the *documented/public* shape of each
portal (see each adapter's docstring for the exact source consulted). They
were NOT integration-tested against live traffic from the build sandbox,
which has no network path to data.bmkg.go.id, sipsn.kemenlh.go.id, or
data.jakarta.go.id (see network_configuration — only package registries are
reachable). Concretely this means:
  - Field names, pagination shape, and auth requirements are best-effort
  - HTTP status/error handling is defensive (retries + clear exceptions)
    specifically so a schema mismatch fails LOUD in logs/health endpoint
    instead of silently writing wrong numbers into the forecast pipeline
  - docs/DATA_INTEGRATION.md documents the exact manual verification
    checklist to run once this is deployed somewhere with real egress

This is why USE_LIVE_DATA_SOURCES defaults to False: ingestion.py routes to
the synthetic generator until a human has run that checklist and flipped
the flag deliberately.
"""
from __future__ import annotations

import logging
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
